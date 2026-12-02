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
