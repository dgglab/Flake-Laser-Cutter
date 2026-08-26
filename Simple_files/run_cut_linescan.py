import asyncio
import math

from WITecSDK import WITecControl
from WITecSDK.Modules import XYZPosition
from WITecSDK.Parameters import COMParameters


"""
Cut one line with a WITec Line Scan. The line scan can be trusted at any arbitrary angle but is slow.
"""

START = (0.0, 0.0)      # um
END = (50, -69.0)      # um
POINTS = 2              # sample points along the line
INTEGRATION_TIME = 0.2  # s per point


async def main():
    wc = WITecControl()
    if wc.RequestWriteAccess() is False:
        raise RuntimeError("Failed to obtain WITec write access.")

    line = wc.LineScan
    beam = wc.BeamPath
    z = wc.ZAxis.CurrentSoftwarePos     # hold focus; Z=0 would crash the objective

    try:
        line.setScanModeToContinuous()
        line.NumberOfPoints = POINTS
        line.IntegrationTime = INTEGRATION_TIME
        line.StartPoint = XYZPosition(*START, z)
        line.EndPoint = XYZPosition(*END, z)

        length = math.hypot(END[0] - START[0], END[1] - START[1])
        total = POINTS * INTEGRATION_TIME
        print(f"{length:.1f} um in {total:.2f} s -> {length / total:.1f} um/s")

        line.Start()
        await wc.ActiveSequencer.WaitActiveSequencerFinished()
        print("Done.")

    finally:
        beam.SetVideo()                # laser off on every exit path
        del line, beam
        COMParameters.AllParams.clear()
        del wc


if __name__ == "__main__":
    asyncio.run(main())