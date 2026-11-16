"""Build the published sample_data from the real NGSIM Peachtree field data.

Produces two datasets, both reproducible from the downloaded real trajectories:

  Peachtree_Existing.{txt,utdf.csv}
      The real, field-measured existing condition (volumes, %HV, control delay, LOS,
      95th-pct queue, saturation flow all measured from NGSIM). Design inputs not
      present in trajectory data -- turn-bay storage, PHF, cycle/clearance, crosswalk
      geometry -- are coded with typical, adequate values and labeled as coded.

  Peachtree_MultiScenario.txt  (+ per-scenario UTDF)
      The real Existing condition plus two horizon-year PROJECTIONS (No-Build, Build)
      built with a documented growth factor, into which four realistic, labeled
      modeling defects are injected so the auditor exercises all six rules:
        1. HCM7-Q01  Int 1 NBL turn bay coded 120 ft < measured/ projected 95th queue.
        2. MUTCD-P01 Int 3 FDW 11 s coded for a 64 ft crosswalk (needs 18.3 s).
        3. DOT-LOS01 Int 1 SBL projected LOS D (No-Build) -> F (Build).
        4. HCM7-V01  Int 2 NBT %HV copy-paste jump to 9% in Build.

Run:  python scripts/build_sample.py --data data/ngsim/peachtree.csv.gz
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ngsim_loader import build_scenarios
from src.schema import IntersectionScenario, los_from_delay, new_movement
from src.writers import to_synchro_text, to_utdf_csv

OUT = ROOT / "sample_data"

HEADER_EXISTING = """\
# Peachtree St Corridor (Atlanta) -- EXISTING condition.
# Volumes, % heavy vehicles, control delay, LOS, 95th-percentile queue and saturation
# flow are MEASURED from the public NGSIM trajectory data (USDOT ITS DataHub 8ect-6jqj,
# location = peachtree) by src/ngsim_loader.py. Turn-bay storage, PHF, cycle/clearance
# and crosswalk geometry are not in the trajectory data and are coded with typical
# values (labeled in docs/DATA.md).
"""

HEADER_DEMO = """\
# Peachtree St Corridor (Atlanta) -- MULTI-SCENARIO QA/QC demonstration.
# EXISTING is the real NGSIM field measurement. No-Build and Build are horizon-year
# PROJECTIONS (documented growth) with four labeled modeling defects injected to
# exercise the auditor (see scripts/build_sample.py docstring / docs/DATA.md).
"""

# Coded design inputs (not measured by NGSIM).
CYCLE = 90.0
YELLOW = 3.5
ALL_RED = 1.5
PHF = 0.92
TURN_STORAGE = 250.0     # typical, adequate turn-bay storage
CROSSWALK = 60.0
FDW = 18.0


def _lane_cfg(mv: str) -> str:
    return {"T": "TT", "L": "L", "R": "R"}[mv[-1]]


def _lanes(mv: str) -> float:
    return 2.0 if mv.endswith("T") else 1.0


def code_design_inputs(sc: IntersectionScenario) -> None:
    """Add coded (non-measured) design inputs to a field-measured scenario."""
    sc.cycle_length_s = CYCLE
    sc.yellow_s = YELLOW
    sc.all_red_s = ALL_RED
    sc.crosswalk_ft = CROSSWALK
    sc.ped_clearance_s = FDW
    for name, m in sc.movements.items():
        m.lane_config = _lane_cfg(name)
        m.lanes = _lanes(name)
        m.phf = PHF
        if name.endswith("L") or name.endswith("R"):
            m.storage_ft = TURN_STORAGE


def clone(sc: IntersectionScenario, scenario: str,
          vfac: float, dfac: float, qfac: float) -> IntersectionScenario:
    new = IntersectionScenario(
        intersection_id=sc.intersection_id, name=sc.name,
        control_type=sc.control_type, methodology=sc.methodology,
        scenario=scenario, cycle_length_s=sc.cycle_length_s,
        corridor=sc.corridor, yellow_s=sc.yellow_s, all_red_s=sc.all_red_s,
        crosswalk_ft=sc.crosswalk_ft, ped_clearance_s=sc.ped_clearance_s,
        source_software=sc.source_software + " + projection", movements={},
    )
    for name, m in sc.movements.items():
        delay = round(m.delay_s * dfac, 1) if m.delay_s is not None else None
        new.movements[name] = new_movement(
            name, lane_config=m.lane_config, lanes=m.lanes, storage_ft=m.storage_ft,
            volume_vph=round(m.volume_vph * vfac, 1) if m.volume_vph is not None else None,
            phf=m.phf, heavy_veh_pct=m.heavy_veh_pct, sat_flow_vphgpl=m.sat_flow_vphgpl,
            delay_s=delay, los=los_from_delay(delay) if delay is not None else None,
            queue95_ft=round(m.queue95_ft * qfac, 1) if m.queue95_ft is not None else None,
            queue50_ft=round(m.queue95_ft * qfac * 0.6, 1) if m.queue95_ft is not None else None,
        )
    _recompute_overall(new)
    return new


def _recompute_overall(sc: IntersectionScenario) -> None:
    num = sum((m.volume_vph or 0) * m.delay_s for m in sc.movements.values()
              if m.delay_s is not None)
    den = sum((m.volume_vph or 0) for m in sc.movements.values() if m.delay_s is not None)
    if den > 0:
        sc.overall_delay_s = round(num / den, 1)
        sc.overall_los = los_from_delay(sc.overall_delay_s)


def inject_defects(existing, nobuild, build) -> None:
    """Inject the four labeled modeling defects into the projection set."""
    def get(scs, iid, mv):
        for s in scs:
            if s.intersection_id == iid:
                return s.movements.get(mv)
        return None

    # 1. Undersized Int-1 NBL turn bay (storage < queue) across all scenarios.
    for scs in (existing, nobuild, build):
        m = get(scs, "1", "NBL")
        if m:
            m.storage_ft = 120.0

    # 2. Short pedestrian clearance at Int 3 (64 ft crosswalk, 11 s FDW).
    for scs in (existing, nobuild, build):
        for s in scs:
            if s.intersection_id == "3":
                s.crosswalk_ft = 64.0
                s.ped_clearance_s = 11.0

    # 3. Int-1 SBL mitigation trigger: No-Build LOS D -> Build LOS F.
    nb = get(nobuild, "1", "SBL")
    bd = get(build, "1", "SBL")
    if nb:
        nb.delay_s = 52.0
        nb.los = los_from_delay(52.0)
    if bd:
        bd.delay_s = 92.0
        bd.los = los_from_delay(92.0)
        bd.vc_ratio = 1.06

    # 4. Int-2 NBT %HV copy-paste jump in Build.
    bt = get(build, "2", "NBT")
    if bt:
        bt.heavy_veh_pct = 9.0

    for scs in (nobuild, build):
        for s in scs:
            _recompute_overall(s)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", default="data/ngsim/peachtree.csv.gz",
                    help="downloaded NGSIM Peachtree CSV")
    ap.add_argument("--site", default="peachtree")
    args = ap.parse_args()

    real = build_scenarios(args.data, site=args.site, scenario_name="Existing")
    for sc in real:
        code_design_inputs(sc)

    OUT.mkdir(parents=True, exist_ok=True)
    # --- real existing dataset ---
    to_synchro_text(real, OUT / "Peachtree_Existing.txt", header=HEADER_EXISTING)
    to_utdf_csv(real, OUT / "Peachtree_Existing.utdf.csv")

    # --- multi-scenario demo (real existing + projections + injected defects) ---
    import copy
    existing = copy.deepcopy(real)
    nobuild = [clone(sc, "No-Build", 1.08, 1.10, 1.10) for sc in real]
    build = [clone(sc, "Build", 1.16, 1.22, 1.18) for sc in real]
    inject_defects(existing, nobuild, build)

    demo = existing + nobuild + build
    to_synchro_text(demo, OUT / "Peachtree_MultiScenario.txt", header=HEADER_DEMO)
    for scen_name, scs in (("Existing", existing), ("No-Build", nobuild), ("Build", build)):
        safe = scen_name.replace("-", "").replace(" ", "")
        to_utdf_csv(scs, OUT / f"Peachtree_MultiScenario_{safe}.utdf.csv")

    (OUT / "README.md").write_text(
        "# Peachtree St Corridor sample data\n\n"
        "Built from **real** NGSIM Peachtree (Atlanta) field trajectories "
        "(`scripts/download_data.py` + `scripts/build_sample.py`).\n\n"
        "- `Peachtree_Existing.*` -- real field-measured existing condition.\n"
        "- `Peachtree_MultiScenario.*` -- real existing + horizon-year projections with "
        "four labeled modeling defects injected for QA/QC testing.\n\n"
        "See `docs/DATA.md` for provenance and the measured-vs-coded field breakdown.\n",
        encoding="utf-8")

    print("wrote sample_data:")
    for p in sorted(OUT.iterdir()):
        print("  ", p.name, p.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
