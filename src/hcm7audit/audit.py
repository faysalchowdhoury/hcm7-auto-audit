"""Run the signalized-intersection audit over a scenario file."""
from __future__ import annotations

import json
from pathlib import Path

from . import hcm

APPROACHES = ("EB", "WB", "NB", "SB")
MAJOR = ("EB", "WB")
PERIODS = ("AM", "PM")
PHASES = ("major_left", "major_through", "minor_left", "minor_through")
LOST_TIME_PER_PHASE = 4.0


def load_scenarios(path: str | Path) -> dict:
    """Load and validate a scenario JSON file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for node in data["signalized"]:
        for period in PERIODS:
            plan = node["timing"][period]
            total = sum(plan[p] for p in PHASES)
            if abs(total - plan["cycle"]) > 0.5:
                raise ValueError(f"{node['name']} {period}: splits sum to {total}, "
                                 f"cycle is {plan['cycle']}")
    return data


def lane_groups(node: dict, approach: str, period: str) -> list[dict]:
    """Build the lane groups (L, then T+R or TR) of one approach."""
    geo = node["geometry"][approach]
    left, thru, right = node["volumes"][period][approach]
    groups = [{"movement": "L", "volume": left, "lanes": geo["left_lanes"],
               "storage_ft": geo["left_storage_ft"], "p_right": 0.0}]
    if geo.get("right_storage_ft"):
        groups.append({"movement": "T", "volume": thru, "lanes": geo["through_lanes"],
                       "storage_ft": None, "p_right": 0.0})
        groups.append({"movement": "R", "volume": right, "lanes": 1,
                       "storage_ft": geo["right_storage_ft"], "p_right": 1.0})
    else:
        groups.append({"movement": "TR", "volume": thru + right, "lanes": geo["through_lanes"],
                       "storage_ft": None, "p_right": right / max(thru + right, 1)})
    return groups


def analyze_lane_group(node: dict, approach: str, period: str, group: dict) -> dict:
    """Capacity, delay, LOS and queue for one lane group."""
    plan = node["timing"][period]
    road = "major" if approach in MAJOR else "minor"
    turn = "left" if group["movement"] == "L" else "through"
    g = plan[f"{road}_{turn}"] - LOST_TIME_PER_PHASE
    cycle = plan["cycle"]
    arrival = node["arrival_type"][approach] if group["movement"] != "L" else 3
    rp = hcm.ARRIVAL_PLATOON_RATIO[arrival]
    flow = group["volume"] / node["phf"][period]
    s = hcm.saturation_flow(
        group["movement"], group["lanes"], node["pct_heavy"], base=node["base_sat_flow"],
        lane_width_ft=node["lane_width_ft"], area_cbd=node["cbd"], p_right=group["p_right"])
    c = hcm.capacity(s, g, cycle)
    x = flow / c
    d1 = hcm.uniform_delay(flow, s, g, cycle, rp)
    d2 = hcm.incremental_delay(x, c)
    f_lu = hcm.lane_utilization_factor(group["movement"], group["lanes"])
    q95 = hcm.back_of_queue_95(flow, s, g, cycle, group["lanes"], f_lu, rp)
    queue_ft = q95 * hcm.vehicle_spacing_ft(node["pct_heavy"])
    storage = group["storage_ft"]
    return {
        "intersection": node["name"], "period": period, "approach": approach,
        "movement": group["movement"], "lanes": group["lanes"],
        "volume_vph": group["volume"], "flow_rate_vph": flow, "sat_flow_vph": s,
        "green_s": g, "cycle_s": cycle, "capacity_vph": c, "vc_ratio": x,
        "d1_s": d1, "d2_s": d2, "delay_s": d1 + d2,
        "los": hcm.level_of_service(d1 + d2, x),
        "queue95_veh": q95, "queue95_ft": queue_ft, "storage_ft": storage,
        "storage_ratio": queue_ft / storage if storage else None,
    }


def analyze(data: dict) -> tuple[list[dict], list[dict]]:
    """Return (lane-group rows, intersection summary rows) for every period."""
    movements, summaries = [], []
    for node in data["signalized"]:
        for period in PERIODS:
            rows = [analyze_lane_group(node, a, period, grp)
                    for a in APPROACHES for grp in lane_groups(node, a, period)]
            movements.extend(rows)
            summaries.append(summarize(node, period, rows))
    return movements, summaries


def _weighted_delay(rows: list[dict]) -> float:
    total = sum(r["flow_rate_vph"] for r in rows)
    return sum(r["delay_s"] * r["flow_rate_vph"] for r in rows) / total if total else 0.0


def critical_vc(node: dict, period: str, rows: list[dict]) -> float:
    """Critical intersection v/c: X_c = sum(y_crit) C / (C - L)."""
    cycle = node["timing"][period]["cycle"]
    y_sum = 0.0
    for road in (MAJOR, ("NB", "SB")):
        for lefts in (True, False):
            y_sum += max(r["flow_rate_vph"] / r["sat_flow_vph"] for r in rows
                         if r["approach"] in road and (r["movement"] == "L") == lefts)
    lost = LOST_TIME_PER_PHASE * len(PHASES)
    return y_sum * cycle / (cycle - lost)


def summarize(node: dict, period: str, rows: list[dict]) -> dict:
    """Flow-weighted approach and intersection delay, LOS and audit counts."""
    out = {"intersection": node["name"], "period": period,
           "cycle_s": node["timing"][period]["cycle"]}
    for a in APPROACHES:
        delay = _weighted_delay([r for r in rows if r["approach"] == a])
        out[f"{a}_delay_s"] = delay
        out[f"{a}_los"] = hcm.level_of_service(delay)
    delay = _weighted_delay(rows)
    out.update({
        "delay_s": delay, "los": hcm.level_of_service(delay),
        "critical_vc": critical_vc(node, period, rows),
        "max_vc": max(r["vc_ratio"] for r in rows),
        "movements_over_capacity": sum(r["vc_ratio"] > 1.0 for r in rows),
        "movements_los_e_or_f": sum(r["los"] in "EF" for r in rows),
        "bays_over_storage": sum((r["storage_ratio"] or 0) > 1.0 for r in rows),
    })
    return out
