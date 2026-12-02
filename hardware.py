"""The only file that talks to the instrument.

Consumes a waypoint list -- (x_um, y_um, laser_on, cut_type) -- and drives the
stage along it. laser_on means the laser is on while moving TO that point.

  cut_type FAST  plain stage move, the procedure from Simple_files/
                 run_cut_basic.py. Only accurate along X or Y.
  cut_type SAFE  WITec line scan, the procedure from Simple_files/
                 run_cut_linescan.py. Accurate at any angle, much slower.

A line scan drives the beam path itself, so SetRaman is NOT called around one:
opening the shutter while the stage is standing still is a dwell burn.
"""

import asyncio
import time
from typing import Callable, List, Optional, Tuple

from plan_types import FAST, SAFE, Waypoint, validate_waypoints

# (t_start, t_end, waypoint_index, what) -- seconds from the start of the run.
Event = Tuple[float, float, int, str]

try:
    import pythoncom
except ImportError:
    pythoncom = None

# WITec Control reports "Position not Reached" as a stage status and the SDK turns
# it into an exception. There is no tolerance to loosen, so the only option is to
# accept it and carry on -- accepting that the cut landed wherever the stage really
# stopped. Set False to abort the run on a missed position instead.
IGNORE_POSITION_NOT_REACHED = True

def _check_speed_control(xy, speed: float):
    """Write the speed and read it back, once, before anything is cut. A missing
    Speed property or a speed limit set in WITec Control would otherwise run
    every cut at the wrong dose, silently."""
    if not hasattr(type(xy), "Speed"):
        raise RuntimeError(f"{type(xy).__name__} has no Speed property; XYAxes "
                           f"(WITec Control 6.1 or newer) is required.")
    xy.Speed = speed
    applied = float(xy.Speed)
    if abs(applied - speed) > 1e-6:
        raise RuntimeError(
            f"Stage speed was set to {speed:g} um/s but reads back as {applied:g} um/s. "
            f"Check UseSpeedLimit / SpeedLimit / MinSpeed / MaxSpeed in WITec Control."
        )


def cut(
    waypoints: List[Waypoint],
    cut_speed: float,
    travel_speed: float,
    linescan_points: int,
    linescan_integration_time: float,
    delta_x: float = 0.0,
    delta_y: float = 0.0,
    on_progress: Optional[Callable[[int, int], None]] = None,
    should_abort: Optional[Callable[[], bool]] = None,
) -> Tuple[List[Event], int]:
    """Execute a waypoint list. Returns (events, missed_moves).

    `events` is [(t_start, t_end, waypoint_index, what)], seconds from the moment
    this call started, one entry per SDK call that takes time:

        laser_on / laser_off  a shutter operation, timed on its own
        laser_off_final       the SetVideo on the way out, however the run ended
        cut / travel          one commanded stage move
        cut_missed / travel_missed   the same, but it reported 'position not
                              reached' and was accepted anyway
        linescan              one line scan, from Start() to sequencer-finished

    The clock is read immediately either side of the call itself, so a gap
    between one t_end and the next t_start is time the SDK spent elsewhere.
    Nothing here estimates anything.

    `missed_moves` counts the moves that reported 'position not reached'.

    delta_x/delta_y is added to every commanded coordinate; the caller folds both
    the crosshair-to-laser offset and any stage-origin offset into it.

    The laser is put back on the video path on every exit path, including an
    exception or an abort.
    """
    validate_waypoints(waypoints)
    if not waypoints:
        return [], 0


    if pythoncom is not None:
        try:
            pythoncom.CoInitialize()
        except Exception:
            pass  # already initialised for this thread

    from WITecSDK import WITecControl
    from WITecSDK.Modules import XYZPosition

    wc = WITecControl()
    if wc.RequestWriteAccess() is False:
        raise RuntimeError("Failed to obtain WITec write access.")

    # Module lookups go inside the try: a name that differs on another SDK
    # version must not escape holding write access with the shutter open.
    loop = None
    seq = None
    viewers_were = None
    laser_on = False
    missed = 0
    reached = -1
    total = len(waypoints)
    events: List[Event] = []
    t0 = time.time()

    def rec(what: str, i: int, t_start: float) -> None:
        events.append((t_start - t0, time.time() - t0, i, what))

    try:
        xy = wc.XYAxes   # not SamplePositioner: deprecated, and has no Speed
        beam = wc.BeamPath
        line = wc.LineScan
        z = wc.ZAxis.CurrentSoftwarePos   # hold focus; Z=0 would crash the objective
        loop = asyncio.new_event_loop()

        # Both speeds, since a limit can clip one and not the other. Travel goes
        # last because the first move is the laser-off approach.
        _check_speed_control(xy, cut_speed)
        _check_speed_control(xy, travel_speed)

        # Constant for the whole run, so set once rather than per scan.
        line.setScanModeToContinuous()
        line.NumberOfPoints = int(linescan_points)
        line.IntegrationTime = float(linescan_integration_time)

        # A line scan here is a cut, not a measurement, but WITec Control treats
        # it as one: every scan would open its own viewer window. Off for the run,
        # put back as it was in the finally below.
        seq = wc.ActiveSequencer
        viewers_were = seq.ShowViewers
        seq.ShowViewers = False

        t = time.time()
        beam.SetVideo()   # laser off before the first move
        rec("laser_off", 0, t)

        for i in range(total):
            if should_abort is not None and should_abort():
                break

            x, y, want_laser, cut_type = waypoints[i]

            if cut_type == SAFE:
                if laser_on:
                    # The scan spends seconds setting up before the stage moves;
                    # with the shutter still open from a fast cut, that is a
                    # dwell burn on the start point.
                    t = time.time()
                    beam.SetVideo()
                    rec("laser_off", i, t)
                x0, y0 = waypoints[i - 1][0], waypoints[i - 1][1]
                line.StartPoint = XYZPosition(x0 + delta_x, y0 + delta_y, z)
                line.EndPoint = XYZPosition(x + delta_x, y + delta_y, z)
                t = time.time()
                line.Start()
                loop.run_until_complete(wc.ActiveSequencer.WaitActiveSequencerFinished())
                rec("linescan", i, t)
                laser_on = None   # not True: WITec Control reverts the beam path on idle
            else:
                xy.Speed = cut_speed if want_laser else travel_speed

                if want_laser != laser_on:
                    t = time.time()
                    beam.SetRaman() if want_laser else beam.SetVideo()
                    rec("laser_on" if want_laser else "laser_off", i, t)
                    laser_on = want_laser

                pos = xy.CurrentSoftwarePos
                pos.X = x + delta_x
                pos.Y = y + delta_y
                t = time.time()
                try:
                    loop.run_until_complete(xy.AwaitMoveToSoftwarePos(pos))
                    rec("cut" if want_laser else "travel", i, t)
                except Exception as e:
                    if not (IGNORE_POSITION_NOT_REACHED and "not reached" in str(e).lower()):
                        raise
                    rec("cut_missed" if want_laser else "travel_missed", i, t)
                    missed += 1

            reached = i
            if on_progress is not None:
                on_progress(i + 1, total)

        if missed:
            print(f"[hardware] WARNING: {missed} of {total} moves reported "
                  f"'position not reached' and were accepted anyway. Those cuts "
                  f"landed wherever the stage actually stopped.")
        # `events` keeps being appended to in the finally below, and the caller
        # sees that: what is returned is this list, not a copy of it.
        return events, missed

    finally:
        # Get the beam back on the video path first, then release regardless,
        # then complain -- a stuck shutter must be reported, but not at the
        # cost of leaving the instrument locked.
        laser_error = None
        t = time.time()
        try:
            wc.BeamPath.SetVideo()
            rec("laser_off_final", reached, t)
        except Exception as e:
            laser_error = e

        # Needs write access, so before the release. A failure only leaves
        # viewers off, which is not worth masking the real error for.
        if viewers_were is not None:
            try:
                seq.ShowViewers = viewers_were
            except Exception as e:
                print(f"[hardware] WARNING: could not restore WITec's viewer setting: {e}")

        if loop is not None:
            loop.close()
        wc.ReleaseWriteAccess()
        # Copied from Simple_files/run_cut_linescan.py: the SDK keeps COM
        # parameter objects alive past the control object without it.
        try:
            from WITecSDK.Parameters import COMParameters
            COMParameters.AllParams.clear()
        except ImportError:
            pass

        if laser_error is not None:
            raise RuntimeError(f"THE LASER MAY STILL BE ON -- SetVideo failed: {laser_error}")
