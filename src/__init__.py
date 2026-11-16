"""hcm7-auto-audit: zero-touch HCM 7th Edition QA/QC auditor and report generator."""
from .schema import (
    ControlType,
    IntersectionScenario,
    Methodology,
    Movement,
    MOVEMENTS,
    los_from_delay,
    new_movement,
)
from .parsers import (
    parse_file,
    parse_paths,
    parse_synchro_text,
    parse_utdf_csv,
    parse_hcs7_text,
    parse_sidra_csv,
)
from .auditor import AuditConfig, AuditReport, Finding, audit
from .exporters import write_excel, write_html, render_html, build_comparison_table
from .writers import to_synchro_text, to_utdf_csv

__all__ = [
    "ControlType", "IntersectionScenario", "Methodology", "Movement", "MOVEMENTS",
    "los_from_delay", "new_movement",
    "parse_file", "parse_paths", "parse_synchro_text", "parse_utdf_csv",
    "parse_hcs7_text", "parse_sidra_csv",
    "AuditConfig", "AuditReport", "Finding", "audit",
    "write_excel", "write_html", "render_html", "build_comparison_table",
    "to_synchro_text", "to_utdf_csv",
]

# Optional: real-data loader needs pandas/numpy.
try:
    from .ngsim_loader import build_scenarios as load_ngsim_scenarios  # noqa: F401
    __all__.append("load_ngsim_scenarios")
except Exception:  # pragma: no cover
    pass
