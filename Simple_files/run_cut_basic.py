import asyncio
import time
from WITecSDK import WITecSDKClass


"""
This is a simple code which uses AwaitMoveToSoftwarePos(pos) to move the laser. 
This is only truly accurate for horizontal and vertical motion!!!
I fails for lines at an angle due to hardware limitations in this mode.
"""

# ---------------- settings ----------------

CUT_SPEED = 50.0        # um/s while laser is ON
TRAVEL_SPEED = 50.0     # um/s while laser is OFF
CORNER_DELAY = 0.00     # s to pause at each waypoint before moving on (0 = none)

DELTA_X, DELTA_Y = 0, 0   # crosshair-to-laser offset, added to every move

# (x_um, y_um, laser_on_while_moving_to_this_point)
WAYPOINTS = [
    (0.0,   0.0, False),
    (0.0,  -35, True),
    (0.7,  -35, True),
    (0.7,  0.0, True),
    (1.4,   0.0, True),
    (1.4,  -35, True),
    (2.1,  -35, True),
    (2.1,   0.0, True),
    (2.8,   0.0, True),
    (2.8,  -35, True),
    (3.5,  -35, True),
    (3.5,   0.0, True),
    (4.2,   0.0, True),
    (4.2,  -35, True),
    (4.9,  -35, True),
    (4.9,   0.0, True),
    (5.6,   0.0, True),
    (5.6,  -35, True),
    (6.3,  -35, True),
    (6.3,   0.0, True),
]

# ---------------- run ----------------

wc = WITecSDKClass()
if wc.RequestWriteAccess() is False:
    raise RuntimeError("Failed to obtain WITec write access.")

xy = wc.CreateXYAxes()
beam = wc.CreateBeamPath()
loop = asyncio.new_event_loop()

try:
    beam.SetVideo()          # laser off before the first move
    laser = False
    t0 = time.time()

    for i, (x, y, on) in enumerate(WAYPOINTS):
        xy.Speed = CUT_SPEED if on else TRAVEL_SPEED

        if on != laser:
            beam.SetRaman() if on else beam.SetVideo()
            laser = on

        if CORNER_DELAY and i:
            time.sleep(CORNER_DELAY)

        pos = xy.CurrentSoftwarePos
        pos.X = x + DELTA_X
        pos.Y = y + DELTA_Y
        loop.run_until_complete(xy.AwaitMoveToSoftwarePos(pos))

        print(f"{i + 1}/{len(WAYPOINTS)}  ({x}, {y})  laser {'ON' if on else 'off'}")

    print(f"Done in {time.time() - t0:.2f} s")

finally:
    beam.SetVideo()          # laser off no matter how we exit
    loop.close()
    wc.ReleaseWriteAccess()
