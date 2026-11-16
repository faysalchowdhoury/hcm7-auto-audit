"""Submission-ready deliverable exporters: live-formula Excel and standalone HTML.

The Excel workbook deliberately writes *Excel formulas* (not pre-computed values)
for delta and spillback columns so a reviewer can trace and re-run the math in the
workbook itself. The HTML report is a single self-contained file (inline CSS +
vanilla JS) that can be emailed directly to a DOT reviewer.
"""
from __future__ import annotations

import html
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from .auditor import AuditReport, Finding
from .schema import FAILING_LOS, IntersectionScenario, MOVEMENTS

# Canonical scenario display order.
SCENARIO_ORDER = ["Existing", "Existing_2026", "No-Build", "NoBuild_2030",
                  "Build", "Build_2030", "Design Year"]


def _scenario_sort_key(name: str) -> tuple:
    for i, n in enumerate(SCENARIO_ORDER):
        if n.lower().replace("-", "").replace("_", "") in name.lower().replace("-", "").replace("_", ""):
            return (i, name)
    return (len(SCENARIO_ORDER), name)


def _group(scenarios: List[IntersectionScenario]):
    g: Dict[str, Dict[str, IntersectionScenario]] = {}
    for sc in scenarios:
        g.setdefault(sc.intersection_id, {})[sc.scenario] = sc
    return g


def _ordered_scenarios(scenarios: List[IntersectionScenario]) -> List[str]:
    names = sorted({sc.scenario for sc in scenarios}, key=_scenario_sort_key)
    return names


@dataclass
class ComparisonRow:
    intersection_id: str
    intersection_name: str
    movement: str
    by_scenario: Dict[str, Dict[str, Optional[float]]]  # scenario -> {delay, los, vc, q95, storage}


def build_comparison_table(scenarios: List[IntersectionScenario]) -> List[ComparisonRow]:
    """Movement-by-movement rows spanning all scenarios of each intersection."""
    groups = _group(scenarios)
    scen_names = _ordered_scenarios(scenarios)
    rows: List[ComparisonRow] = []
    for iid, group in groups.items():
        name = next(iter(group.values())).name
        for mv in MOVEMENTS:
            if not any(mv in sc.movements for sc in group.values()):
                continue
            by: Dict[str, Dict[str, Optional[float]]] = {}
            for s in scen_names:
                sc = group.get(s)
                m = sc.movements.get(mv) if sc else None
                by[s] = {
                    "delay": m.delay_s if m else None,
                    "los": m.los if m else None,
                    "vc": m.vc_ratio if m else None,
                    "q95": m.queue95_ft if m else None,
                    "storage": m.storage_ft if m else None,
                }
            rows.append(ComparisonRow(iid, name, mv, by))
    return rows


# --- Excel -------------------------------------------------------------------

def write_excel(scenarios: List[IntersectionScenario], report: AuditReport,
                path: str | Path) -> Path:
    """Write the three-tab submission workbook. Returns the output path."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    scen_names = _ordered_scenarios(scenarios)
    groups = _group(scenarios)

    head_fill = PatternFill("solid", fgColor="1F3864")
    head_font = Font(color="FFFFFF", bold=True)
    sub_fill = PatternFill("solid", fgColor="D6DCE5")
    fail_fill = PatternFill("solid", fgColor="F8CBAD")   # LOS E/F
    crit_fill = PatternFill("solid", fgColor="FFC7CE")
    warn_fill = PatternFill("solid", fgColor="FFEB9C")
    info_fill = PatternFill("solid", fgColor="DDEBF7")
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center")

    def style_header(ws, row, ncols):
        for c in range(1, ncols + 1):
            cell = ws.cell(row=row, column=c)
            cell.fill = head_fill
            cell.font = head_font
            cell.alignment = center
            cell.border = border

    # --- Tab 1: Executive_Summary ---
    ws1 = wb.active
    ws1.title = "Executive_Summary"
    ws1["A1"] = "HCM 7th Edition QA/QC — Executive Summary"
    ws1["A1"].font = Font(size=14, bold=True, color="1F3864")
    ws1.merge_cells(start_row=1, start_column=1, end_row=1, end_column=2 + len(scen_names))

    hdr = ["Intersection", "Metric"] + scen_names
    r = 3
    for c, title in enumerate(hdr, start=1):
        ws1.cell(row=r, column=c, value=title)
    style_header(ws1, r, len(hdr))

    r += 1
    for iid, group in groups.items():
        name = next(iter(group.values())).name
        metrics = [
            ("Overall Delay (s)", lambda sc: sc.overall_delay_s),
            ("Overall LOS", lambda sc: sc.overall_los),
            ("Worst Movement", _worst_movement),
            ("QA/QC Flags", None),  # filled below from report
        ]
        start = r
        for mi, (label, fn) in enumerate(metrics):
            ws1.cell(row=r, column=1, value=name if mi == 0 else None)
            ws1.cell(row=r, column=2, value=label)
            for ci, s in enumerate(scen_names, start=3):
                sc = group.get(s)
                if label == "QA/QC Flags":
                    val = sum(1 for f in report.findings
                              if f.intersection_id == iid and f.scenario == s)
                elif sc is None:
                    val = "—"
                else:
                    val = fn(sc)
                cell = ws1.cell(row=r, column=ci, value=_fmt(val))
                cell.alignment = center
                if label == "Overall LOS" and isinstance(val, str) and val in FAILING_LOS:
                    cell.fill = fail_fill
            r += 1
        if start != r:
            ws1.merge_cells(start_row=start, start_column=1, end_row=r - 1, end_column=1)
            ws1.cell(row=start, column=1).alignment = Alignment(vertical="center", horizontal="left")
        r += 1

    for c in range(1, len(hdr) + 1):
        ws1.column_dimensions[get_column_letter(c)].width = 18 if c <= 2 else 15

    # --- Tab 2: Movement_Comparison (live formulas) ---
    ws2 = wb.create_sheet("Movement_Comparison")
    rows = build_comparison_table(scenarios)
    # Columns: Intersection, Movement, then per-scenario Delay & LOS & Q95 & Storage,
    # then formula columns Delay Delta (last-first) and Spillback check.
    base_cols = ["Intersection", "Movement"]
    per = []
    for s in scen_names:
        per += [f"{s} Delay", f"{s} LOS", f"{s} Q95", f"{s} Stor"]
    formula_cols = ["Delay Δ (Build-Exist)", "Spillback (Build)"]
    header = base_cols + per + formula_cols
    for c, t in enumerate(header, start=1):
        ws2.cell(row=1, column=c, value=t)
    style_header(ws2, 1, len(header))

    # locate column letters for first/last scenario delay and build q95/storage
    first_scen = scen_names[0]
    last_scen = scen_names[-1]

    def col_of(scn, field):
        idx = len(base_cols) + scen_names.index(scn) * 4 + {"Delay": 1, "LOS": 2, "Q95": 3, "Stor": 4}[field]
        return get_column_letter(idx)

    rr = 2
    for row in rows:
        ws2.cell(row=rr, column=1, value=row.intersection_name)
        ws2.cell(row=rr, column=2, value=row.movement)
        cidx = len(base_cols) + 1
        for s in scen_names:
            d = row.by_scenario[s]
            dcell = ws2.cell(row=rr, column=cidx, value=_num_or_blank(d["delay"]))
            lcell = ws2.cell(row=rr, column=cidx + 1, value=d["los"] or "")
            ws2.cell(row=rr, column=cidx + 2, value=_num_or_blank(d["q95"]))
            ws2.cell(row=rr, column=cidx + 3, value=_num_or_blank(d["storage"]))
            if d["los"] in FAILING_LOS:
                lcell.fill = fail_fill
            cidx += 4
        # Live formulas (no hardcoded calculated values).
        f_first = f"{col_of(first_scen, 'Delay')}{rr}"
        f_last = f"{col_of(last_scen, 'Delay')}{rr}"
        delta_col = len(header) - 1
        spill_col = len(header)
        ws2.cell(row=rr, column=delta_col,
                 value=f"=IF(OR({f_last}=\"\",{f_first}=\"\"),\"\",{f_last}-{f_first})")
        q = f"{col_of(last_scen, 'Q95')}{rr}"
        st = f"{col_of(last_scen, 'Stor')}{rr}"
        ws2.cell(row=rr, column=spill_col,
                 value=f"=IF({st}=\"\",\"\",IF({q}>{st},\"SPILLBACK\",\"OK\"))")
        rr += 1

    # Conditional formatting: red fill where spillback text appears.
    from openpyxl.formatting.rule import CellIsRule
    spill_letter = get_column_letter(len(header))
    ws2.conditional_formatting.add(
        f"{spill_letter}2:{spill_letter}{rr - 1}",
        CellIsRule(operator="equal", formula=['"SPILLBACK"'], fill=crit_fill))
    for c in range(1, len(header) + 1):
        ws2.column_dimensions[get_column_letter(c)].width = 13
    ws2.column_dimensions["A"].width = 22
    ws2.freeze_panes = "C2"

    # --- Tab 3: QA_QC_Audit_Log ---
    ws3 = wb.create_sheet("QA_QC_Audit_Log")
    log_hdr = ["Severity", "Rule ID", "Title", "Intersection", "Scenario",
               "Movement", "Actual", "Expected", "Recommended Fix", "Citation"]
    for c, t in enumerate(log_hdr, start=1):
        ws3.cell(row=1, column=c, value=t)
    style_header(ws3, 1, len(log_hdr))
    fill_for = {"CRITICAL": crit_fill, "WARNING": warn_fill, "INFO": info_fill}
    rr = 2
    for f in report.sorted():
        vals = [f.severity, f.rule_id, f.title, f.intersection_name, f.scenario,
                f.movement or "", f.actual, f.expected, f.fix, f.citation]
        for c, v in enumerate(vals, start=1):
            cell = ws3.cell(row=rr, column=c, value=v)
            cell.alignment = Alignment(vertical="top", wrap_text=c in (3, 7, 8, 9, 10))
            cell.border = border
        ws3.cell(row=rr, column=1).fill = fill_for.get(f.severity, info_fill)
        rr += 1
    widths = [11, 11, 26, 22, 14, 10, 18, 22, 40, 30]
    for c, w in enumerate(widths, start=1):
        ws3.column_dimensions[get_column_letter(c)].width = w
    ws3.auto_filter.ref = f"A1:{get_column_letter(len(log_hdr))}{max(1, rr - 1)}"
    ws3.freeze_panes = "A2"

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


def _worst_movement(sc: IntersectionScenario) -> str:
    worst = None
    for mv, m in sc.movements.items():
        if m.delay_s is None:
            continue
        if worst is None or m.delay_s > worst[1]:
            worst = (mv, m.delay_s)
    if worst is None:
        return "—"
    return f"{worst[0]} ({worst[1]:.0f}s)"


def _fmt(v):
    if v is None:
        return "—"
    if isinstance(v, float):
        return round(v, 1)
    return v


def _num_or_blank(v):
    return round(v, 1) if isinstance(v, (int, float)) else ""


# --- HTML --------------------------------------------------------------------

_LOS_COLORS = {
    "A": "#1a9850", "B": "#66bd63", "C": "#a6d96a",
    "D": "#fee08b", "E": "#fc8d59", "F": "#d73027",
}
_SEV_COLOR = {"CRITICAL": "#d73027", "WARNING": "#f0ad4e", "INFO": "#4a90d9"}


def write_html(scenarios: List[IntersectionScenario], report: AuditReport,
               path: str | Path, title: str = "HCM 7th Edition QA/QC Audit Report") -> Path:
    """Write a self-contained single-file HTML submission report."""
    html_str = render_html(scenarios, report, title)
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html_str, encoding="utf-8")
    return out


def render_html(scenarios: List[IntersectionScenario], report: AuditReport,
                title: str = "HCM 7th Edition QA/QC Audit Report") -> str:
    e = html.escape
    scen_names = _ordered_scenarios(scenarios)
    groups = _group(scenarios)
    counts = report.counts
    score = report.compliance_score()
    corridor = next((sc.corridor for sc in scenarios if sc.corridor), None)

    def los_badge(los: Optional[str]) -> str:
        if not los:
            return '<span class="badge" style="background:#ccc">—</span>'
        color = _LOS_COLORS.get(los, "#999")
        fg = "#222" if los in ("C", "D", "E") else "#fff"
        return f'<span class="badge" style="background:{color};color:{fg}">{e(los)}</span>'

    # Executive matrix.
    exec_rows = []
    for iid, group in groups.items():
        name = next(iter(group.values())).name
        cells = [f"<td class='name'>{e(name)}</td>"]
        for s in scen_names:
            sc = group.get(s)
            if sc is None:
                cells.append("<td>—</td>")
                continue
            flags = sum(1 for f in report.findings
                        if f.intersection_id == iid and f.scenario == s)
            delay = f"{sc.overall_delay_s:.1f}s" if sc.overall_delay_s is not None else "—"
            cells.append(
                f"<td>{los_badge(sc.overall_los)} {delay}"
                f"<div class='flagline'>{flags} flag{'s' if flags != 1 else ''}</div></td>")
        exec_rows.append("<tr>" + "".join(cells) + "</tr>")

    # Movement comparison with queue-to-storage progress bars.
    comp_rows = []
    for row in build_comparison_table(scenarios):
        tds = [f"<td class='name'>{e(row.intersection_name)}</td><td>{e(row.movement)}</td>"]
        for s in scen_names:
            d = row.by_scenario[s]
            delay = f"{d['delay']:.1f}" if d["delay"] is not None else "—"
            bar = ""
            if d["q95"] is not None and d["storage"]:
                ratio = d["q95"] / d["storage"]
                pct = min(100, ratio * 100)
                bc = "#d73027" if ratio > 1 else ("#f0ad4e" if ratio > 0.9 else "#4a90d9")
                bar = (f"<div class='bar'><div class='fill' style='width:{pct:.0f}%;"
                       f"background:{bc}'></div></div>"
                       f"<div class='barlabel'>Q95 {d['q95']:.0f}/{d['storage']:.0f} ft</div>")
            tds.append(f"<td data-scenario='{e(s)}'>{los_badge(d['los'])} {delay}{bar}</td>")
        comp_rows.append("<tr>" + "".join(tds) + "</tr>")

    # Audit cards.
    cards = []
    for f in report.sorted():
        color = _SEV_COLOR.get(f.severity, "#888")
        cards.append(f"""
      <div class="card {f.severity}" data-sev="{f.severity}">
        <div class="card-head" style="border-left:6px solid {color}">
          <span class="sev" style="background:{color}">{f.severity}</span>
          <span class="rule">{e(f.rule_id)}</span>
          <span class="ctitle">{e(f.title)}</span>
          <span class="loc">{e(f.intersection_name)} · {e(f.scenario)}{(' · ' + e(f.movement)) if f.movement else ''}</span>
          <span class="chev">▾</span>
        </div>
        <div class="card-body">
          <p>{e(f.message)}</p>
          <div class="kv"><b>Actual:</b> {e(f.actual)} &nbsp; <b>Expected:</b> {e(f.expected)}</div>
          <div class="fix"><b>Fix:</b> {e(f.fix)}</div>
          <div class="cite">{e(f.citation)}</div>
        </div>
      </div>""")

    scen_filter = "".join(
        f'<option value="{e(s)}">{e(s)}</option>' for s in scen_names)

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<style>
 :root {{ --ink:#1f2d3d; --line:#e3e8ee; --bg:#f5f7fa; }}
 * {{ box-sizing:border-box; }}
 body {{ font-family:'Segoe UI',Arial,sans-serif; margin:0; color:var(--ink); background:var(--bg); }}
 header {{ background:#1F3864; color:#fff; padding:22px 28px; }}
 header h1 {{ margin:0 0 4px; font-size:22px; }}
 header .sub {{ opacity:.85; font-size:13px; }}
 .wrap {{ max-width:1180px; margin:0 auto; padding:18px 16px 60px; }}
 .scorebar {{ display:flex; gap:14px; flex-wrap:wrap; margin:18px 0; }}
 .kpi {{ background:#fff; border:1px solid var(--line); border-radius:10px; padding:14px 18px; min-width:120px; }}
 .kpi .n {{ font-size:28px; font-weight:700; }}
 .kpi .l {{ font-size:12px; text-transform:uppercase; letter-spacing:.04em; color:#6b7684; }}
 h2 {{ font-size:16px; border-bottom:2px solid #1F3864; padding-bottom:6px; margin-top:30px; }}
 table {{ border-collapse:collapse; width:100%; background:#fff; font-size:13px; }}
 th,td {{ border:1px solid var(--line); padding:7px 9px; text-align:center; vertical-align:top; }}
 th {{ background:#1F3864; color:#fff; }}
 td.name {{ text-align:left; font-weight:600; }}
 .badge {{ display:inline-block; min-width:20px; padding:1px 7px; border-radius:5px; font-weight:700; font-size:12px; }}
 .flagline {{ font-size:11px; color:#6b7684; margin-top:3px; }}
 .bar {{ height:7px; background:#edf0f4; border-radius:4px; margin:4px 0 2px; overflow:hidden; }}
 .bar .fill {{ height:100%; }}
 .barlabel {{ font-size:10px; color:#6b7684; }}
 .controls {{ display:flex; gap:10px; flex-wrap:wrap; align-items:center; margin:12px 0; }}
 .controls button, .controls select {{ padding:6px 12px; border:1px solid #c3ccd6; background:#fff; border-radius:7px; cursor:pointer; font-size:13px; }}
 .controls button.active {{ background:#1F3864; color:#fff; border-color:#1F3864; }}
 .card {{ background:#fff; border:1px solid var(--line); border-radius:9px; margin:10px 0; overflow:hidden; }}
 .card-head {{ display:flex; gap:10px; align-items:center; padding:10px 12px; cursor:pointer; flex-wrap:wrap; }}
 .sev {{ color:#fff; font-size:11px; font-weight:700; padding:2px 8px; border-radius:5px; }}
 .rule {{ font-family:Consolas,monospace; font-size:12px; color:#6b7684; }}
 .ctitle {{ font-weight:600; }}
 .loc {{ font-size:12px; color:#6b7684; margin-left:auto; }}
 .chev {{ transition:transform .15s; }}
 .card.open .chev {{ transform:rotate(180deg); }}
 .card-body {{ display:none; padding:4px 16px 14px; font-size:13px; line-height:1.5; }}
 .card.open .card-body {{ display:block; }}
 .card-body .kv, .card-body .fix {{ margin:6px 0; }}
 .card-body .cite {{ font-size:11px; color:#8a94a1; margin-top:6px; }}
 footer {{ text-align:center; color:#8a94a1; font-size:12px; padding:20px; }}
</style></head>
<body>
<header>
  <h1>{e(title)}</h1>
  <div class="sub">{e(corridor or 'Capacity analysis')} · {len(groups)} intersection(s) · {len(scen_names)} scenario(s) · generated by hcm7-auto-audit</div>
</header>
<div class="wrap">

  <div class="scorebar">
    <div class="kpi"><div class="n">{score}</div><div class="l">Compliance score</div></div>
    <div class="kpi"><div class="n" style="color:{_SEV_COLOR['CRITICAL']}">{counts['CRITICAL']}</div><div class="l">Critical</div></div>
    <div class="kpi"><div class="n" style="color:{_SEV_COLOR['WARNING']}">{counts['WARNING']}</div><div class="l">Warning</div></div>
    <div class="kpi"><div class="n" style="color:{_SEV_COLOR['INFO']}">{counts['INFO']}</div><div class="l">Info</div></div>
  </div>

  <h2>Multi-Scenario LOS &amp; Delay Matrix</h2>
  <table>
    <tr><th>Intersection</th>{"".join(f"<th>{e(s)}</th>" for s in scen_names)}</tr>
    {"".join(exec_rows)}
  </table>

  <h2>Movement Comparison</h2>
  <div class="controls">
    <label>Show scenario:
      <select id="scenSel" onchange="filterScenario(this.value)">
        <option value="__all__">All scenarios</option>
        {scen_filter}
      </select>
    </label>
  </div>
  <table id="compTable">
    <tr><th>Intersection</th><th>Mvmt</th>{"".join(f"<th data-scenario='{e(s)}'>{e(s)}</th>" for s in scen_names)}</tr>
    {"".join(comp_rows)}
  </table>

  <h2>Automated DOT QA/QC Audit ({len(report.findings)} findings)</h2>
  <div class="controls">
    <button class="active" data-filter="ALL" onclick="filterSev(this,'ALL')">All</button>
    <button data-filter="CRITICAL" onclick="filterSev(this,'CRITICAL')">Critical ({counts['CRITICAL']})</button>
    <button data-filter="WARNING" onclick="filterSev(this,'WARNING')">Warning ({counts['WARNING']})</button>
    <button data-filter="INFO" onclick="filterSev(this,'INFO')">Info ({counts['INFO']})</button>
  </div>
  <div id="cards">
    {"".join(cards) if cards else "<p>No QA/QC issues detected.</p>"}
  </div>
</div>
<footer>HCM 7th Edition / MUTCD automated QA/QC · citations are advisory; confirm against the current manuals and agency policy.</footer>
<script>
 document.querySelectorAll('.card-head').forEach(function(h){{
   h.addEventListener('click', function(){{ h.parentElement.classList.toggle('open'); }});
 }});
 function filterSev(btn, sev){{
   document.querySelectorAll('.controls [data-filter]').forEach(function(b){{ b.classList.remove('active'); }});
   btn.classList.add('active');
   document.querySelectorAll('.card').forEach(function(c){{
     c.style.display = (sev==='ALL' || c.dataset.sev===sev) ? '' : 'none';
   }});
 }}
 function filterScenario(val){{
   document.querySelectorAll('#compTable [data-scenario]').forEach(function(el){{
     el.style.display = (val==='__all__' || el.dataset.scenario===val) ? '' : 'none';
   }});
 }}
</script>
</body></html>"""
