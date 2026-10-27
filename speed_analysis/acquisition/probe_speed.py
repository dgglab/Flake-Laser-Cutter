"""How fast does the stage really move, in each of the two cutting modes?

Cuts a grid of test lines and times every one of them, then writes a log. The
speed is worked out as length / measured duration -- nothing here is estimated.

Part 1 uses AwaitMoveToSoftwarePos with the laser on, as in
Simple_files/run_cut_basic.py: lengths of 2, 5, 10 and 20 um, horizontally and
vertically.

Part 2 uses the line scan, as in Simple_files/run_cut_linescan.py, always with
two points per line: every integration time at every angle, and then a length
sweep at the two shortest integration times.

Every setting in both parts is cut three times. If the line scan has a speed
ceiling, the length sweep is where it shows: a 20 um line at 0.01 s per point
would need 1000 um/s, so either the scan overruns its nominal duration or the
stage never gets there.

THIS MOVES THE STAGE AND FIRES THE LASER. It marks roughly 300 x 330 um of
sample. Move to a sacrificial spot, focus, then set RUN = True. With RUN = False
it only prints the cuts it would make.
"""

RUN = False

CUT_SPEED_UM_S = 50.0        # commanded speed for the laser-on fast moves
TRAVEL_SPEED_UM_S = 50.0     # commanded speed between test lines, laser off

LENGTHS_UM = (2.0, 5.0, 10.0, 20.0)
REPEATS = 3                  # every setting, in both parts, is cut this many times

POINTS_PER_LINE = 2
INTEGRATION_TIMES_S = (0.01, 0.1, 0.2, 1.0, 2.0)
ANGLES_DEG = (0.0, 90.0, 30.0, 33.0)
SCAN_LENGTH_UM = 10.0                  # length used for the angle sweep
SCAN_SWEEP_INTEGRATIONS_S = (0.01, 0.2)   # length sweep runs at these, at 0 deg

# Every test line gets its own square of sample, so none lands on another.
SLOTS_PER_ROW = 10
SLOT_PITCH_UM = 30.0

# Relative to this file: this study lives in "AI_speed_analysis".
LOG_FOLDER = "../AI_speed_analysis"

import asyncio
import datetime
import math
import os
import time


def build_cuts():
    """Every cut in the order it will be made: (kind, length_um, angle_deg,
    integration_s). Repeats are just the same entry more than once."""
    cuts = []
    for length in LENGTHS_UM:
        for angle in (0.0, 90.0):
            cuts += [("fast", length, angle, 0.0)] * REPEATS
    for angle in ANGLES_DEG:
        for integration in INTEGRATION_TIMES_S:
            cuts += [("scan", SCAN_LENGTH_UM, angle, integration)] * REPEATS
    for integration in SCAN_SWEEP_INTEGRATIONS_S:
        for length in LENGTHS_UM:
            cuts += [("scan", length, 0.0, integration)] * REPEATS
    return cuts


def slot_origin(n):
    """Where cut n starts, relative to the stage position at the start."""
    return ((n % SLOTS_PER_ROW) * SLOT_PITCH_UM,
            -(n // SLOTS_PER_ROW) * SLOT_PITCH_UM)


def nominal_s(kind, length, integration):
    """What the setting asks for: distance / speed, or points x integration."""
    if kind == "fast":
        return length / CUT_SPEED_UM_S
    return POINTS_PER_LINE * integration


def move_to(xy, loop, x, y):
    """Move and return "" , or the complaint if the stage did not get there.
    Recorded rather than raised: one refused 2 um move must not throw away the
    other fifty measurements."""
    pos = xy.CurrentSoftwarePos
    pos.X, pos.Y = x, y
    try:
        loop.run_until_complete(xy.AwaitMoveToSoftwarePos(pos))
        return ""
    except Exception as e:
        return str(e).strip().replace("\n", " ")[:60]


def write_log(rows, header):
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), LOG_FOLDER)
    os.makedirs(folder, exist_ok=True)
    name = datetime.datetime.now().strftime("%Y-%m-%d-%H%M%S") + "_speed_test.txt"
    path = os.path.join(folder, name)

    with open(path, "w", encoding="utf-8") as f:
        f.write("=" * 78 + "\n")
        f.write(" LASER SPEED TEST\n")
        f.write("=" * 78 + "\n")
        f.write("# Measured, never estimated: um/s is the line length divided by the\n"
                "# duration of the call that cut it. overhead_s is that duration minus\n"
                "# what the setting asked for.\n")
        for key, val in header:
            f.write(f"{key}={val}\n")

        f.write("\n[1] FAST MOVES\n")
        f.write("# AwaitMoveToSoftwarePos with the laser on. dur_s times the move call\n"
                "# alone; the two shutter operations are timed either side of it.\n")
        f.write("#   n  len_um  dir   t_start     dur_s     um/s  nominal_s  overhead_s"
                "   open_s  close_s  note\n")
        for r in rows:
            if r["kind"] != "fast":
                continue
            f.write(f"{r['n']:>5}{r['length']:>8.2f}"
                    f"{('X' if r['angle'] == 0.0 else 'Y'):>5}"
                    f"{r['t_start']:>10.4f}{r['duration']:>10.4f}"
                    f"{r['length'] / r['duration']:>9.1f}"
                    f"{r['nominal']:>11.4f}{r['duration'] - r['nominal']:>12.4f}"
                    f"{r['open']:>9.4f}{r['close']:>9.4f}  {r['note']}\n")

        f.write("\n[2] LINE SCANS\n")
        f.write("# Start() to sequencer-finished, always with "
                f"{POINTS_PER_LINE} points per line.\n")
        f.write("#   n  len_um  ang_deg  integ_s   t_start     dur_s     um/s"
                "  nominal_s  overhead_s  note\n")
        for r in rows:
            if r["kind"] != "scan":
                continue
            f.write(f"{r['n']:>5}{r['length']:>8.2f}{r['angle']:>9.1f}"
                    f"{r['integration']:>9.2f}{r['t_start']:>10.4f}"
                    f"{r['duration']:>10.4f}{r['length'] / r['duration']:>9.1f}"
                    f"{r['nominal']:>11.4f}{r['duration'] - r['nominal']:>12.4f}"
                    f"  {r['note']}\n")

        f.write("\n[3] AVERAGES\n")
        f.write("# One line per distinct setting, over however many times it ran.\n")
        done = []
        for r in rows:
            key = (r["kind"], r["length"], r["angle"], r["integration"])
            if key in done:
                continue
            done.append(key)
            hits = [q["duration"] for q in rows
                    if (q["kind"], q["length"], q["angle"], q["integration"]) == key]
            mean = sum(hits) / len(hits)
            f.write(f"{r['kind']:<5} len={r['length']:>6.2f}  ang={r['angle']:>5.1f}  "
                    f"integ={r['integration']:>5.2f}  n={len(hits)}  "
                    f"mean={mean:>8.4f} s  spread={max(hits) - min(hits):>8.4f} s  "
                    f"-> {r['length'] / mean:>8.1f} um/s\n")

        f.write("\n[4] LINES CUT\n")
        f.write("# WITec stage coordinates, so every measurement can be found again.\n")
        f.write("#   n  kind      x0        y0        x1        y1\n")
        for r in rows:
            f.write(f"{r['n']:>5}  {r['kind']:<5}{r['x0']:>10.3f}{r['y0']:>10.3f}"
                    f"{r['x1']:>10.3f}{r['y1']:>10.3f}\n")

    return path


def main():
    cuts = build_cuts()

    print(f"{len(cuts)} cuts: {sum(1 for c in cuts if c[0] == 'fast')} fast moves, "
          f"{sum(1 for c in cuts if c[0] == 'scan')} line scans")
    for n, (kind, length, angle, integration) in enumerate(cuts):
        ox, oy = slot_origin(n)
        print(f"  {n:>3}  {kind:<5} {length:>5.1f} um  {angle:>5.1f} deg  "
              f"integ {integration:>4.2f} s  slot ({ox:+.0f}, {oy:+.0f})  "
              f"nominal {nominal_s(kind, length, integration):.3f} s")
    if not RUN:
        print("\nRUN is False, so nothing moved and the laser stayed off.")
        return

    try:
        import pythoncom
        pythoncom.CoInitialize()
    except ImportError:
        pass

    from WITecSDK import WITecControl
    from WITecSDK.Modules import XYZPosition

    wc = WITecControl()
    if wc.RequestWriteAccess() is False:
        raise RuntimeError("Failed to obtain WITec write access.")

    # WITecControl and XYAxes, as in run_cut_linescan.py: XYAxes is the only
    # class with a Speed property, and both parts have to share one connection.
    xy = wc.XYAxes
    beam = wc.BeamPath
    line = wc.LineScan
    z = wc.ZAxis.CurrentSoftwarePos    # hold focus; Z=0 would crash the objective
    loop = asyncio.new_event_loop()

    home = xy.CurrentSoftwarePos
    hx, hy = float(home.X), float(home.Y)
    print(f"\nstarting at X={hx:.3f} Y={hy:.3f} Z={z}")

    rows = []
    started = datetime.datetime.now()
    t_run = time.time()

    try:
        beam.SetVideo()
        line.setScanModeToContinuous()
        line.NumberOfPoints = POINTS_PER_LINE

        for n, (kind, length, angle, integration) in enumerate(cuts):
            ox, oy = slot_origin(n)
            ax, ay = hx + ox, hy + oy
            bx = ax + length * math.cos(math.radians(angle))
            by = ay + length * math.sin(math.radians(angle))

            beam.SetVideo()
            xy.Speed = TRAVEL_SPEED_UM_S
            note = move_to(xy, loop, ax, ay)

            if kind == "fast":
                xy.Speed = CUT_SPEED_UM_S
                t_a = time.time()
                beam.SetRaman()
                t_b = time.time()
                note = (move_to(xy, loop, bx, by) or note)
                t_c = time.time()
                beam.SetVideo()
                t_d = time.time()
                open_s, close_s, duration = t_b - t_a, t_d - t_c, t_c - t_b
            else:
                line.IntegrationTime = integration
                line.StartPoint = XYZPosition(ax, ay, z)
                line.EndPoint = XYZPosition(bx, by, z)
                t_b = time.time()
                line.Start()
                loop.run_until_complete(wc.ActiveSequencer.WaitActiveSequencerFinished())
                t_c = time.time()
                open_s = close_s = 0.0
                duration = t_c - t_b

            rows.append(dict(n=n, kind=kind, length=length, angle=angle,
                             integration=integration, x0=ax, y0=ay, x1=bx, y1=by,
                             t_start=t_b - t_run, duration=duration,
                             nominal=nominal_s(kind, length, integration),
                             open=open_s, close=close_s, note=note))

            print(f"  {n:>3}/{len(cuts)}  {kind:<5} {length:>5.1f} um at "
                  f"{angle:>5.1f} deg  {duration:>7.4f} s  "
                  f"{length / duration:>7.1f} um/s  {note}")

    finally:
        beam.SetVideo()
        xy.Speed = TRAVEL_SPEED_UM_S
        back = move_to(xy, loop, hx, hy)
        print(f"laser off, back at the start. {back}" if back
              else "laser off, back at the start.")
        loop.close()
        wc.ReleaseWriteAccess()
        try:
            from WITecSDK.Parameters import COMParameters
            COMParameters.AllParams.clear()
        except ImportError:
            pass

        if rows:
            header = [
                ("run_started", started.isoformat(timespec="milliseconds")),
                ("run_finished", datetime.datetime.now().isoformat(timespec="milliseconds")),
                ("cuts", len(rows)),
                ("cut_speed_um_s", CUT_SPEED_UM_S),
                ("travel_speed_um_s", TRAVEL_SPEED_UM_S),
                ("points_per_line", POINTS_PER_LINE),
                ("start_x_um", f"{hx:.4f}"),
                ("start_y_um", f"{hy:.4f}"),
                ("start_z", z),
                ("slot_pitch_um", SLOT_PITCH_UM),
                ("slots_per_row", SLOTS_PER_ROW),
            ]
            print(f"log written to {write_log(rows, header)}")


if __name__ == "__main__":
    main()
