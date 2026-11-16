"""Unified data schema for HCM analysis outputs.

Every parser (Synchro, HCS7, SIDRA) normalizes into these structures so the audit
engine and exporters never have to know which software produced a scenario.

Uses pydantic when available; falls back to equivalent dataclasses so the package
imports even in a bare environment.
"""
from __future__ import annotations

from enum import Enum
from typing import Dict, List, Optional

try:  # pydantic is preferred (validation + json), but not required to import.
    from pydantic import BaseModel, Field

    _HAVE_PYDANTIC = True
except Exception:  # pragma: no cover - exercised only without pydantic installed
    _HAVE_PYDANTIC = False
    from dataclasses import dataclass, field


# --- Controlled vocabularies -------------------------------------------------

class ControlType(str, Enum):
    SIGNALIZED = "Signalized"
    TWSC = "TWSC"
    AWSC = "AWSC"
    ROUNDABOUT = "Roundabout"


class Methodology(str, Enum):
    HCM7 = "HCM7"
    HCM6 = "HCM6"
    SYNCHRO = "Synchro"


# Canonical 12-movement order (NEMA directional + turn).
MOVEMENTS: List[str] = [
    "NBL", "NBT", "NBR",
    "SBL", "SBT", "SBR",
    "EBL", "EBT", "EBR",
    "WBL", "WBT", "WBR",
]

# Level-of-service control-delay thresholds (sec/veh), signalized, HCM 7th Ed. Ex. 19-8.
LOS_SIGNALIZED = [
    (10.0, "A"), (20.0, "B"), (35.0, "C"),
    (55.0, "D"), (80.0, "E"),
]  # above 80 -> F
# Unsignalized (TWSC/AWSC) thresholds, HCM 7th Ed. Ex. 20-2 / 21-8.
LOS_UNSIGNALIZED = [
    (10.0, "A"), (15.0, "B"), (25.0, "C"),
    (35.0, "D"), (50.0, "E"),
]  # above 50 -> F

FAILING_LOS = {"E", "F"}
ACCEPTABLE_LOS = {"A", "B", "C", "D"}


def los_from_delay(delay: Optional[float], signalized: bool = True) -> Optional[str]:
    """Return the HCM LOS letter for a control delay (sec/veh)."""
    if delay is None:
        return None
    table = LOS_SIGNALIZED if signalized else LOS_UNSIGNALIZED
    for threshold, letter in table:
        if delay <= threshold:
            return letter
    return "F"


# --- Core records ------------------------------------------------------------

if _HAVE_PYDANTIC:

    class Movement(BaseModel):
        """One turning movement at one intersection in one scenario."""
        name: str                              # e.g. "NBL"
        lanes: float = 0.0                     # number of lanes serving the movement
        lane_config: str = ""                  # coded config, e.g. "L", "T", "TR"
        storage_ft: Optional[float] = None     # turn-bay storage length (ft)
        volume_vph: Optional[float] = None     # demand volume (veh/h)
        phf: Optional[float] = None            # peak hour factor
        heavy_veh_pct: Optional[float] = None  # % heavy vehicles
        sat_flow_vphgpl: Optional[float] = None  # adjusted saturation flow (veh/h/green/lane)
        vc_ratio: Optional[float] = None       # volume-to-capacity ratio
        delay_s: Optional[float] = None        # control delay (sec/veh)
        los: Optional[str] = None              # LOS letter A-F
        queue50_ft: Optional[float] = None     # 50th-percentile queue (ft)
        queue95_ft: Optional[float] = None     # 95th-percentile queue (ft)
        split_s: Optional[float] = None        # phase split time (s)

    class IntersectionScenario(BaseModel):
        intersection_id: str
        name: str
        control_type: ControlType = ControlType.SIGNALIZED
        methodology: Methodology = Methodology.HCM7
        scenario: str = "Existing"             # Existing / No-Build / Build / Design Year
        cycle_length_s: Optional[float] = None
        corridor: Optional[str] = None
        overall_delay_s: Optional[float] = None
        overall_los: Optional[str] = None
        yellow_s: Optional[float] = None
        all_red_s: Optional[float] = None
        crosswalk_ft: Optional[float] = None   # crosswalk length for ped clearance
        ped_clearance_s: Optional[float] = None  # coded FDW interval (s)
        source_software: str = ""
        movements: Dict[str, Movement] = Field(default_factory=dict)

        def movement(self, name: str) -> Optional[Movement]:
            return self.movements.get(name)

else:  # pragma: no cover - dataclass fallback path

    @dataclass
    class Movement:
        name: str
        lanes: float = 0.0
        lane_config: str = ""
        storage_ft: Optional[float] = None
        volume_vph: Optional[float] = None
        phf: Optional[float] = None
        heavy_veh_pct: Optional[float] = None
        sat_flow_vphgpl: Optional[float] = None
        vc_ratio: Optional[float] = None
        delay_s: Optional[float] = None
        los: Optional[str] = None
        queue50_ft: Optional[float] = None
        queue95_ft: Optional[float] = None
        split_s: Optional[float] = None

    @dataclass
    class IntersectionScenario:
        intersection_id: str
        name: str
        control_type: ControlType = ControlType.SIGNALIZED
        methodology: Methodology = Methodology.HCM7
        scenario: str = "Existing"
        cycle_length_s: Optional[float] = None
        corridor: Optional[str] = None
        overall_delay_s: Optional[float] = None
        overall_los: Optional[str] = None
        yellow_s: Optional[float] = None
        all_red_s: Optional[float] = None
        crosswalk_ft: Optional[float] = None
        ped_clearance_s: Optional[float] = None
        source_software: str = ""
        movements: Dict[str, "Movement"] = field(default_factory=dict)

        def movement(self, name: str) -> Optional[Movement]:
            return self.movements.get(name)


def new_movement(name: str, **kw) -> Movement:
    """Construct a Movement regardless of the pydantic/dataclass backend."""
    return Movement(name=name, **kw)
