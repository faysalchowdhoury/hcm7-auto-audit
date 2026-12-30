"""hcm7-auto-audit — interactive Streamlit app.

Upload Synchro / HCS7 / SIDRA exports (or load the real NGSIM Peachtree corridor),
then review the multi-scenario LOS/delay matrix, the automated DOT QA/QC audit, and
download the submission-ready Excel workbook and standalone HTML report.
"""
from __future__ import annotations

import io
import tempfile
from pathlib import Path

import streamlit as st

from src.parsers import parse_file, parse_paths
from src.auditor import audit
from src.exporters import (write_excel, render_html, build_comparison_table,
                           _ordered_scenarios)
from src.schema import FAILING_LOS

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "sample_data"
SEV_COLOR = {"CRITICAL": "#d73027", "WARNING": "#f0ad4e", "INFO": "#4a90d9"}
LOS_COLOR = {"A": "#1a9850", "B": "#66bd63", "C": "#a6d96a",
             "D": "#fee08b", "E": "#fc8d59", "F": "#d73027"}

st.set_page_config(page_title="HCM7 Auto-Audit", layout="wide", page_icon="🚦")


def _load_sample(path: Path):
    scen = parse_file(path)
    st.session_state["scenarios"] = scen
    st.session_state["source"] = path.name


def _los_badge(los):
    if not los:
        return "—"
    c = LOS_COLOR.get(los, "#999")
    fg = "#222" if los in ("C", "D", "E") else "#fff"
    return f"<span style='background:{c};color:{fg};padding:1px 7px;border-radius:5px;font-weight:700'>{los}</span>"


# --- sidebar -----------------------------------------------------------------

st.sidebar.title("🚦 HCM7 Auto-Audit")
st.sidebar.caption("Zero-touch HCM 7th Edition QA/QC auditor")

st.sidebar.subheader("1 · Load data")
uploaded = st.sidebar.file_uploader(
    "Upload Synchro / HCS7 / SIDRA exports",
    type=["txt", "csv", "xus"], accept_multiple_files=True)

if st.sidebar.button("📂 Load Peachtree corridor (real + projections)"):
    _load_sample(SAMPLE / "Peachtree_MultiScenario.txt")
if st.sidebar.button("📈 Load real Existing field data only"):
    _load_sample(SAMPLE / "Peachtree_Existing.txt")

if uploaded:
    tmpdir = Path(tempfile.mkdtemp())
    paths = []
    for uf in uploaded:
        p = tmpdir / uf.name
        p.write_bytes(uf.getvalue())
        paths.append(p)
    st.session_state["scenarios"] = parse_paths(paths)
    st.session_state["source"] = ", ".join(uf.name for uf in uploaded)

scenarios = st.session_state.get("scenarios")

if not scenarios:
    st.title("HCM 7th Edition QA/QC Auditor")
    st.markdown(
        "Upload **Synchro**, **HCS7**, or **SIDRA** exports in the sidebar, or click "
        "**Load Peachtree corridor** to try it on real NGSIM field data from Atlanta.\n\n"
        "The auditor parses your analysis into a unified schema, runs six HCM 7th "
        "Edition / MUTCD QA/QC checks, and generates a live-formula Excel workbook and "
        "a standalone HTML submittal report.")
    st.info("No data loaded yet — use the sidebar.")
    st.stop()

report = audit(scenarios)
scen_names = _ordered_scenarios(scenarios)
counts = report.counts
groups = {}
for sc in scenarios:
    groups.setdefault(sc.intersection_id, {})[sc.scenario] = sc

st.title("HCM 7th Edition QA/QC Auditor")
st.caption(f"Source: {st.session_state.get('source','?')} · "
           f"{len(groups)} intersection(s) · {len(scen_names)} scenario(s)")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Compliance score", report.compliance_score())
c2.metric("Critical", counts["CRITICAL"])
c3.metric("Warning", counts["WARNING"])
c4.metric("Info", counts["INFO"])

tab1, tab2, tab3 = st.tabs(["📊 LOS & Delay Matrix",
                            "🔍 DOT QA/QC Audit",
                            "📥 Export Deliverables"])

# --- Tab 1 -------------------------------------------------------------------

with tab1:
    st.subheader("Multi-scenario LOS & delay matrix")
    header = "| Intersection | " + " | ".join(scen_names) + " |"
    sep = "|" + "---|" * (len(scen_names) + 1)
    rows = [header, sep]
    for iid, g in groups.items():
        name = next(iter(g.values())).name
        cells = [name]
        base = None
        for s in scen_names:
            sc = g.get(s)
            if sc is None:
                cells.append("—")
                continue
            d = sc.overall_delay_s
            txt = f"{_los_badge(sc.overall_los)} {d:.1f}s" if d is not None else _los_badge(sc.overall_los)
            if base is not None and d is not None:
                delta = d - base
                arrow = "▲" if delta > 0 else "▼"
                txt += f" <sub>{arrow}{abs(delta):.1f}</sub>"
            if base is None and d is not None:
                base = d
            cells.append(txt)
        rows.append("| " + " | ".join(cells) + " |")
    st.markdown("\n".join(rows), unsafe_allow_html=True)

    st.subheader("Corridor bottlenecks")
    try:
        import plotly.graph_objects as go
        last = scen_names[-1]
        fig = go.Figure()
        names, delays, colors = [], [], []
        for iid, g in groups.items():
            sc = g.get(last)
            if sc and sc.overall_delay_s is not None:
                names.append(g[next(iter(g))].name if False else next(iter(g.values())).name)
                delays.append(sc.overall_delay_s)
                colors.append(LOS_COLOR.get(sc.overall_los, "#4a6fa5"))
        fig.add_bar(x=names, y=delays, marker_color=colors)
        fig.update_layout(height=360, yaxis_title=f"Overall delay (s/veh) — {last}",
                          margin=dict(t=20, b=10),
                          font=dict(family="Times New Roman"), template="plotly_white")
        st.plotly_chart(fig, use_container_width=True, theme=None)
    except Exception as e:
        st.caption(f"(install plotly for charts: {e})")

# --- Tab 2 -------------------------------------------------------------------

with tab2:
    st.subheader("Automated DOT QA/QC audit")
    sev = st.radio("Severity filter", ["ALL", "CRITICAL", "WARNING", "INFO"],
                   horizontal=True)
    findings = report.sorted() if sev == "ALL" else report.for_severity(sev)
    if not findings:
        st.success("No findings at this severity.")
    for f in findings:
        color = SEV_COLOR.get(f.severity, "#888")
        loc = f"{f.intersection_name} · {f.scenario}" + (f" · {f.movement}" if f.movement else "")
        with st.expander(f"{f.severity} · {f.rule_id} · {f.title} — {loc}"):
            st.markdown(f"<div style='border-left:5px solid {color};padding-left:10px'>"
                        f"{f.message}</div>", unsafe_allow_html=True)
            cols = st.columns(2)
            cols[0].markdown(f"**Actual:** {f.actual}")
            cols[1].markdown(f"**Expected:** {f.expected}")
            # queue-vs-storage gauge for spillback findings
            if f.rule_id == "HCM7-Q01" and f.movement:
                sc = groups.get(f.intersection_id, {}).get(f.scenario)
                m = sc.movements.get(f.movement) if sc else None
                if m and m.storage_ft and m.queue95_ft:
                    ratio = min(m.queue95_ft / m.storage_ft, 1.5)
                    st.progress(min(ratio / 1.5, 1.0),
                                text=f"95th queue {m.queue95_ft:.0f} ft / storage {m.storage_ft:.0f} ft "
                                     f"({ratio*100:.0f}%)")
            st.markdown(f"**Recommended fix:** {f.fix}")
            st.caption(f.citation)

# --- Tab 3 -------------------------------------------------------------------

with tab3:
    st.subheader("One-click submission deliverables")
    st.write("Generate the live-formula Excel workbook and the standalone HTML "
             "submittal report for this analysis.")
    col1, col2 = st.columns(2)

    with col1:
        tmp = Path(tempfile.mkdtemp()) / "audit.xlsx"
        write_excel(scenarios, report, tmp)
        st.download_button("⬇️ Excel workbook (.xlsx)", tmp.read_bytes(),
                           file_name="HCM7_QAQC_Audit.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        st.caption("Executive summary · live-formula movement comparison · filterable audit log")

    with col2:
        html_str = render_html(scenarios, report)
        st.download_button("⬇️ HTML submittal report (.html)", html_str,
                           file_name="HCM7_QAQC_Report.html", mime="text/html")
        st.caption("Self-contained, emailable: scenario filters, LOS badges, audit cards")

    with st.expander("Preview HTML report"):
        st.components.v1.html(render_html(scenarios, report), height=600, scrolling=True)
