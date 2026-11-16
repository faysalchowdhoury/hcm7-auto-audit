"""Generate publication-grade figures (Times New Roman, 300 DPI) into docs/figures/.

Figures:
  1. hcm7_audit_workflow.png     -- architecture / data-flow diagram
  2. corridor_los_queue_audit.png -- 2-panel LOS/delay shift + queue-vs-storage audit
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.parsers import parse_synchro_text
from src.auditor import audit
from src.schema import FAILING_LOS

FIGDIR = ROOT / "docs" / "figures"
NAVY = "#1F3864"
STEEL = "#4a6fa5"
RED = "#d73027"
AMBER = "#f0ad4e"
GREEN = "#1a9850"


def _use_times():
    for fam in ("Times New Roman", "Times", "Nimbus Roman", "DejaVu Serif"):
        try:
            matplotlib.rcParams["font.family"] = "serif"
            matplotlib.rcParams["font.serif"] = [fam]
            break
        except Exception:
            continue
    matplotlib.rcParams["font.size"] = 11
    matplotlib.rcParams["axes.titlesize"] = 13
    matplotlib.rcParams["axes.titleweight"] = "bold"


def fig_workflow():
    fig, ax = plt.subplots(figsize=(11, 4.6))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 44)
    ax.axis("off")

    stages = [
        (8, "Raw Exports", ["Synchro report / UTDF", "HCS7 .xus / .txt", "SIDRA .csv"], STEEL),
        (33, "Unified HCM7 Parser", ["Fault-tolerant", "IntersectionScenario", "schema"], NAVY),
        (58, "6-Rule QA/QC Engine", ["HCM7 Q01/S01/V01/T01", "MUTCD P01", "DOT LOS01"], NAVY),
        (84, "Submittal Deliverables", ["Live-formula .xlsx", "Interactive .html", "Audit log"], GREEN),
    ]
    w, h = 20, 22
    y = 22
    centers = []
    for x, title, bullets, color in stages:
        box = FancyBboxPatch((x - w / 2, y - h / 2), w, h,
                             boxstyle="round,pad=0.6,rounding_size=1.4",
                             linewidth=1.6, edgecolor=color, facecolor=color + "18")
        ax.add_patch(box)
        ax.text(x, y + h / 2 - 3.4, title, ha="center", va="center",
                fontsize=12, fontweight="bold", color=color)
        for i, b in enumerate(bullets):
            ax.text(x, y + 2.5 - i * 4.2, b, ha="center", va="center", fontsize=9.5, color="#333")
        centers.append((x, color))

    for (x0, c0), (x1, _c1) in zip(centers[:-1], centers[1:]):
        ax.add_patch(FancyArrowPatch((x0 + w / 2, y), (x1 - w / 2, y),
                                     arrowstyle="-|>", mutation_scale=20,
                                     linewidth=2.0, color="#555"))
    ax.text(50, 41, "hcm7-auto-audit  ·  zero-touch HCM 7th Edition QA/QC pipeline",
            ha="center", va="center", fontsize=13, fontweight="bold", color=NAVY)
    fig.tight_layout()
    out = FIGDIR / "hcm7_audit_workflow.png"
    fig.savefig(out, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out


def fig_corridor(scenarios):
    rep = audit(scenarios)
    # Group for plotting.
    groups = {}
    for sc in scenarios:
        groups.setdefault(sc.intersection_id, {})[sc.scenario] = sc
    order = ["Existing", "No-Build", "Build"]
    labels = ["Existing\n(NGSIM field)", "No-Build", "Build"]
    names = {iid: next(iter(g.values())).name for iid, g in groups.items()}

    fig, (axL, axR) = plt.subplots(1, 2, figsize=(12, 5.2))

    # Panel (a): overall control delay with LOS letters.
    import numpy as np
    iids = sorted(groups)
    x = np.arange(len(order)) * 1.3
    width = 0.17
    shades = ["#1F3864", "#2e5090", "#4a6fa5", "#7fa8d8", "#a9c4e4"]
    los_color = {"A": GREEN, "B": "#66bd63", "C": "#a6d96a",
                 "D": AMBER, "E": "#fc8d59", "F": RED}
    for i, iid in enumerate(iids):
        delays = [groups[iid].get(s).overall_delay_s if groups[iid].get(s) else 0 for s in order]
        bars = axL.bar(x + (i - 2) * width, delays, width, label=names[iid],
                       color=shades[i % len(shades)], edgecolor="white")
        for b, s in zip(bars, order):
            sc = groups[iid].get(s)
            if sc and sc.overall_los:
                axL.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.6,
                         sc.overall_los, ha="center", va="bottom", fontsize=9,
                         fontweight="bold", color=los_color.get(sc.overall_los, "#333"))
    axL.set_xticks(x)
    axL.set_xticklabels(labels)
    axL.set_ylabel("Intersection control delay (s/veh)")
    axL.set_title("(a) Corridor delay & LOS by scenario")
    axL.legend(fontsize=8.5, frameon=False)
    axL.grid(axis="y", linestyle=":", alpha=0.5)

    # Panel (b): 95th queue vs storage for exclusive turn bays (Build scenario).
    build = {iid: g.get("Build") for iid, g in groups.items()}
    rows = []
    for iid, sc in build.items():
        if not sc:
            continue
        for mv, m in sc.movements.items():
            if (mv.endswith("L") or mv.endswith("R")) and m.storage_ft and m.queue95_ft:
                rows.append((f"{iid}:{mv}", m.queue95_ft, m.storage_ft))
    # Keep the turn bays that matter most (largest utilization), cap for readability.
    rows.sort(key=lambda r: r[1] / r[2], reverse=True)
    rows = rows[:10]
    ylabels = [r[0] for r in rows]
    yq = np.arange(len(rows))
    q95 = [r[1] for r in rows]
    stor = [r[2] for r in rows]
    spill = [q > s for _, q, s in rows]
    axR.barh(yq, stor, color="#d9e1ef", edgecolor="#9db2d4", label="Storage (ft)")
    axR.barh(yq, q95, height=0.5,
             color=[RED if s else STEEL for s in spill], label="95th queue (ft)")
    for i, (q, s_) in enumerate(zip(q95, stor)):
        if q > s_:
            axR.text(q + 4, i, "SPILLBACK", va="center", fontsize=8,
                     color=RED, fontweight="bold")
    axR.set_yticks(yq)
    axR.set_yticklabels(ylabels, fontsize=8.5)
    axR.invert_yaxis()
    axR.set_xlabel("Length (ft)")
    axR.set_title("(b) 95th-percentile queue vs. turn-bay storage (Build)")
    axR.legend(fontsize=8.5, frameon=False, loc="lower right")
    axR.grid(axis="x", linestyle=":", alpha=0.5)

    c = rep.counts
    fig.suptitle(f"Peachtree St Corridor (NGSIM field + projections) — "
                 f"{c['CRITICAL']} critical, {c['WARNING']} warning findings",
                 fontsize=13, fontweight="bold", color=NAVY, y=1.0)
    fig.tight_layout(rect=[0, 0, 1, 0.97])
    out = FIGDIR / "corridor_los_queue_audit.png"
    fig.savefig(out, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out


def main():
    _use_times()
    FIGDIR.mkdir(parents=True, exist_ok=True)
    sample = ROOT / "sample_data"
    scen = parse_synchro_text(sample / "Peachtree_MultiScenario.txt")
    out1 = fig_workflow()
    out2 = fig_corridor(scen)
    print("wrote:")
    for o in (out1, out2):
        print("  ", o, o.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
