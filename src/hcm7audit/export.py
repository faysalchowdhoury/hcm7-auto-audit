"""CSV export of the audit tables."""
from __future__ import annotations

import csv
from pathlib import Path


def _fmt(value):
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.3f}" if abs(value) < 5 else f"{value:.1f}"
    return value


def write_csv(rows: list[dict], path: Path) -> Path:
    """Write dict rows to CSV using the first row's keys as the header."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows({k: _fmt(v) for k, v in row.items()} for row in rows)
    return path


def warrant_table(results: list[dict]) -> list[dict]:
    """Flatten warrant screening results to one row per location."""
    rows = []
    for r in results:
        w1, w2, w3, aws = r["warrant1"], r["warrant2"], r["warrant3"], r["all_way_stop"]
        rows.append({
            "intersection": r["intersection"], "control": r["control"],
            "major_lanes": r["major_lanes"], "minor_lanes": r["minor_lanes"],
            "reduced_thresholds": r["reduced_thresholds"],
            "w1_condA_hours": w1["condition_a_hours"],
            "w1_condB_hours": w1["condition_b_hours"],
            "w1_comboA_hours": w1["combination_a_hours"],
            "w1_comboB_hours": w1["combination_b_hours"],
            "w1_met": w1["met"],
            "w2_hours_above_curve": w2["hours_above_curve"], "w2_met": w2["met"],
            "w3_hours_above_curve": w3["hours_above_curve"], "w3_met": w3["met"],
            "aws_hours": aws["hours_meeting"], "aws_met": aws["met"],
        })
    return rows
