import re

import pytest

from conftest import big_square, square
from path_free import build_plan_free, isolation_ring_count


def test_ring_count_defaults():
    assert isolation_ring_count(2.0, 0.66, 0.46) == 4


def test_ring_count_minimum_is_one():
    assert isolation_ring_count(0.66, 0.66, 0.46) == 1


def test_ring_count_exact_multiple_does_not_round_up():
    assert isolation_ring_count(0.66 + 2 * 0.46, 0.66, 0.46) == 3


@pytest.mark.parametrize("keep, width, drift, message", [
    ([], 2.0, 1.0, "Isolate first needs an area to keep."),
    (square(10), 0.5, 0.0, "Isolation width must be at least the spot size (0.66 µm)."),
    (square(10), 2.0, -0.1, "Drift allowance must be between 0 and 1.67 µm"),
    (square(10), 2.0, 1.7, "Drift allowance must be between 0 and 1.67 µm"),
])
def test_isolate_validation(PARAMS, keep, width, drift, message):
    p = dict(PARAMS, isolation_width_um=width, drift_allowance_um=drift)
    with pytest.raises(ValueError, match=re.escape(message)):
        build_plan_free(p, keep, big_square(), isolate_first=True)


def test_drift_at_limit_is_accepted(PARAMS):
    p = dict(PARAMS, drift_allowance_um=2.0 - 0.33)
    build_plan_free(p, square(10), big_square(), isolate_first=True)


def test_isolate_off_is_unchanged(PARAMS):
    before = build_plan_free(PARAMS, square(10), big_square())
    assert build_plan_free(PARAMS, square(10), big_square(), isolate_first=False).waypoints == before.waypoints


# ---- Task 2: the isolation band -------------------------------------------

from shapely.geometry import LineString, Polygon

from conftest import L_SHAPE, regular_polygon
from geometry import _dist


def scans(plan):
    wps = plan.waypoints
    return [(tuple(wps[i - 1][:2]), tuple(wps[i][:2]))
            for i in range(1, len(wps)) if wps[i][3] == "safe"]


def ring0(plan, keep, c=0.33, s=0.46):
    poly = Polygon(keep)
    return [(a, b) for a, b in scans(plan)
            if LineString([a, b]).interpolate(0.5, normalized=True).distance(poly) <= c + s / 2]


def mitre_edge_lengths(keep, d):
    ring = Polygon(keep).buffer(d, join_style=2, mitre_limit=10).exterior.coords
    return [((ring[i][0], ring[i][1]), (ring[i + 1][0], ring[i + 1][1]))
            for i in range(len(ring) - 1)]


def matched(ring, mitre):
    """Pair each scan with the mitre edge it is collinear with; yields
    ((a, b), mitre_length)."""
    out = []
    for a, b in ring:
        la = _dist(a, b)
        u = ((b[0] - a[0]) / la, (b[1] - a[1]) / la)
        for p, q in mitre:
            lm = _dist(p, q)
            v = ((q[0] - p[0]) / lm, (q[1] - p[1]) / lm)
            perp = abs((a[0] - p[0]) * v[1] - (a[1] - p[1]) * v[0])
            if u[0] * v[0] + u[1] * v[1] > 0.999999 and perp < 1e-6:
                out.append(((a, b), lm))
                break
    return out


def test_first_laser_on_move_is_a_ring0_scan(PARAMS):
    plan = build_plan_free(PARAMS, square(10), big_square(), isolate_first=True)
    i = next(k for k, wp in enumerate(plan.waypoints) if wp[2])
    assert plan.waypoints[i][3] == "safe"
    assert LineString([plan.waypoints[i-1][:2], plan.waypoints[i][:2]]).distance(Polygon(square(10))) == pytest.approx(0.33, abs=1e-6)


def test_band_has_n_rings_of_scans(PARAMS):
    plan = build_plan_free(PARAMS, regular_polygon(5, 5), big_square(), isolate_first=True)
    assert len(scans(plan)) == 4 * 5


def test_convex_overshoot_is_exactly_e(PARAMS):
    plan = build_plan_free(PARAMS, square(10), big_square(), isolate_first=True)
    c, e = 0.33, 1.0
    for a, b in ring0(plan, square(10)):
        assert _dist(a, b) == pytest.approx(10 + 2 * c + 2 * e, abs=1e-6)


def test_concave_corner_gets_no_overshoot(PARAMS):
    plan = build_plan_free(PARAMS, L_SHAPE, big_square(), isolate_first=True)
    ring = ring0(plan, L_SHAPE)
    mitre = mitre_edge_lengths(L_SHAPE, 0.33)
    extra = sorted(_dist(a, b) - m for (a, b), m in matched(ring, mitre))
    assert extra == pytest.approx([1.0, 1.0, 2.0, 2.0, 2.0, 2.0], abs=1e-5)


def test_consecutive_scans_cross_and_are_joined_by_laser_off_moves(PARAMS):
    plan = build_plan_free(PARAMS, regular_polygon(6, 5), big_square(), isolate_first=True)
    wps = plan.waypoints
    safe_idx = [i for i, wp in enumerate(wps) if wp[3] == "safe"]
    seg = lambda i: LineString([wps[i-1][:2], wps[i][:2]])
    for i, j in zip(safe_idx, safe_idx[1:6]):
        assert j == i + 2 and wps[i + 1][2] is False
        assert seg(i).intersects(seg(j))
    assert seg(safe_idx[5]).intersects(seg(safe_idx[0]))


def test_keep_touching_remove_edge_warns_and_is_legal(PARAMS):
    keep = [(25, -5), (35, -5), (35, 5), (25, 5)]
    plan = build_plan_free(PARAMS, keep, big_square(), isolate_first=True)
    assert any("cannot be fully isolated" in w for w in plan.warnings)


def test_repaired_bow_tie_gets_two_closed_bands(PARAMS):
    bow = [(-6, -4), (6, 4), (6, -4), (-6, 4)]
    plan = build_plan_free(PARAMS, bow, big_square(), isolate_first=True)
    assert not any("cannot be fully isolated" in w for w in plan.warnings)


def test_thin_room_warns(PARAMS):
    keep = [(-28.6, -5), (28.6, -5), (28.6, 5), (-28.6, 5)]
    plan = build_plan_free(PARAMS, keep, big_square(), isolate_first=True)
    assert any("thinner than asked" in w for w in plan.warnings)
