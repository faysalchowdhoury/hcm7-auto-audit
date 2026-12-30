import math

import pytest

from src.hcm7audit import warrants as w


@pytest.mark.parametrize("cond,major,minor,pct,expected", [
    ("A", 1, 1, 100, (500, 150)), ("A", 2, 2, 80, (480, 160)),
    ("A", 2, 1, 56, (336, 84)), ("B", 1, 1, 100, (750, 75)),
    ("B", 1, 1, 70, (525, 53)), ("B", 2, 2, 56, (504, 56)),
])
def test_table_4c1(cond, major, minor, pct, expected):
    assert w.warrant1_thresholds(cond, major, minor, pct) == expected


def test_warrant1_needs_eight_hours():
    assert not w.warrant1([(650, 210)] * 7, 2, 2)["met"]
    assert w.warrant1([(650, 210)] * 8, 2, 2)["met"]


def test_warrant1_combination():
    # 80% of A and of B in different hours, neither condition at 100%
    hours = [(490, 165)] * 8 + [(730, 85)] * 8
    result = w.warrant1(hours, 2, 2)
    assert result["condition_a_hours"] == 0 and result["condition_b_hours"] == 0
    assert result["met"]


@pytest.mark.parametrize("figure,lanes,expected", [
    ("4C-1", (1, 1), 80), ("4C-1", (2, 2), 115), ("4C-2", (1, 1), 60),
    ("4C-2", (2, 2), 80), ("4C-3", (1, 1), 100), ("4C-3", (2, 2), 150),
    ("4C-4", (1, 1), 75), ("4C-4", (2, 2), 100)])
def test_curve_floors(figure, lanes, expected):
    assert w.curve_minor_threshold(figure, 5000, *lanes) == expected


def test_digitized_curve_matches_printed_figure():
    # Read from Figure 4C-3: the 1x1 curve passes near (1000 major, 200 minor)
    assert w.curve_minor_threshold("4C-3", 1000, 1, 1) == pytest.approx(200, abs=8)


@pytest.mark.parametrize("figure", ["4C-1", "4C-2", "4C-3", "4C-4"])
def test_curves_decrease_and_are_ordered(figure):
    low, mid, high = [[w.curve_minor_threshold(figure, x, *lanes) for x in range(600, 1700, 50)]
                      for lanes in ((1, 1), (2, 1), (2, 2))]
    for series in (low, mid, high):
        assert all(a >= b for a, b in zip(series, series[1:]))
    assert all(a <= b <= c for a, b, c in zip(low, mid, high))


def test_below_curve_range_is_never_met():
    assert w.curve_minor_threshold("4C-1", 100, 1, 1) == math.inf


def test_all_way_stop_speed_reduction():
    hours = [(220, 150)] * 8
    assert not w.all_way_stop_volume(hours, 35)["met"]
    assert w.all_way_stop_volume(hours, 45)["met"]
