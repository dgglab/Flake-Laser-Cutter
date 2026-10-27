"""Shared plan types and the waypoint conversion used by both planners.

A waypoint is (x_um, y_um, laser_on, cut_type):

  laser_on   the laser is on while moving TO this point
  cut_type   FAST -- plain stage move, only accurate horizontally/vertically
             SAFE -- WITec line scan, accurate at any angle, much slower

Laser off with SAFE is meaningless; validate_waypoints() rejects it, along with
any laser-on FAST move that is not axis-aligned.
"""

import math
from dataclasses import dataclass, field, replace
from enum import Enum, auto
from typing import List, Optional, Tuple

from geometry import Point, _dist

FAST = "fast"
SAFE = "safe"

# A laser-on FAST move may deviate from its axis by this much (um) before it
# counts as diagonal. Well above float noise, well below anything drawable.
AXIS_TOL = 1e-6

Waypoint = Tuple[float, float, bool, str]


class Mode(Enum):
    REMOVE = auto()
    CUTOUT = auto()


class WorkMode(Enum):
    RECTANGLE = auto()
    FREE_FEATURE = auto()
    IMPORTED = auto()
    DEFINED = auto()


class PassType(Enum):
    OUTLINE = "outline"
    FILL = "fill"
    SPIRAL = "spiral"
    TRAVEL = "travel"


@dataclass
class SegmentOp:
    start: Point
    end: Point
    laser_on: bool
    pass_type: PassType
    cut_type: str = FAST


@dataclass
class PlanResult:
    waypoints: List[Waypoint]
    fast_cut_um: float
    safe_cut_um: float
    travel_um: float
    safe_segments: int

    # One entry per waypoint-to-waypoint segment, so len == len(waypoints) - 1.
    waypoint_meta: Optional[List[PassType]] = None
    warnings: List[str] = field(default_factory=list)


def validate_waypoints(waypoints: List[Waypoint]) -> None:
    """The single entry-point check. Raises on anything the hardware must never
    be asked to do."""
    if not waypoints:
        return

    for i, wp in enumerate(waypoints):
        if len(wp) != 4:
            raise ValueError(f"Waypoint {i} is not (x, y, laser_on, cut_type): {wp!r}")
        x, y, laser_on, cut_type = wp
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError(f"Waypoint {i} has a coordinate that is not a finite number: {wp!r}")
        if cut_type not in (FAST, SAFE):
            raise ValueError(f"Waypoint {i} has unknown cut type {cut_type!r}.")
        if cut_type == SAFE and not laser_on:
            raise ValueError(f"Waypoint {i} is a line scan with the laser off, which is meaningless.")

    if waypoints[0][2]:
        raise ValueError("The first waypoint must be approached with the laser off.")

    for i in range(1, len(waypoints)):
        x0, y0, _, _ = waypoints[i - 1]
        x1, y1, laser_on, cut_type = waypoints[i]
        if laser_on and abs(x1 - x0) <= AXIS_TOL and abs(y1 - y0) <= AXIS_TOL:
            raise ValueError(
                f"Waypoint {i} does not move but has the laser on, which is a dwell burn."
            )
        if laser_on and cut_type == FAST:
            if abs(x1 - x0) > AXIS_TOL and abs(y1 - y0) > AXIS_TOL:
                raise ValueError(
                    f"Waypoint {i} is a diagonal fast cut ({x0:.4f},{y0:.4f}) -> "
                    f"({x1:.4f},{y1:.4f}). Fast moves are only accurate along X or Y; "
                    f"a diagonal cut has to use the line scan."
                )


_TRUE = ("true", "1", "on", "yes")
_FALSE = ("false", "0", "off", "no")


def _as_waypoint(fields: List[str]) -> Optional[Waypoint]:
    """Four text fields -> a waypoint, or None if they are not one."""
    x, y, laser_on, cut_type = fields
    cut_type, laser_on = cut_type.lower(), laser_on.lower()
    if cut_type not in (FAST, SAFE):
        return None
    if laser_on not in _TRUE and laser_on not in _FALSE:
        return None
    try:
        return (float(x), float(y), laser_on in _TRUE, cut_type)
    except ValueError:
        return None


def parse_waypoints(text: str) -> List[Waypoint]:
    """Pull the waypoints out of any text -- a saved waypoint file, a run log,
    or a bare list.

    A line contributes one waypoint if four fields in a row read as
    (x, y, laser_on, fast|safe). Nothing else has to match, which is what lets a
    whole run log go in unedited: its other tables carry no true/false field, so
    they cannot be mistaken for a path.
    """
    found: List[Waypoint] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0]
        for ch in "()[]{},;'\"":
            line = line.replace(ch, " ")
        fields = line.split()
        for i in range(len(fields) - 3):
            wp = _as_waypoint(fields[i:i + 4])
            if wp is not None:
                found.append(wp)
                break
    return found


def plan_from_waypoints(waypoints: List[Waypoint]) -> PlanResult:
    """A PlanResult for a path this program did not plan. Validated like any
    other, and given the same per-segment metadata, so the preview, the
    step-through and the run log all work on it unchanged."""
    validate_waypoints(waypoints)
    meta = []
    for i in range(1, len(waypoints)):
        _x, _y, laser_on, cut_type = waypoints[i]
        meta.append(PassType.OUTLINE if cut_type == SAFE
                    else PassType.FILL if laser_on
                    else PassType.TRAVEL)
    fast_cut, safe_cut, travel, scans = analyse_waypoints(waypoints)
    return PlanResult(waypoints=list(waypoints), fast_cut_um=fast_cut,
                      safe_cut_um=safe_cut, travel_um=travel,
                      safe_segments=scans, waypoint_meta=meta)


def reverse_plan(plan: PlanResult) -> PlanResult:
    """The same cut, driven backwards.

    A waypoint's laser_on and cut_type describe the move INTO it, so reversing
    the coordinates shifts those flags one place against them: the segment keeps
    its own laser state and cut type, and is simply traversed the other way. The
    first waypoint of the result is approached with the laser off, like any
    other.

    The set of laser-on segments is therefore identical, which is why the
    lengths and the scan count carry over unchanged. The number of shutter
    operations can differ by one: a plan ending in a laser-off retreat has that
    move at the front once reversed, so the run closes the shutter on its way
    out rather than during the loop.
    """
    wps = plan.waypoints
    if len(wps) < 2:
        return plan

    out: List[Waypoint] = [(wps[-1][0], wps[-1][1], False, FAST)]
    for i in range(len(wps) - 1, 0, -1):
        out.append((wps[i - 1][0], wps[i - 1][1], wps[i][2], wps[i][3]))
    validate_waypoints(out)

    meta = list(reversed(plan.waypoint_meta)) if plan.waypoint_meta else None
    return replace(plan, waypoints=out, waypoint_meta=meta)


def translate_plan(plan: PlanResult, dx: float, dy: float) -> PlanResult:
    """The same cut, shifted rigidly.

    Every segment keeps its length, its direction and its laser state, so an
    axis-aligned move stays axis-aligned and the totals are unchanged -- which is
    what lets a drawn shape be dragged without re-planning it. `hardware.cut`
    validates the list again before firing either way.
    """
    if not dx and not dy:
        return plan
    wps = [(x + dx, y + dy, on, ct) for x, y, on, ct in plan.waypoints]
    return replace(plan, waypoints=wps)


def analyse_waypoints(waypoints: List[Waypoint]) -> Tuple[float, float, float, int]:
    """(fast_cut_um, safe_cut_um, travel_um, safe_segment_count)."""
    fast_cut = safe_cut = travel = 0.0
    scans = 0

    for i in range(1, len(waypoints)):
        x0, y0, _, _ = waypoints[i - 1]
        x1, y1, laser_on, cut_type = waypoints[i]
        d = _dist((x0, y0), (x1, y1))
        if cut_type == SAFE:
            safe_cut += d
            scans += 1
        elif laser_on:
            fast_cut += d
        else:
            travel += d

    return fast_cut, safe_cut, travel, scans


def ops_to_waypoints(
    ops: List[SegmentOp]
) -> Tuple[List[Waypoint], List[PassType]]:
    """Convert planned segments to waypoints plus index-aligned metadata.

    Approach the first start with the laser off, then for each op travel to its
    start if we aren't there and cut to its end. Both lists are built in the same
    loop so they cannot drift apart.
    """
    if not ops:
        return [], []

    waypoints: List[Waypoint] = []
    meta: List[PassType] = []

    start0 = ops[0].start
    waypoints.append((float(start0[0]), float(start0[1]), False, FAST))

    current = start0
    for op in ops:
        s = (float(op.start[0]), float(op.start[1]))
        e = (float(op.end[0]), float(op.end[1]))

        if _dist(current, s) > 1e-10:
            waypoints.append((s[0], s[1], False, FAST))
            meta.append(PassType.TRAVEL)
            current = s

        if _dist(s, e) <= 1e-10:
            continue    # a trim can shorten an op to nothing; do not command it

        waypoints.append((e[0], e[1], bool(op.laser_on), op.cut_type))
        meta.append(op.pass_type)
        current = e

    # Retreat to the start with the laser off, unless we already ended there --
    # appending it then would be a zero-length move with a laser state change.
    if _dist(current, start0) > 1e-10:
        waypoints.append((float(start0[0]), float(start0[1]), False, FAST))
        meta.append(PassType.TRAVEL)

    return waypoints, meta


def build_plan(ops: List[SegmentOp],
               warnings: Optional[List[str]] = None) -> PlanResult:
    """Ops -> PlanResult, validated. The one place a plan is finalised."""
    waypoints, meta = ops_to_waypoints(ops)
    validate_waypoints(waypoints)
    fast_cut, safe_cut, travel, scans = analyse_waypoints(waypoints)
    return PlanResult(
        waypoints=waypoints,
        fast_cut_um=fast_cut,
        safe_cut_um=safe_cut,
        travel_um=travel,
        safe_segments=scans,
        waypoint_meta=meta,
        warnings=list(warnings or []),
    )
