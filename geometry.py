"""Pure 2D geometry helpers. No GUI, no hardware, no shapely."""

import math
from typing import List, Tuple

import numpy as np

# A point in stage coordinates (X, Y) in micrometres.
Point = Tuple[float, float]


def _dist(a: Point, b: Point) -> float:
    # math.hypot, not np.hypot: these are plain floats and the planner makes
    # tens of thousands of these calls, where numpy's dispatch dominates.
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _rect_from_centre(cx: float, cy: float, w: float, h: float) -> Tuple[float, float, float, float]:
    """(x_min, x_max, y_min, y_max) for a rectangle centred on (cx, cy)."""
    return (cx - w / 2.0, cx + w / 2.0, cy - h / 2.0, cy + h / 2.0)


def _rotate_points(points: List[Point], cx: float, cy: float, angle_deg: float) -> List[Point]:
    """Rotate points rigidly about (cx, cy) by angle_deg, counter-clockwise."""
    if abs(angle_deg) < 1e-10:
        return points
    th = np.deg2rad(angle_deg)
    c, s = np.cos(th), np.sin(th)
    out = []
    for x, y in points:
        xr = cx + (x - cx) * c - (y - cy) * s
        yr = cy + (x - cx) * s + (y - cy) * c
        out.append((float(xr), float(yr)))
    return out
