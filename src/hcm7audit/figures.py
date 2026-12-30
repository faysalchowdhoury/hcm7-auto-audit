"""The three report figures (300 DPI, white background)."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle

from .audit import APPROACHES, PERIODS
from .warrants import curve_minor_threshold, warrant1_thresholds

INK, MUTED, GRID = "#14181f", "#5c6470", "#e4e6ea"
# Sequential yellow-to-red (ColorBrewer YlOrRd): lightness falls with each grade, so the
# order survives colour-vision deficiency and greyscale. Letters are always printed too.
LOS_COLORS = dict(zip("ABCDEF", ("#ffffb2", "#fed976", "#feb24c",
                                 "#fd8d3c", "#f03b20", "#a50026")))
BLUE, ORANGE = "#2a6fc4", "#c2541b"
SYNTHETIC_NOTE = "Hypothetical demonstration data, not field counts."

plt.rcParams.update({
    "font.family": "serif", "font.serif": ["Times New Roman", "Liberation Serif", "DejaVu Serif"],
    "mathtext.fontset": "stix",
    "text.color": INK, "axes.labelcolor": INK, "axes.edgecolor": "#9aa1ab",
    "xtick.color": MUTED, "ytick.color": MUTED, "figure.facecolor": "#FFFFFF",
    "axes.facecolor": "#FFFFFF", "savefig.facecolor": "#FFFFFF",
})


def _save(fig, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=300)
    plt.close(fig)
    return path


def _titles(fig, title: str, subtitle: str) -> None:
    fig.text(0.02, 0.975, title, fontsize=16, fontweight="bold", va="top")
    fig.text(0.02, 0.935, subtitle, fontsize=10, color=MUTED, va="top")


def _ink_on(los: str) -> str:
    return "#FFFFFF" if los in "EF" else INK


def los_heatmap(movements: list[dict], summaries: list[dict], path: Path) -> Path:
    """Figure 1: movement and intersection LOS/delay, AM above PM."""
    names = list(dict.fromkeys(s["intersection"] for s in summaries))
    fig, axes = plt.subplots(2, 1, figsize=(12, 7.6))
    fig.subplots_adjust(left=0.13, right=0.98, top=0.82, bottom=0.11, hspace=0.42)
    _titles(fig, "Corridor level of service by movement",
            "Cell: LOS letter and control delay (s/veh). * = v/c above 1.0. "
            "TR = shared through/right lane group, drawn across both columns.")
    xpos = {(a, m): i * 3 + j + i * 0.18 for i, a in enumerate(APPROACHES)
            for j, m in enumerate("LTR")}
    total_x = 12 + 4 * 0.18 + 0.1

    def cell(ax, x, y, width, los, text):
        ax.add_patch(Rectangle((x, y), width, 1, facecolor=LOS_COLORS[los],
                               edgecolor="#FFFFFF", linewidth=2))
        ax.text(x + width / 2, y + 0.5, text, ha="center", va="center",
                fontsize=9, color=_ink_on(los))

    for ax, period in zip(axes, PERIODS):
        for row, name in enumerate(names):
            for r in movements:
                if r["intersection"] != name or r["period"] != period:
                    continue
                move = "T" if r["movement"] == "TR" else r["movement"]
                mark = "*" if r["vc_ratio"] > 1.0 else ""
                cell(ax, xpos[r["approach"], move], row, 2 if r["movement"] == "TR" else 1,
                     r["los"], f"{r['los']}  {r['delay_s']:.0f}{mark}")
            s = next(s for s in summaries
                     if s["intersection"] == name and s["period"] == period)
            cell(ax, total_x, row, 1.35, s["los"], f"{s['los']}  {s['delay_s']:.0f}")
            ax.add_patch(Rectangle((total_x, row), 1.35, 1, fill=False,
                                   edgecolor=INK, linewidth=1.2))
        ax.set_xlim(0, total_x + 1.4)
        ax.set_ylim(len(names), 0)
        ax.set_yticks([i + 0.5 for i in range(len(names))], names)
        ax.set_xticks([x + 0.5 for x in xpos.values()] + [total_x + 0.68],
                      [m for _, m in xpos] + ["All"])
        ax.tick_params(length=0, labelsize=9.5)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.set_title(f"{period} peak hour", loc="left", fontsize=11.5,
                     fontweight="bold", pad=19)
        for i, a in enumerate(APPROACHES):
            ax.text(i * 3.18 + 1.5, -0.12, a, ha="center", va="bottom",
                    fontsize=10, color=MUTED, fontweight="bold")
    ranges = ("A ≤10 s", "B ≤20", "C ≤35", "D ≤55", "E ≤80", "F >80 or v/c>1")
    fig.legend(handles=[Patch(facecolor=LOS_COLORS[g], edgecolor="#9aa1ab", label=t)
                        for g, t in zip("ABCDEF", ranges)],
               loc="lower center", ncol=6, frameon=False, fontsize=9.5,
               bbox_to_anchor=(0.5, 0.025))
    fig.text(0.98, 0.008, SYNTHETIC_NOTE, ha="right", fontsize=8, color=MUTED)
    return _save(fig, path)


def vc_vs_queue(movements: list[dict], path: Path) -> Path:
    """Figure 2: v/c ratio against 95th percentile queue over storage for turn bays."""
    bays = [r for r in movements if r["storage_ratio"] is not None]
    fig, ax = plt.subplots(figsize=(11, 7.4))
    fig.subplots_adjust(left=0.08, right=0.97, top=0.86, bottom=0.14)
    _titles(fig, "Turn-bay demand versus available storage",
            "Each point is one turn bay in one peak hour. Above the horizontal line, the "
            "95th percentile queue is longer than the bay.")
    xmax = max(r["vc_ratio"] for r in bays) * 1.08
    ymax = max(r["storage_ratio"] for r in bays) * 1.12
    ax.add_patch(Rectangle((0, 1), xmax, ymax - 1, color="#fbeae6", zorder=0))
    ax.axhline(1.0, color=INK, linewidth=1.1)
    ax.axvline(1.0, color=INK, linewidth=1.1, linestyle="--")
    ax.text(0.012, 1.02, "Queue = storage length", fontsize=9, va="bottom")
    ax.text(1.008, ymax * 0.985, "v/c = 1.0", fontsize=9, va="top")
    for period, marker in zip(PERIODS, ("o", "^")):
        for r in (r for r in bays if r["period"] == period):
            ax.scatter(r["vc_ratio"], r["storage_ratio"], marker=marker, s=90,
                       color=LOS_COLORS[r["los"]], edgecolor=INK, linewidth=0.8, zorder=3)
    worst = sorted((r for r in bays if r["storage_ratio"] > 1),
                   key=lambda r: -r["storage_ratio"])[:5]
    placed: list[float] = []
    for r in worst:
        y = r["storage_ratio"]
        while any(abs(y - other) < ymax * 0.045 for other in placed):
            y -= ymax * 0.045
        placed.append(y)
        ax.annotate(
            f"{r['intersection']} {r['approach']}-{r['movement']} {r['period']}: "
            f"{r['queue95_ft']:.0f} ft in {r['storage_ft']} ft",
            (r["vc_ratio"], r["storage_ratio"]), xytext=(xmax * 0.04, y),
            fontsize=9, va="center",
            arrowprops={"arrowstyle": "-", "color": "#8a919c", "linewidth": 0.8})
    ax.set_xlim(0, xmax)
    ax.set_ylim(0, ymax)
    ax.set_xlabel("Volume-to-capacity ratio (v/c)", fontsize=11)
    ax.set_ylabel("95th percentile queue ÷ storage length", fontsize=11)
    ax.grid(color=GRID, linewidth=0.7)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    handles = [Line2D([], [], marker=m, linestyle="", markersize=9, markerfacecolor="#FFFFFF",
                      markeredgecolor=INK, label=f"{p} peak")
               for p, m in zip(PERIODS, ("o", "^"))]
    handles += [Patch(facecolor=LOS_COLORS[g], edgecolor=INK, label=f"LOS {g}")
                for g in "ABCDEF" if any(r["los"] == g for r in bays)]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.09),
              ncol=len(handles), frameon=False, fontsize=9.5)
    fig.text(0.97, 0.008, SYNTHETIC_NOTE, ha="right", fontsize=8, color=MUTED)
    return _save(fig, path)


def warrant_dashboard(results: list[dict], path: Path) -> Path:
    """Figure 3: hourly counts against warrant thresholds, plus a summary table."""
    focus = [r for r in results if r["control"] != "signal"]
    fig = plt.figure(figsize=(13, 4.0 + 3.4 * len(focus)))
    grid = fig.add_gridspec(len(focus) + 1, 3, height_ratios=[3.4] * len(focus) + [2.5],
                            left=0.065, right=0.98, top=0.855, bottom=0.04,
                            hspace=0.5, wspace=0.24)
    _titles(fig, "MUTCD 11th Edition warrant screening",
            "Dots are hourly counts for the stop-controlled candidates (filled = meets that "
            "panel's threshold). Major = both approaches; minor = busier approach.")
    for row, res in enumerate(focus):
        lanes = res["major_lanes"], res["minor_lanes"]
        pts = [(h["major"], h["minor"]) for h in res["hours"]]
        xmax = max(1500, max(p[0] for p in pts) * 1.12)
        ymax = max(420, max(p[1] for p in pts) * 1.25)
        for col in range(3):
            ax = fig.add_subplot(grid[row, col])
            ax.set_xlim(0, xmax)
            ax.set_ylim(0, ymax)
            ax.grid(color=GRID, linewidth=0.7)
            ax.set_axisbelow(True)
            ax.spines[["top", "right"]].set_visible(False)
            ax.tick_params(labelsize=8.5)
            ax.set_xlabel("Major street, vph", fontsize=9)
            ax.set_ylabel("Minor approach, vph", fontsize=9)
            pct = 70 if res["reduced_thresholds"] else 100
            if col == 0:
                w = res["warrant1"]
                passed = [False] * len(pts)
                for cond, color, style in (("A", BLUE, "-"), ("B", ORANGE, "--")):
                    mx, mn = warrant1_thresholds(cond, *lanes, pct)
                    ax.plot([mx, mx, xmax], [ymax, mn, mn], color=color, linestyle=style,
                            linewidth=1.8, label=f"Cond. {cond} ({mx}/{mn})")
                    passed = [p or (a >= mx and b >= mn) for p, (a, b) in zip(passed, pts)]
                ax.legend(fontsize=8, frameon=False, loc="upper right")
                head = (f"8-Hour: A {w['condition_a_hours']} h, B {w['condition_b_hours']} h "
                        f"(8 needed)", w["met"])
            else:
                w = res["warrant2" if col == 1 else "warrant3"]
                figure = {1: ("4C-1", "4C-2"), 2: ("4C-3", "4C-4")}[col][res["reduced_thresholds"]]
                xs = [x for x in range(0, int(xmax) + 1, 5)]
                ys = [curve_minor_threshold(figure, x, *lanes) for x in xs]
                ax.plot(*zip(*[(x, y) for x, y in zip(xs, ys) if y != float("inf")]),
                        color=INK, linewidth=1.8)
                ax.text(0.98, 0.96, f"Figure {figure}", transform=ax.transAxes,
                        ha="right", va="top", fontsize=8, color=MUTED)
                passed = [b > curve_minor_threshold(figure, a, *lanes) for a, b in pts]
                label, need = ("4-Hour", 4) if col == 1 else ("Peak Hour", 1)
                head = (f"{label}: {w['hours_above_curve']} h above, needs {need}", w["met"])
            for (a, b), ok in zip(pts, passed):
                ax.scatter(a, b, s=42, facecolor=BLUE if ok else "#FFFFFF",
                           edgecolor=BLUE, linewidth=1.3, zorder=3)
            verdict = "MET" if head[1] else "NOT MET"
            ax.set_title(f"{head[0]}  |  {verdict}", fontsize=10, loc="left",
                         fontweight="bold")
            if col == 0:
                ax.text(0, 1.14, f"{res['intersection']}  ({lanes[0]} major / {lanes[1]} minor "
                        f"lanes per approach)", transform=ax.transAxes, fontsize=12,
                        fontweight="bold")

    ax = fig.add_subplot(grid[-1, :])
    ax.axis("off")
    ax.set_title("All locations (hours meeting each criterion)", loc="left", fontsize=12,
                 fontweight="bold")

    def verdict(met, detail):
        return f"{'MET' if met else 'not met'}  ({detail})"

    body = [[r["intersection"], r["control"],
             verdict(r["warrant1"]["met"], f"A {r['warrant1']['condition_a_hours']}, "
                                           f"B {r['warrant1']['condition_b_hours']}"),
             verdict(r["warrant2"]["met"], f"{r['warrant2']['hours_above_curve']} h"),
             verdict(r["warrant3"]["met"], f"{r['warrant3']['hours_above_curve']} h"),
             verdict(r["all_way_stop"]["met"], f"{r['all_way_stop']['hours_meeting']} h")]
            for r in results]
    table = ax.table(cellText=body, bbox=[0, 0, 1, 0.97], cellLoc="center",
                     colLabels=["Location", "Control", "W1 8-Hour", "W2 4-Hour",
                                "W3 Peak Hour", "All-way stop (8-h)"])
    table.auto_set_font_size(False)
    table.set_fontsize(9.5)
    for (row, _), c in table.get_celld().items():
        c.set_edgecolor(GRID)
        text = c.get_text().get_text()
        if row == 0:
            c.set_text_props(fontweight="bold")
            c.set_facecolor("#f1f3f5")
        elif text.startswith("MET"):
            c.set_facecolor("#dceafa")
    fig.text(0.98, 0.008, "Volume screening only, not an engineering study. " + SYNTHETIC_NOTE,
             ha="right", fontsize=8, color=MUTED)
    return _save(fig, path)


def render_all(movements, summaries, warrant_results, outdir: Path) -> list[Path]:
    """Write all three figures into ``outdir``."""
    return [
        los_heatmap(movements, summaries, outdir / "fig1_los_heatmap_corridor.png"),
        vc_vs_queue(movements, outdir / "fig2_vc_vs_queue_length.png"),
        warrant_dashboard(warrant_results, outdir / "fig3_warrant_screening_dashboard.png"),
    ]
