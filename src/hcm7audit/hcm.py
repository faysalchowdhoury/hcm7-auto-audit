"""Signalized-intersection equations following the HCM (Chapter 19) motorized method.

Scope: pretimed operation, protected-only left turns, level grade, no initial
queue (d3 = 0). Two simplifications differ from a full HCM analysis and are
noted on the functions concerned: the heavy-vehicle factor and the percentile
back-of-queue factor.

Units: volumes and flow rates in veh/h, times in seconds, distances in feet.
"""
from __future__ import annotations

import math

E_HEAVY = 2.0   # passenger-car equivalent of a heavy vehicle
E_LEFT = 1.05   # protected left turn equivalent
E_RIGHT = 1.18  # right turn equivalent
ARRIVAL_PLATOON_RATIO = {1: 0.33, 2: 0.67, 3: 1.00, 4: 1.33, 5: 1.67, 6: 2.00}


def lane_width_factor(width_ft: float) -> float:
    """Lane width adjustment: 0.96 below 10 ft, 1.00 for 10.0-12.9 ft, 1.04 above."""
    if width_ft < 8.0:
        raise ValueError("lane width below 8 ft is outside the method")
    if width_ft < 10.0:
        return 0.96
    return 1.00 if width_ft <= 12.9 else 1.04


def heavy_vehicle_factor(pct_heavy: float) -> float:
    """f_HV = 1 / (1 + P_HV (E_HV - 1)) for level grade.

    This is the passenger-car-equivalent (planning-level) form, not the combined
    heavy-vehicle-and-grade regression of the operational method.
    """
    return 1.0 / (1.0 + pct_heavy / 100.0 * (E_HEAVY - 1.0))


def lane_utilization_factor(movement: str, lanes: int) -> float:
    """Default lane utilization factor for a lane group."""
    if lanes == 1:
        return 1.0
    if movement in ("T", "TR"):
        return 0.952 if lanes == 2 else 0.908
    return 0.971 if movement == "L" else 0.885


def saturation_flow(movement: str, lanes: int, pct_heavy: float, *,
                    base: float = 1900.0, lane_width_ft: float = 12.0,
                    area_cbd: bool = False, p_right: float = 0.0) -> float:
    """Adjusted saturation flow rate of a lane group, veh/h.

    s = s0 * N * f_w * f_HV * f_a * f_LU * f_LT * f_RT

    Parking, bus blockage, pedestrian/bicycle, work-zone, downstream blockage and
    spillback factors are taken as 1.0.

    Args:
        movement: "L", "T", "R" or "TR" (shared through and right).
        lanes: number of lanes in the group.
        pct_heavy: heavy vehicles, percent.
        base: base saturation flow s0, pc/h/ln.
        p_right: right-turn proportion of a shared "TR" group.
    """
    f_lt = 1.0 / E_LEFT if movement == "L" else 1.0
    if movement == "R":
        f_rt = 1.0 / E_RIGHT
    elif movement == "TR":
        f_rt = 1.0 / (1.0 + p_right * (E_RIGHT - 1.0))
    else:
        f_rt = 1.0
    return (base * lanes * lane_width_factor(lane_width_ft)
            * heavy_vehicle_factor(pct_heavy) * (0.90 if area_cbd else 1.0)
            * lane_utilization_factor(movement, lanes) * f_lt * f_rt)


def capacity(s: float, g: float, cycle: float) -> float:
    """Lane group capacity c = s g / C, veh/h."""
    return s * g / cycle


def _queue_polygon(v: float, s: float, g: float, cycle: float, rp: float):
    """Uniform queue accumulation over one cycle.

    Returns ``(delay area in veh-s, back of queue in veh)`` for the lane group.
    Demand above capacity is capped, because the excess belongs to d2.
    """
    ratio = g / cycle
    v = min(v, capacity(s, g, cycle))
    p = min(rp * ratio, 1.0)                      # proportion arriving on green
    q_red = v * (1.0 - p) / (1.0 - ratio) / 3600.0
    q_green = v * p / ratio / 3600.0
    sat = s / 3600.0
    red = cycle - g
    at_green = q_red * red
    clear = at_green / (sat - q_green) if sat > q_green else math.inf
    if clear <= g:
        area = 0.5 * at_green * (red + clear)
        back = at_green + q_green * clear
    else:
        end = at_green + (q_green - sat) * g
        area = 0.5 * at_green * red + 0.5 * (at_green + end) * g
        back = at_green + q_green * g
    return area, back


def uniform_delay(v: float, s: float, g: float, cycle: float, rp: float = 1.0) -> float:
    """Uniform delay d1 (s/veh) from the queue accumulation polygon.

    With random arrivals (rp = 1) this reduces to
    0.5 C (1 - g/C)^2 / (1 - min(1, X) g/C).
    """
    if v <= 0:
        return 0.0
    area, _ = _queue_polygon(v, s, g, cycle, rp)
    return area / (min(v, capacity(s, g, cycle)) * cycle / 3600.0)


def incremental_delay(x: float, c: float, t: float = 0.25,
                      k: float = 0.5, i: float = 1.0) -> float:
    """Incremental delay d2 = 900 T [(X-1) + sqrt((X-1)^2 + 8 k I X / (c T))].

    Args:
        x: volume-to-capacity ratio.
        c: capacity, veh/h.
        t: analysis period, h.
        k: incremental delay factor (0.5 for pretimed control).
        i: upstream filtering factor (1.0 for an isolated intersection).
    """
    return 900.0 * t * ((x - 1.0) + math.sqrt((x - 1.0) ** 2 + 8.0 * k * i * x / (c * t)))


def back_of_queue_95(v: float, s: float, g: float, cycle: float, lanes: int,
                     f_lu: float = 1.0, rp: float = 1.0, t: float = 0.25) -> float:
    """95th percentile back of queue in vehicles per critical lane.

    Average queue Q = Q1 (polygon) + Q2 (= c d2 / 3600), per lane. The percentile
    factor 1.6 + exp(-Q / 30) is the pretimed 95th percentile form published in
    HCM 2000 (Chapter 16, Appendix G), used here as a closed-form approximation.
    """
    if v <= 0:
        return 0.0
    c = capacity(s, g, cycle)
    _, q1 = _queue_polygon(v, s, g, cycle, rp)
    q2 = c * incremental_delay(v / c, c, t) / 3600.0
    q = (q1 + q2) / (lanes * f_lu)
    return q * (1.6 + math.exp(-q / 30.0))


def vehicle_spacing_ft(pct_heavy: float) -> float:
    """Average stored length per vehicle: 25 ft passenger car, 45 ft heavy vehicle."""
    p = pct_heavy / 100.0
    return 25.0 * (1.0 - p) + 45.0 * p


def level_of_service(delay: float, x: float | None = None) -> str:
    """LOS A-F from control delay. A lane group with v/c > 1.0 is F.

    Pass ``x=None`` for approaches and intersections, which use delay only.
    """
    if x is not None and x > 1.0:
        return "F"
    for grade, limit in zip("ABCDE", (10, 20, 35, 55, 80)):
        if delay <= limit:
            return grade
    return "F"
