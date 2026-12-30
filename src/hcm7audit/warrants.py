"""Volume-based screening against MUTCD 11th Edition signal and all-way stop warrants.

Screening only. A met warrant does not by itself justify a device; an
engineering study is required. Right-turn volume reductions, pedestrian,
crash and network warrants (Warrants 4-9) are not evaluated.

"Major" is the total of both major-street approaches. "Minor" is the more
critical (higher-volume) minor-street approach, except for the all-way stop
volume warrant, which uses the total entering from the minor-street approaches.
"""
from __future__ import annotations

import math

from .mutcd_curves import FIGURES

# Table 4C-1, 100 percent columns: (major threshold, minor threshold) by multilane flag
_COND_A = {"major": (500, 600), "minor": (150, 200)}
_COND_B = {"major": (750, 900), "minor": (75, 100)}
# Exact Table 4C-1 values (the printed table rounds some 70% and 56% entries)
_ROUNDED = {(75, 0.70): 53, (75, 0.56): 42}


def warrant1_thresholds(condition: str, major_lanes: int, minor_lanes: int,
                        percent: int = 100) -> tuple[int, int]:
    """(major, minor) thresholds from Table 4C-1 for condition "A" or "B".

    ``percent`` is 100, 80, 70 or 56.
    """
    table = _COND_A if condition == "A" else _COND_B
    factor = percent / 100.0
    values = []
    for side, lanes in (("major", major_lanes), ("minor", minor_lanes)):
        base = table[side][1 if lanes >= 2 else 0]
        values.append(_ROUNDED.get((base, factor), round(base * factor)))
    return values[0], values[1]


def _hours_meeting(hours, major_min, minor_min) -> int:
    return sum(major >= major_min and minor >= minor_min for major, minor in hours)


def warrant1(hours, major_lanes, minor_lanes, reduced: bool = False) -> dict:
    """Warrant 1, Eight-Hour Vehicular Volume.

    Met if Condition A or B holds for 8 hours at 100 percent, or both hold at
    80 percent. ``reduced`` selects the 70/56 percent columns (major-street
    speed above 40 mph or community under 10,000). The 80 percent combination
    also presumes a prior trial of other remedies, which volumes cannot show.
    """
    full, combo = (70, 56) if reduced else (100, 80)
    counts = {}
    for cond in "AB":
        for pct, label in ((full, cond), (combo, f"{cond}_combo")):
            thr = warrant1_thresholds(cond, major_lanes, minor_lanes, pct)
            counts[label] = _hours_meeting(hours, *thr)
    met_a, met_b = counts["A"] >= 8, counts["B"] >= 8
    met_combo = counts["A_combo"] >= 8 and counts["B_combo"] >= 8
    return {"met": met_a or met_b or met_combo, "condition_a_hours": counts["A"],
            "condition_b_hours": counts["B"], "combination_a_hours": counts["A_combo"],
            "combination_b_hours": counts["B_combo"]}


def curve_minor_threshold(figure: str, major: float,
                          major_lanes: int, minor_lanes: int) -> float:
    """Minor-street volume that must be exceeded on Figure 4C-1..4C-4.

    Returns infinity left of where the printed curve starts, so those points are
    conservatively treated as not meeting the warrant.
    """
    fig = FIGURES[figure]
    multi_major, multi_minor = major_lanes >= 2, minor_lanes >= 2
    key = "2x2" if multi_major and multi_minor else "2x1" if multi_major or multi_minor else "1x1"
    floor = fig["floor_multi_lane" if multi_minor else "floor_one_lane"]
    pts = fig["curves"][key]
    if major < pts[0][0]:
        return math.inf
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= major <= x1:
            return max(floor, y0 + (y1 - y0) * (major - x0) / (x1 - x0))
    return float(floor)


def hours_above_curve(figure, hours, major_lanes, minor_lanes) -> int:
    """Count hours plotting above the warrant curve."""
    return sum(minor > curve_minor_threshold(figure, major, major_lanes, minor_lanes)
               for major, minor in hours)


def warrant2(hours, major_lanes, minor_lanes, reduced: bool = False) -> dict:
    """Warrant 2, Four-Hour Vehicular Volume (Figure 4C-1, or 4C-2 if reduced)."""
    n = hours_above_curve("4C-2" if reduced else "4C-1", hours, major_lanes, minor_lanes)
    return {"met": n >= 4, "hours_above_curve": n}


def warrant3(hours, major_lanes, minor_lanes, reduced: bool = False) -> dict:
    """Warrant 3, Peak Hour, volume criterion B (Figure 4C-3, or 4C-4 if reduced).

    Criterion A needs measured stop-controlled delay and is not evaluated. The
    MUTCD says to apply this warrant only in unusual cases.
    """
    n = hours_above_curve("4C-4" if reduced else "4C-3", hours, major_lanes, minor_lanes)
    return {"met": n >= 1, "hours_above_curve": n}


def all_way_stop_volume(totals, speed85_mph: float) -> dict:
    """All-way stop Warrant D (Section 2B.16), 8-hour volume.

    ``totals`` is a list of (major entering, minor entering) units per hour.
    Met when the same 8 hours have at least 300 major and 200 minor units,
    reduced to 70 percent if the major-street 85th percentile speed exceeds
    40 mph.
    """
    factor = 0.7 if speed85_mph > 40 else 1.0
    n = _hours_meeting(totals, 300 * factor, 200 * factor)
    return {"met": n >= 8, "hours_meeting": n}


def approach_hours(node: dict, profile: list[float]) -> list[dict]:
    """Hourly approach totals: AM volumes scale the morning, PM the afternoon."""
    out = []
    for hour, factor in profile:
        volumes = node["volumes"]["AM" if hour < 12 else "PM"]
        out.append({"hour": hour,
                    **{a: round(sum(volumes[a]) * factor) for a in volumes}})
    return out


def screen(data: dict) -> list[dict]:
    """Screen every location in a scenario file."""
    results = []
    for node in data["signalized"] + data["unsignalized"]:
        hours = approach_hours(node, data["hourly_profile"])
        critical = [(h["EB"] + h["WB"], max(h["NB"], h["SB"])) for h in hours]
        totals = [(h["EB"] + h["WB"], h["NB"] + h["SB"]) for h in hours]
        major, minor = node["warrant_lanes"]["major"], node["warrant_lanes"]["minor"]
        reduced = node["speed_mph"] > 40 or node.get("isolated_community", False)
        results.append({
            "intersection": node["name"],
            "control": "signal" if "timing" in node else "two-way stop",
            "major_lanes": major, "minor_lanes": minor, "reduced_thresholds": reduced,
            "hours": [{"hour": h["hour"], "major": m, "minor": n}
                      for h, (m, n) in zip(hours, critical)],
            "warrant1": warrant1(critical, major, minor, reduced),
            "warrant2": warrant2(critical, major, minor, reduced),
            "warrant3": warrant3(critical, major, minor, reduced),
            "all_way_stop": all_way_stop_volume(totals, node["speed_mph"]),
        })
    return results
