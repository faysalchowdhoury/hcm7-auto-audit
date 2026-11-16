"""Write IntersectionScenario objects back out as Synchro-style text and UTDF CSV.

Used to serialise the NGSIM field-measured corridor (and its projection scenarios)
into the same formats the parsers consume, so the published sample data is exactly
what a practitioner would feed the tool.
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, List

from .schema import IntersectionScenario, MOVEMENTS

_SYN_ORDER = ["EBL", "EBT", "EBR", "WBL", "WBT", "WBR",
              "NBL", "NBT", "NBR", "SBL", "SBT", "SBR"]


def _fmt(v, nd=0):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def to_synchro_text(scenarios: List[IntersectionScenario], path: str | Path,
                    header: str = "") -> Path:
    """Serialise several intersection-scenarios into one Synchro/HCM text report."""
    lines: List[str] = []
    if header:
        lines.append(header.rstrip() + "\n")
    for sc in scenarios:
        present = [m for m in _SYN_ORDER if m in sc.movements]
        lines.append("HCM 7th Edition Signalized Intersection Summary")
        lines.append(f"{sc.intersection_id}: {sc.name}{'':>12}Scenario: {sc.scenario}")
        lines.append(f"Intersection: {sc.intersection_id}   "
                     f"Control Type: {getattr(sc.control_type,'value',sc.control_type)}   "
                     f"Methodology: {getattr(sc.methodology,'value',sc.methodology)}")
        cyc = _fmt(sc.cycle_length_s)
        lines.append(f"Cycle Length (s): {cyc}   Corridor: {sc.corridor or '-'}")
        lines.append("")
        lines.append(f"{'Movement':<22}" + "".join(f"{m:>8}" for m in present))

        def row(label, attr, nd=0):
            cells = []
            for m in present:
                cells.append(_fmt(getattr(sc.movements[m], attr), nd))
            return f"{label:<22}" + "".join(f"{c:>8}" for c in cells)

        lines.append(row("Lane Configurations", "lane_config"))
        lines.append(row("Storage Length (ft)", "storage_ft"))
        lines.append(row("Volume (veh/h)", "volume_vph"))
        lines.append(row("Peak Hour Factor", "phf", 2))
        lines.append(row("Heavy Vehicles (%)", "heavy_veh_pct", 1))
        lines.append(row("Sat Flow (veh/h/ln)", "sat_flow_vphgpl"))
        lines.append(row("v/c Ratio", "vc_ratio", 2))
        lines.append(row("Control Delay (s)", "delay_s", 1))
        lines.append(row("LOS", "los"))
        lines.append(row("Queue 50th (ft)", "queue50_ft"))
        lines.append(row("Queue 95th (ft)", "queue95_ft"))
        lines.append(row("Phase Split (s)", "split_s"))
        lines.append("")
        lines.append("Intersection Summary")
        lines.append(f"Overall Delay (s): {_fmt(sc.overall_delay_s,1)}   "
                     f"Overall LOS: {sc.overall_los or '-'}")
        lines.append(f"Yellow (s): {_fmt(sc.yellow_s,1)}   All-Red (s): {_fmt(sc.all_red_s,1)}")
        lines.append(f"Crosswalk Length (ft): {_fmt(sc.crosswalk_ft)}   "
                     f"Ped Clearance FDW (s): {_fmt(sc.ped_clearance_s,1)}")
        lines.append("")
        lines.append("")
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def to_utdf_csv(scenarios: List[IntersectionScenario], path: str | Path) -> Path:
    """Serialise one scenario's intersections into a Synchro UTDF CSV."""
    if not scenarios:
        raise ValueError("no scenarios")
    scenario_name = scenarios[0].scenario
    corridor = scenarios[0].corridor or ""
    rows: List[List] = [["[Network]"], ["Scenario", scenario_name],
                        ["Corridor", corridor], []]

    def section(tag, recname, attr, nd=0):
        rows.append([f"[{tag}]"])
        rows.append(["RECORDNAME", "INTID", "NAME", "CONTROL"] + MOVEMENTS)
        for sc in scenarios:
            ctrl = getattr(sc.control_type, "value", sc.control_type)
            vals = []
            for mv in MOVEMENTS:
                m = sc.movements.get(mv)
                v = getattr(m, attr) if m else None
                vals.append(_fmt(v, nd) if v is not None else "")
            rows.append([recname, sc.intersection_id, sc.name, ctrl] + vals)
        rows.append([])

    section("Lanes", "Lanes", "lanes")
    section("Volume", "Volume", "volume_vph")
    section("Storage", "Storage", "storage_ft")
    section("PHF", "PHF", "phf", 2)
    section("HeavyVeh", "Heavy", "heavy_veh_pct", 1)
    section("SatFlow", "SatFlow", "sat_flow_vphgpl")
    section("VC", "VC", "vc_ratio", 2)
    section("Delay", "Delay", "delay_s", 1)
    section("Queue95", "Queue95", "queue95_ft")
    section("Queue50", "Queue50", "queue50_ft")
    section("Splits", "Split", "split_s")

    rows.append(["[Timing]"])
    rows.append(["RECORDNAME", "INTID", "NAME", "CONTROL", "VALUE"])
    for sc in scenarios:
        ctrl = getattr(sc.control_type, "value", sc.control_type)
        def t(rec, v):
            if v is not None:
                rows.append([rec, sc.intersection_id, sc.name, ctrl, _fmt(v, 1)])
        t("CycleLength", sc.cycle_length_s)
        t("Yellow", sc.yellow_s)
        t("AllRed", sc.all_red_s)
        t("Crosswalk", sc.crosswalk_ft)
        t("PedClearance", sc.ped_clearance_s)
        t("OverallDelay", sc.overall_delay_s)
    rows.append([])

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(rows)
    return out
