"""HCM 7th Edition / DOT QA-QC rule engine.

Runs a set of deterministic engineering checks over parsed scenarios and returns
structured :class:`Finding` records an engineer can act on. Each rule cites the
governing manual, the movement affected, the actual-vs-expected values, and a
concrete fix. Thresholds are conservative and sourced from HCM 7th Edition and
the MUTCD; override via :class:`AuditConfig` where an agency differs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .schema import ControlType, FAILING_LOS, IntersectionScenario, Movement

Severity = str  # "CRITICAL" | "WARNING" | "INFO"
SEVERITY_ORDER = {"CRITICAL": 0, "WARNING": 1, "INFO": 2}


@dataclass
class Finding:
    rule_id: str
    severity: Severity
    title: str
    intersection_id: str
    intersection_name: str
    scenario: str
    movement: Optional[str]
    actual: str
    expected: str
    message: str
    fix: str
    citation: str

    def as_dict(self) -> Dict[str, str]:
        return {
            "rule_id": self.rule_id,
            "severity": self.severity,
            "title": self.title,
            "intersection_id": self.intersection_id,
            "intersection_name": self.intersection_name,
            "scenario": self.scenario,
            "movement": self.movement or "",
            "actual": self.actual,
            "expected": self.expected,
            "message": self.message,
            "fix": self.fix,
            "citation": self.citation,
        }


@dataclass
class AuditConfig:
    walk_speed_fps: float = 3.5           # MUTCD 4E.06 pedestrian walking speed
    sat_flow_min: float = 1450.0          # realistic HCM7 adjusted sat-flow floor
    sat_flow_max: float = 2050.0          # ceiling without heavy-grade/parking just.
    phf_jump: float = 0.05                # PHF delta between scenarios that is suspect
    hv_jump: float = 3.0                  # % HV delta between scenarios that is suspect
    vc_fail: float = 0.95                 # v/c at/above which a movement is "failing"
    corridor_cycle_tol: float = 0.0       # allowed cycle mismatch within a coord. group
    queue_block_fraction: float = 0.90    # queue >= this * storage warns of near-spillback


# --- helpers -----------------------------------------------------------------

def _by_key(scenarios: List[IntersectionScenario]):
    """Group scenarios by intersection id and index by scenario name."""
    groups: Dict[str, Dict[str, IntersectionScenario]] = {}
    for sc in scenarios:
        groups.setdefault(sc.intersection_id, {})[sc.scenario] = sc
    return groups


def _f(x: Optional[float], fmt: str = "{:.0f}") -> str:
    return fmt.format(x) if x is not None else "n/a"


# --- Rule 1: queue storage spillback (HCM7-Q01) ------------------------------

def rule_queue_spillback(sc: IntersectionScenario, cfg: AuditConfig) -> List[Finding]:
    out = []
    for mv, m in sc.movements.items():
        if not mv.endswith("L") and not mv.endswith("R"):
            continue  # turn-bay rule applies to exclusive turn movements
        if m.storage_ft is None or m.queue95_ft is None or m.storage_ft <= 0:
            continue
        if m.queue95_ft > m.storage_ft:
            out.append(Finding(
                rule_id="HCM7-Q01", severity="CRITICAL",
                title="Queue storage spillback",
                intersection_id=sc.intersection_id, intersection_name=sc.name,
                scenario=sc.scenario, movement=mv,
                actual=f"95th queue {_f(m.queue95_ft)} ft",
                expected=f"<= storage {_f(m.storage_ft)} ft",
                message=(f"{mv} 95th-percentile queue ({_f(m.queue95_ft)} ft) exceeds the "
                         f"coded turn-bay storage ({_f(m.storage_ft)} ft), so queued "
                         f"vehicles spill into the adjacent through lane."),
                fix=("Lengthen the turn bay, add a turn lane, or revise the signal split "
                     "to clear the movement; if the geometry is fixed, document the "
                     "spillback and its through-lane blockage in the report."),
                citation="HCM 7th Ed. Ch. 19 (queue vs. available storage)",
            ))
        elif m.queue95_ft >= cfg.queue_block_fraction * m.storage_ft:
            out.append(Finding(
                rule_id="HCM7-Q01", severity="WARNING",
                title="Queue near storage limit",
                intersection_id=sc.intersection_id, intersection_name=sc.name,
                scenario=sc.scenario, movement=mv,
                actual=f"95th queue {_f(m.queue95_ft)} ft",
                expected=f"<= {cfg.queue_block_fraction:.0%} of storage {_f(m.storage_ft)} ft",
                message=(f"{mv} 95th-percentile queue reaches "
                         f"{m.queue95_ft / m.storage_ft:.0%} of available storage; "
                         f"minor demand growth will cause spillback."),
                fix="Confirm storage length and monitor; consider added storage in design year.",
                citation="HCM 7th Ed. Ch. 19",
            ))
    return out


# --- Rule 2: MUTCD pedestrian clearance (MUTCD-P01) --------------------------

def rule_ped_clearance(sc: IntersectionScenario, cfg: AuditConfig) -> List[Finding]:
    if sc.crosswalk_ft is None or sc.ped_clearance_s is None:
        return []
    required = sc.crosswalk_ft / cfg.walk_speed_fps
    if sc.ped_clearance_s + 1e-6 < required:
        return [Finding(
            rule_id="MUTCD-P01", severity="CRITICAL",
            title="Pedestrian clearance (FDW) too short",
            intersection_id=sc.intersection_id, intersection_name=sc.name,
            scenario=sc.scenario, movement=None,
            actual=f"FDW {sc.ped_clearance_s:.1f} s",
            expected=f">= {required:.1f} s ({_f(sc.crosswalk_ft)} ft / {cfg.walk_speed_fps} ft/s)",
            message=(f"Coded pedestrian clearance (flashing don't walk) of "
                     f"{sc.ped_clearance_s:.1f} s is below the {required:.1f} s needed to "
                     f"cross {_f(sc.crosswalk_ft)} ft at {cfg.walk_speed_fps} ft/s."),
            fix=(f"Increase the FDW interval to at least {required:.1f} s (round up), which "
                 f"may lengthen the cycle; verify against the coded crosswalk length."),
            citation="MUTCD Sec. 4E.06 (pedestrian clearance time)",
        )]
    return []


# --- Rule 3: saturation flow / lane utilization (HCM7-S01) -------------------

def rule_sat_flow(sc: IntersectionScenario, cfg: AuditConfig) -> List[Finding]:
    out = []
    for mv, m in sc.movements.items():
        s = m.sat_flow_vphgpl
        if s is None or s <= 0:
            continue
        if s < cfg.sat_flow_min or s > cfg.sat_flow_max:
            out.append(Finding(
                rule_id="HCM7-S01", severity="WARNING",
                title="Saturation flow out of range",
                intersection_id=sc.intersection_id, intersection_name=sc.name,
                scenario=sc.scenario, movement=mv,
                actual=f"{_f(s)} vphgpl",
                expected=f"{_f(cfg.sat_flow_min)}-{_f(cfg.sat_flow_max)} vphgpl",
                message=(f"{mv} adjusted saturation flow ({_f(s)} vphgpl) is outside the "
                         f"realistic HCM7 urban/suburban range; this usually signals a "
                         f"mis-coded adjustment factor or base rate."),
                fix=("Re-check lane width, heavy-vehicle, grade, parking, and lane-utilization "
                     "factors; justify any value outside the range with field data."),
                citation="HCM 7th Ed. Ch. 19 (adjusted saturation flow rate)",
            ))
    return out


# --- Rule 4: PHF / %HV consistency across scenarios (HCM7-V01) ---------------

def rule_phf_hv_consistency(group: Dict[str, IntersectionScenario],
                            cfg: AuditConfig) -> List[Finding]:
    out: List[Finding] = []
    scenarios = list(group.values())
    if len(scenarios) < 2:
        return out
    ref = group.get("Existing") or group.get("Existing_2026") or scenarios[0]
    for name, sc in group.items():
        if sc is ref:
            continue
        for mv, m in sc.movements.items():
            rm = ref.movements.get(mv)
            if rm is None:
                continue
            if m.phf is not None and rm.phf is not None and abs(m.phf - rm.phf) > cfg.phf_jump:
                out.append(Finding(
                    rule_id="HCM7-V01", severity="WARNING",
                    title="PHF inconsistent across scenarios",
                    intersection_id=sc.intersection_id, intersection_name=sc.name,
                    scenario=sc.scenario, movement=mv,
                    actual=f"PHF {m.phf:.2f} ({sc.scenario})",
                    expected=f"~{rm.phf:.2f} (matching {ref.scenario})",
                    message=(f"{mv} PHF changes from {rm.phf:.2f} in {ref.scenario} to "
                             f"{m.phf:.2f} in {sc.scenario}; demand characteristics rarely "
                             f"shift this much and this often marks a copy-paste coding error."),
                    fix="Reconcile the PHF with the source counts; apply one consistent PHF unless a documented reason exists.",
                    citation="HCM 7th Ed. Ch. 19 (peak hour factor)",
                ))
            if (m.heavy_veh_pct is not None and rm.heavy_veh_pct is not None
                    and abs(m.heavy_veh_pct - rm.heavy_veh_pct) > cfg.hv_jump):
                out.append(Finding(
                    rule_id="HCM7-V01", severity="WARNING",
                    title="%HV inconsistent across scenarios",
                    intersection_id=sc.intersection_id, intersection_name=sc.name,
                    scenario=sc.scenario, movement=mv,
                    actual=f"%HV {m.heavy_veh_pct:.0f} ({sc.scenario})",
                    expected=f"~{rm.heavy_veh_pct:.0f} (matching {ref.scenario})",
                    message=(f"{mv} heavy-vehicle percentage jumps from {rm.heavy_veh_pct:.0f}% "
                             f"in {ref.scenario} to {m.heavy_veh_pct:.0f}% in {sc.scenario} "
                             f"without a stated reason."),
                    fix="Verify truck percentages against counts; keep %HV consistent unless a development or truck route changes it.",
                    citation="HCM 7th Ed. Ch. 19 (heavy-vehicle adjustment)",
                ))
    return out


# --- Rule 5: cycle length / lost time sanity (HCM7-T01) ----------------------

def rule_cycle_lost_time(group_by_corridor: Dict[str, List[IntersectionScenario]],
                         cfg: AuditConfig) -> List[Finding]:
    out: List[Finding] = []
    for corridor, scs in group_by_corridor.items():
        # Only coordinated signalized intersections within the same scenario compare.
        by_scenario: Dict[str, List[IntersectionScenario]] = {}
        for sc in scs:
            by_scenario.setdefault(sc.scenario, []).append(sc)
        for scenario, members in by_scenario.items():
            cycles = [(sc, sc.cycle_length_s) for sc in members
                      if sc.cycle_length_s and sc.control_type == ControlType.SIGNALIZED]
            cycles = [(sc, c) for sc, c in cycles if c]
            if len(cycles) >= 2:
                ref_cycle = max(c for _, c in cycles)
                for sc, c in cycles:
                    if abs(c - ref_cycle) > cfg.corridor_cycle_tol:
                        out.append(Finding(
                            rule_id="HCM7-T01", severity="WARNING",
                            title="Cycle length mismatch in coordinated corridor",
                            intersection_id=sc.intersection_id, intersection_name=sc.name,
                            scenario=sc.scenario, movement=None,
                            actual=f"cycle {_f(c)} s",
                            expected=f"{_f(ref_cycle)} s (corridor background cycle)",
                            message=(f"Within coordinated corridor '{corridor}' ({scenario}), "
                                     f"{sc.name} runs a {_f(c)} s cycle while the group background "
                                     f"cycle is {_f(ref_cycle)} s; coordination requires a common "
                                     f"(or half) background cycle."),
                            fix="Set a common background cycle (or an exact half-cycle) across the coordinated group.",
                            citation="HCM 7th Ed. Ch. 19 / signal-coordination practice",
                        ))
    # Lost-time vs yellow+all-red sanity, per intersection.
    for scs in group_by_corridor.values():
        for sc in scs:
            if sc.yellow_s is None or sc.all_red_s is None:
                continue
            clearance = sc.yellow_s + sc.all_red_s
            # A rough per-phase lost time should not be below the clearance interval.
            if clearance <= 0:
                out.append(Finding(
                    rule_id="HCM7-T01", severity="INFO",
                    title="Clearance interval not coded",
                    intersection_id=sc.intersection_id, intersection_name=sc.name,
                    scenario=sc.scenario, movement=None,
                    actual="yellow+all-red = 0 s",
                    expected="> 0 s",
                    message="Yellow plus all-red clearance is zero; lost-time calculations will be wrong.",
                    fix="Code the yellow and all-red clearance intervals for each phase.",
                    citation="HCM 7th Ed. Ch. 19 (lost time)",
                ))
    return out


# --- Rule 6: mitigation trigger (DOT-LOS01) ----------------------------------

def rule_mitigation_trigger(group: Dict[str, IntersectionScenario],
                            cfg: AuditConfig) -> List[Finding]:
    out: List[Finding] = []
    nobuild = _find_scenario(group, ("No-Build", "NoBuild", "No Build", "NoBuild_2030"))
    build = _find_scenario(group, ("Build", "Build_2030", "Design Year", "DesignYear"))
    if nobuild is None or build is None:
        return out
    for mv, bm in build.movements.items():
        nm = nobuild.movements.get(mv)
        if nm is None:
            continue
        degraded_los = (nm.los in ("A", "B", "C", "D") and bm.los in FAILING_LOS)
        degraded_vc = (bm.vc_ratio is not None and bm.vc_ratio > cfg.vc_fail
                       and (nm.vc_ratio is None or nm.vc_ratio <= cfg.vc_fail))
        if degraded_los or degraded_vc:
            reason = []
            if degraded_los:
                reason.append(f"LOS {nm.los}->{bm.los}")
            if degraded_vc:
                reason.append(f"v/c {_f(nm.vc_ratio, '{:.2f}')}->{_f(bm.vc_ratio, '{:.2f}')}")
            out.append(Finding(
                rule_id="DOT-LOS01", severity="CRITICAL",
                title="Mitigation trigger (Build degrades to failing)",
                intersection_id=build.intersection_id, intersection_name=build.name,
                scenario=build.scenario, movement=mv,
                actual="; ".join(reason),
                expected="LOS A-D and v/c <= 0.95 in Build",
                message=(f"{mv} degrades from acceptable operation in {nobuild.scenario} to "
                         f"failing conditions in {build.scenario} ({'; '.join(reason)}), which "
                         f"triggers a DOT mitigation requirement."),
                fix=("Identify and evaluate mitigation (added capacity, signal retiming, "
                     "access management) for this movement and document it in the study."),
                citation="DOT traffic-impact mitigation policy / HCM 7th Ed. LOS thresholds",
            ))
    return out


def _find_scenario(group: Dict[str, IntersectionScenario], names):
    for n in names:
        if n in group:
            return group[n]
    # Fuzzy: contains.
    for key, sc in group.items():
        for n in names:
            if n.lower().replace("-", "").replace("_", "") in key.lower().replace("-", "").replace("_", ""):
                return sc
    return None


# --- Orchestration -----------------------------------------------------------

@dataclass
class AuditReport:
    findings: List[Finding] = field(default_factory=list)

    @property
    def counts(self) -> Dict[str, int]:
        c = {"CRITICAL": 0, "WARNING": 0, "INFO": 0}
        for f in self.findings:
            c[f.severity] = c.get(f.severity, 0) + 1
        return c

    def compliance_score(self) -> int:
        """0-100 score: criticals cost most, warnings less, info least."""
        c = self.counts
        penalty = c["CRITICAL"] * 20 + c["WARNING"] * 7 + c["INFO"] * 2
        return max(0, 100 - penalty)

    def sorted(self) -> List[Finding]:
        return sorted(self.findings, key=lambda f: (SEVERITY_ORDER.get(f.severity, 9),
                                                    f.rule_id, f.intersection_id, f.scenario))

    def for_severity(self, severity: str) -> List[Finding]:
        return [f for f in self.sorted() if f.severity == severity]


def audit(scenarios: List[IntersectionScenario],
          cfg: Optional[AuditConfig] = None) -> AuditReport:
    """Run all six rules over a set of scenarios and return the report."""
    cfg = cfg or AuditConfig()
    findings: List[Finding] = []

    # Per-scenario rules.
    for sc in scenarios:
        findings += rule_queue_spillback(sc, cfg)
        findings += rule_ped_clearance(sc, cfg)
        findings += rule_sat_flow(sc, cfg)

    # Cross-scenario rules (grouped by intersection).
    groups = _by_key(scenarios)
    for group in groups.values():
        findings += rule_phf_hv_consistency(group, cfg)
        findings += rule_mitigation_trigger(group, cfg)

    # Corridor-level timing rule.
    by_corridor: Dict[str, List[IntersectionScenario]] = {}
    for sc in scenarios:
        by_corridor.setdefault(sc.corridor or "(none)", []).append(sc)
    findings += rule_cycle_lost_time(by_corridor, cfg)

    return AuditReport(findings=findings)
