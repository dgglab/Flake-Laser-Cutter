"""Grab a microscope image from the WITec controller, with the stage position it
was taken at and the calibration needed to place it.

COM is initialised for the calling thread and deliberately not uninitialised:
tearing the apartment down while WITecControl is still in scope kills a live COM
object. The GUI fetches on a thread that exits straight after, which cleans up.
"""

import asyncio
import os
import tempfile
from typing import NamedTuple, Optional

# Turret slot -> (label, field width um, field height um, camera rotation deg).
# Read out of WITec Control with "calibration_of_device/probe_video_calibration.py";
# run it again if the setup changes.
#
# The rotation is zeroed on purpose: WITec Control reports a fraction of a degree
# for each slot, but re-imaging a finished cut showed the overlay square without
# it, so the turn is not applied.
OBJECTIVES = {
    1: ("10x", 1108.5656, 831.4242, 0.0),
    2: ("100x", 110.2397, 82.6797, 0.0),
    3: ("50x", 219.7937, 164.8453, 0.0),
}

# The objective the cutting parameters are set up for.
CUTTING_SLOT = 2

# Where the laser sits in the frame, 0-1, with dead centre (0.5, 0.5). Recorded
# for the run log, never applied: the offset in use is delta_x/delta_y, measured
# from a burn mark.
PROBE_POSITION = (0.5021, 0.4950)


class Snapshot(NamedTuple):
    """One microscope image and everything needed to draw it on the sample."""
    path: str
    stage_x: float
    stage_y: float
    objective: str
    width_um: float
    height_um: float
    rotation_deg: float


def get_coord_image_sync(mode: str = "file", impath: Optional[str] = None) -> Snapshot:
    """Acquire one image from whichever objective is in place."""
    if impath is None:
        impath = os.path.join(tempfile.gettempdir(), "flakecutter_software_image.png")

    try:
        import pythoncom
        pythoncom.CoInitialize()
    except Exception:
        pass  # not on Windows, or already initialised for this thread

    from WITecSDK import WITecControl
    WC = WITecControl()
    # Released in the finally below; holding it blocks the next cut run.
    if WC.RequestWriteAccess() is False:
        raise RuntimeError("Failed to obtain WITec write access for image acquisition.")

    try:
        # int() because the SDK returning a string would slip past the lookup.
        slot = int(WC.ObjectiveTurret.Slot)
        if slot not in OBJECTIVES:
            # Refuse rather than guess: the wrong field size would draw the image
            # at the wrong scale, and a shape drawn on it would be cut to match.
            known = ", ".join(f"{s} ({OBJECTIVES[s][0]})" for s in sorted(OBJECTIVES))
            raise RuntimeError(
                f"The objective turret is on slot {slot}, which has not been "
                f"calibrated. Known slots: {known}. Run \"calibration_of_device/"
                f"probe_video_calibration.py\" with that objective in place to add it."
            )
        label, width, height, rotation = OBJECTIVES[slot]

        async def _acquire():
            if mode == "file":
                await WC.VideoControl.AcquireVideoImageToFile(impath)
            elif mode == "project":
                await WC.VideoControl.AcquireVideoImage()
            else:
                raise ValueError("mode must be 'file' or 'project'")

        asyncio.run(_acquire())

        # XYAxes, matching hardware.py: SamplePositioner reads a different COM
        # parameter, so mixing the two would place the overlay in a different
        # frame from the cut.
        position = WC.XYAxes.CurrentSoftwarePos
        return Snapshot(impath, float(position.X), float(position.Y),
                        label, width, height, rotation)
    finally:
        WC.ReleaseWriteAccess()
