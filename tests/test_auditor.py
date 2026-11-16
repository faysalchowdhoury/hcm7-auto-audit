"""Tests: parser accuracy (Synchro + UTDF), all six QA/QC rules, real-data audit,
and xlsx formula integrity.

The sample data is built from real NGSIM Peachtree field measurements
(scripts/build_sample.py). The committed sample files are fixed, so these tests are
deterministic even though the underlying download is gitignored.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SAMPLE = ROOT / "sample_data"

from src.parsers import parse_synchro_text, parse_utdf_csv, parse_file, parse_paths
from src.auditor import (
    AuditConfig, audit,
    rule_queue_spillback, rule_ped_clearance, rule_sat_flow,
    rule_phf_hv_consistency, rule_cycle_lost_time, rule_mitigation_trigger,
)
from src.schema import ControlType, IntersectionScenario, Methodology, new_movement
from src.exporters import write_excel, build_comparison_table

EXISTING = SAMPLE / "Peachtree_Existing.txt"
MULTI = SAMPLE / "Peachtree_MultiScenario.txt"


# --- fixtures ----------------------------------------------------------------

@pytest.fixture(scope="module")
def existing():
    return parse_synchro_text(EXISTING)


@pytest.fixture(scope="module")
def demo():
    return parse_synchro_text(MULTI)


@pytest.fixture(scope="module")
def demo_utdf():
    scen = []
    for name in ("Existing", "NoBuild", "Build"):
        scen += parse_utdf_csv(SAMPLE / f"Peachtree_MultiScenario_{name}.utdf.csv")
    return scen


def _get(scen, iid, scenario):
    for s in scen:
        if s.intersection_id == iid and s.scenario == scenario:
            return s
    raise AssertionError(f"no {iid}/{scenario}")


# --- parser accuracy ---------------------------------------------------------

def test_existing_parses_five_real_intersections(existing):
    assert len(existing) == 5
    s = _get(existing, "1", "Existing")
    assert s.name == "Peachtree St & 10th St"
    assert s.control_type == ControlType.SIGNALIZED
    assert s.methodology == Methodology.HCM7
    assert "Peachtree" in (s.corridor or "")
    assert s.cycle_length_s == 90            # coded design input
    # main-street through movements are always present and measured
    assert s.movements["NBT"].volume_vph and s.movements["NBT"].volume_vph > 0
    assert s.movements["NBT"].los in set("ABCDEF")


def test_existing_measured_vs_coded_fields(existing):
    s = _get(existing, "1", "Existing")
    nbl = s.movements["NBL"]
    assert nbl.storage_ft == 250            # coded (not measured by NGSIM)
    assert nbl.phf == pytest.approx(0.92)   # coded
    assert nbl.volume_vph is not None       # measured
    assert nbl.queue95_ft is not None       # measured
    assert s.crosswalk_ft == 60 and s.ped_clearance_s == 18


def test_utdf_matches_synchro(demo, demo_utdf):
    """Synchro-text and UTDF encodings of the same corridor must agree."""
    for iid in ("1", "2", "3", "4", "5"):
        for sc in ("Existing", "No-Build", "Build"):
            a = _get(demo, iid, sc)
            b_sc = "No-Build" if sc == "No-Build" else sc
            b = _get(demo_utdf, iid, b_sc)
            for mv in ("NBT", "SBT"):
                ma, mb = a.movements.get(mv), b.movements.get(mv)
                if ma is None or mb is None:
                    continue
                assert ma.volume_vph == mb.volume_vph, (iid, sc, mv)
                assert ma.queue95_ft == mb.queue95_ft, (iid, sc, mv)
                assert ma.delay_s == pytest.approx(mb.delay_s), (iid, sc, mv)
            assert a.cycle_length_s == b.cycle_length_s
            assert a.crosswalk_ft == b.crosswalk_ft


def test_dispatcher_routes_by_content():
    txt = parse_file(EXISTING)
    csvs = parse_file(SAMPLE / "Peachtree_Existing.utdf.csv")
    assert len(txt) == 5 and len(csvs) == 5
    assert txt[0].source_software.startswith("Synchro")
    assert csvs[0].source_software == "Synchro UTDF"


def test_parse_paths_tolerates_bad_file(tmp_path):
    bad = tmp_path / "junk.txt"
    bad.write_text("not a report at all")
    res = parse_paths([EXISTING, bad])
    assert len(res) == 5


# --- rule 1: queue spillback (HCM7-Q01) --------------------------------------

def test_rule_queue_spillback():
    sc = IntersectionScenario(intersection_id="X", name="X")
    sc.movements["NBL"] = new_movement("NBL", storage_ft=150, queue95_ft=285)
    sc.movements["SBL"] = new_movement("SBL", storage_ft=350, queue95_ft=120)
    findings = rule_queue_spillback(sc, AuditConfig())
    ids = {(f.movement, f.severity) for f in findings}
    assert ("NBL", "CRITICAL") in ids
    assert all(f.movement != "SBL" for f in findings)
    assert findings[0].rule_id == "HCM7-Q01"


# --- rule 2: MUTCD pedestrian clearance (MUTCD-P01) --------------------------

def test_rule_ped_clearance_flags_short_fdw():
    sc = IntersectionScenario(intersection_id="X", name="X",
                              crosswalk_ft=64, ped_clearance_s=11)
    findings = rule_ped_clearance(sc, AuditConfig())
    assert len(findings) == 1
    assert findings[0].rule_id == "MUTCD-P01"
    assert "18.3" in findings[0].expected


def test_rule_ped_clearance_passes_adequate():
    sc = IntersectionScenario(intersection_id="X", name="X",
                              crosswalk_ft=48, ped_clearance_s=15)
    assert rule_ped_clearance(sc, AuditConfig()) == []


# --- rule 3: saturation flow (HCM7-S01) --------------------------------------

def test_rule_sat_flow_out_of_range():
    sc = IntersectionScenario(intersection_id="X", name="X")
    sc.movements["EBT"] = new_movement("EBT", sat_flow_vphgpl=1300)
    sc.movements["WBT"] = new_movement("WBT", sat_flow_vphgpl=2200)
    sc.movements["NBT"] = new_movement("NBT", sat_flow_vphgpl=1863)
    findings = rule_sat_flow(sc, AuditConfig())
    assert {f.movement for f in findings} == {"EBT", "WBT"}
    assert all(f.rule_id == "HCM7-S01" for f in findings)


# --- rule 4: PHF / %HV consistency (HCM7-V01) --------------------------------

def test_rule_phf_hv_consistency_detects_jump():
    base = IntersectionScenario(intersection_id="X", name="X", scenario="Existing")
    base.movements["WBT"] = new_movement("WBT", phf=0.92, heavy_veh_pct=3)
    build = IntersectionScenario(intersection_id="X", name="X", scenario="Build")
    build.movements["WBT"] = new_movement("WBT", phf=0.92, heavy_veh_pct=9)
    group = {"Existing": base, "Build": build}
    findings = rule_phf_hv_consistency(group, AuditConfig())
    assert any(f.rule_id == "HCM7-V01" and "HV" in f.title for f in findings)


# --- rule 5: cycle / lost time (HCM7-T01) ------------------------------------

def test_rule_cycle_mismatch_in_corridor():
    a = IntersectionScenario(intersection_id="1", name="A", scenario="Existing",
                             corridor="C", cycle_length_s=90)
    b = IntersectionScenario(intersection_id="2", name="B", scenario="Existing",
                             corridor="C", cycle_length_s=120)
    findings = rule_cycle_lost_time({"C": [a, b]}, AuditConfig())
    assert any(f.rule_id == "HCM7-T01" for f in findings)


def test_rule_cycle_consistent_corridor_passes():
    a = IntersectionScenario(intersection_id="1", name="A", scenario="Existing",
                             corridor="C", cycle_length_s=90)
    b = IntersectionScenario(intersection_id="2", name="B", scenario="Existing",
                             corridor="C", cycle_length_s=90)
    findings = [f for f in rule_cycle_lost_time({"C": [a, b]}, AuditConfig())
                if f.severity == "WARNING"]
    assert findings == []


# --- rule 6: mitigation trigger (DOT-LOS01) ----------------------------------

def test_rule_mitigation_trigger():
    nb = IntersectionScenario(intersection_id="1", name="C", scenario="No-Build")
    nb.movements["SBL"] = new_movement("SBL", los="D", delay_s=52, vc_ratio=0.88)
    bd = IntersectionScenario(intersection_id="1", name="C", scenario="Build")
    bd.movements["SBL"] = new_movement("SBL", los="F", delay_s=92, vc_ratio=1.06)
    findings = rule_mitigation_trigger({"No-Build": nb, "Build": bd}, AuditConfig())
    assert len(findings) == 1
    assert findings[0].rule_id == "DOT-LOS01"
    assert findings[0].movement == "SBL"


# --- real-data behaviour -----------------------------------------------------

def test_real_existing_has_no_critical_findings(existing):
    """On the real NGSIM field data the auditor must raise zero CRITICAL flags
    (false-positive validation on a well-operating corridor)."""
    rep = audit(existing)
    assert rep.counts["CRITICAL"] == 0
    assert 0 <= rep.compliance_score() <= 100


def test_demo_surfaces_four_injected_defects(demo):
    rep = audit(demo)
    rule_ids = {f.rule_id for f in rep.findings}
    assert {"HCM7-Q01", "MUTCD-P01", "DOT-LOS01", "HCM7-V01"} <= rule_ids
    assert any(f.rule_id == "HCM7-Q01" and f.movement == "NBL"
               and f.intersection_id == "1" for f in rep.findings)
    assert any(f.rule_id == "DOT-LOS01" and f.movement == "SBL"
               and f.intersection_id == "1" for f in rep.findings)


def test_audit_identical_across_formats(demo, demo_utdf):
    assert audit(demo).counts == audit(demo_utdf).counts


# --- xlsx formula integrity --------------------------------------------------

def test_excel_has_live_formulas(demo, tmp_path):
    from openpyxl import load_workbook
    rep = audit(demo)
    out = write_excel(demo, rep, tmp_path / "out.xlsx")
    wb = load_workbook(out)
    assert wb.sheetnames == ["Executive_Summary", "Movement_Comparison", "QA_QC_Audit_Log"]
    ws = wb["Movement_Comparison"]
    formulas = [c.value for row in ws.iter_rows() for c in row
                if isinstance(c.value, str) and c.value.startswith("=")]
    assert any("SPILLBACK" in f for f in formulas)
    assert any(f.startswith("=IF(OR(") for f in formulas)
    assert len(formulas) == 2 * len(build_comparison_table(demo))


def test_excel_audit_log_complete(demo, tmp_path):
    from openpyxl import load_workbook
    rep = audit(demo)
    out = write_excel(demo, rep, tmp_path / "out.xlsx")
    ws = load_workbook(out)["QA_QC_Audit_Log"]
    assert ws.max_row - 1 == len(rep.findings)


# --- real NGSIM loader (skipped when the gitignored download is absent) -------

def test_ngsim_loader_measures_real_operations():
    data = ROOT / "data" / "ngsim" / "peachtree.csv.gz"
    if not data.exists():
        pytest.skip("real NGSIM data not downloaded (scripts/download_data.py)")
    pytest.importorskip("pandas")
    from src.ngsim_loader import build_scenarios
    scen = build_scenarios(data)
    assert len(scen) == 5
    # every intersection has measured main-street through volume and a LOS
    for s in scen:
        assert s.movements, s.intersection_id
        assert any(m.volume_vph and m.volume_vph > 0 for m in s.movements.values())
    rep = audit(scen)
    assert rep.counts["CRITICAL"] == 0   # clean on real field data
