import asyncio
import time

from WITecSDK import WITecControl
from WITecSDK.Modules import XYZPosition
from WITecSDK.Parameters import COMParameters


"""
Does a line scan take longer when the line is longer?

Two points, 0.01 s each, so the scan asks for 0.02 s no matter the length. Each
line starts at the stage position where the script is launched and steps 5 um
down in Y, so they do not overlap.

If the time stays flat, the length is free and there is no speed limit. If the
time grows in proportion to the length, there is one -- and the 50 and 100 um
lines are where that shows: at 1 um/s they would take 50 s and 100 s.

THE LASER FIRES AND THE STAGE MOVES. Go to a sacrificial spot and focus first.
"""

LENGTHS = [2, 5, 10, 20, 50, 100]   # um, along +X
POINTS = 2
INTEGRATION_TIME = 0.01             # s per point
ROW_STEP = 5.0                      # um between one line and the next, in -Y


async def main():
    wc = WITecControl()
    if wc.RequestWriteAccess() is False:
        raise RuntimeError("Failed to obtain WITec write access.")

    line = wc.LineScan
    beam = wc.BeamPath
    z = wc.ZAxis.CurrentSoftwarePos      # hold focus; Z=0 would crash the objective
    pos = wc.XYAxes.CurrentSoftwarePos
    x0, y0 = float(pos.X), float(pos.Y)

    try:
        line.setScanModeToContinuous()
        line.NumberOfPoints = POINTS
        line.IntegrationTime = INTEGRATION_TIME

        print(f"start X={x0:.2f} Y={y0:.2f}   {POINTS} points x "
              f"{INTEGRATION_TIME} s = {POINTS * INTEGRATION_TIME:.2f} s requested")

        for i, L in enumerate(LENGTHS):
            y = y0 - i * ROW_STEP
            line.StartPoint = XYZPosition(x0, y, z)
            line.EndPoint = XYZPosition(x0 + L, y, z)

            t = time.time()
            line.Start()
            await wc.ActiveSequencer.WaitActiveSequencerFinished()
            dt = time.time() - t

            print(f"{L:6.1f} um   {dt:7.3f} s   {L / dt:7.2f} um/s   "
                  f"(1 um/s would need {L:.0f} s)")

    finally:
        beam.SetVideo()                  # laser off on every exit path
        COMParameters.AllParams.clear()


if __name__ == "__main__":
    asyncio.run(main())
