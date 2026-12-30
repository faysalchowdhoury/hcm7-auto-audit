import math

import pytest

from src.hcm7audit import hcm


def test_saturation_flow_hand_calculation():
    # 1900 * f_HV(1/1.05) * f_LT(1/1.05)
    assert hcm.saturation_flow("L", 1, 5) == pytest.approx(1900 / 1.05 / 1.05)
    # two through lanes: 3800 * 0.952
    assert hcm.saturation_flow("T", 2, 0) == pytest.approx(3617.6)


def test_shared_right_turn_factor():
    assert hcm.saturation_flow("TR", 1, 0, p_right=0.25) == pytest.approx(1900 / 1.045)


@pytest.mark.parametrize("v", [100, 500, 800, 1200])
def test_uniform_delay_matches_closed_form_for_random_arrivals(v):
    s, g, cycle = 1800, 40, 100
    x = v / (s * g / cycle)
    closed = 0.5 * cycle * (1 - g / cycle) ** 2 / (1 - min(1, x) * g / cycle)
    assert hcm.uniform_delay(v, s, g, cycle) == pytest.approx(closed)


def test_good_progression_lowers_uniform_delay():
    delays = [hcm.uniform_delay(500, 1800, 40, 100, rp) for rp in (0.67, 1.0, 1.33)]
    assert delays[0] > delays[1] > delays[2]


def test_incremental_delay_at_capacity():
    # X = 1: d2 = 900 T sqrt(8 k / (c T))
    assert hcm.incremental_delay(1.0, 800) == pytest.approx(225 * math.sqrt(4 / 200))


def test_queue_grows_with_demand_and_spreads_over_lanes():
    one = hcm.back_of_queue_95(400, 1800, 40, 100, 1)
    assert hcm.back_of_queue_95(700, 1800, 40, 100, 1) > one
    assert hcm.back_of_queue_95(400, 3600, 40, 100, 2) < one
    assert hcm.back_of_queue_95(0, 1800, 40, 100, 1) == 0


@pytest.mark.parametrize("delay,grade", [
    (10, "A"), (10.1, "B"), (20, "B"), (35, "C"), (55, "D"), (80, "E"), (80.1, "F")])
def test_los_boundaries(delay, grade):
    assert hcm.level_of_service(delay) == grade


def test_over_capacity_is_los_f():
    assert hcm.level_of_service(30, x=1.01) == "F"


def test_narrow_lane_rejected():
    with pytest.raises(ValueError):
        hcm.lane_width_factor(7.5)
