"""Fault-tolerant parsers for Synchro, HCS7, and SIDRA capacity-analysis exports.

Each parser normalizes into the unified :class:`IntersectionScenario` schema so
downstream code is format-agnostic. Parsers are deterministic and defensive:
missing fields become ``None`` rather than raising, and malformed numbers are
skipped, because real agency exports are messy.
"""
from __future__ import annotations

import csv
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional

from .schema import (
    ControlType,
    IntersectionScenario,
    MOVEMENTS,
    Methodology,
    los_from_delay,
    new_movement,
)

# Labels in a Synchro/HCM text report mapped to Movement attributes + a caster.
_FLOAT = float
_SYNCHRO_ROWS = {
    "lane configurations": ("lane_config", str),
    "storage length": ("storage_ft", _FLOAT),
    "volume": ("volume_vph", _FLOAT),
    "peak hour factor": ("phf", _FLOAT),
    "heavy vehicles": ("heavy_veh_pct", _FLOAT),
    "sat flow": ("sat_flow_vphgpl", _FLOAT),
    "v/c ratio": ("vc_ratio", _FLOAT),
    "control delay": ("delay_s", _FLOAT),
    "los": ("los", str),
    "queue 50th": ("queue50_ft", _FLOAT),
    "queue 95th": ("queue95_ft", _FLOAT),
    "phase split": ("split_s", _FLOAT),
    "lanes": ("lanes", _FLOAT),
}


def _num(token: str) -> Optional[float]:
    """Parse a number, tolerating units/commas; return None if not numeric."""
    if token is None:
        return None
    t = str(token).strip().replace(",", "")
    if t in ("", "-", "--", "NA", "N/A", "nan"):
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", t)
    return float(m.group()) if m else None


def _split_cols(line: str) -> List[str]:
    """Split a data row into tokens on runs of whitespace."""
    return line.strip().split()


# --- Synchro / generic HCM text report --------------------------------------

def parse_synchro_text(path: str | Path) -> List[IntersectionScenario]:
    """Parse one or more HCM 7th-Edition-style intersection report blocks."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    blocks = re.split(r"(?=HCM\s+\d(?:th|st|nd|rd)\s+Edition)", text, flags=re.I)
    out: List[IntersectionScenario] = []
    for block in blocks:
        if "Movement" not in block:
            continue
        sc = _parse_synchro_block(block)
        if sc is not None:
            out.append(sc)
    return out


def _parse_synchro_block(block: str) -> Optional[IntersectionScenario]:
    lines = block.splitlines()

    def find(pattern: str) -> Optional[str]:
        for ln in lines:
            m = re.search(pattern, ln, flags=re.I)
            if m:
                return m.group(1).strip()
        return None

    # Header: "1: Main St & 1st Ave   Scenario: Existing_2026"
    title = None
    inter_id = None
    scenario = find(r"Scenario:\s*([^\n]+?)\s*$")
    for ln in lines:
        m = re.match(r"\s*(\d+):\s*(.+?)(?:\s{2,}Scenario:.*)?$", ln)
        if m:
            inter_id = m.group(1)
            title = m.group(2).strip()
            break

    control = find(r"Control Type:\s*([A-Za-z]+)")
    method = find(r"Methodology:\s*([A-Za-z0-9]+)")
    cycle = _num(find(r"Cycle Length[^:]*:\s*([0-9.]+)"))
    corridor = find(r"Corridor:\s*([^\n]+?)\s*$")

    # Movement column header.
    header_idx = None
    cols: List[str] = []
    for i, ln in enumerate(lines):
        if re.match(r"\s*Movement\b", ln, flags=re.I):
            cols = [c.upper() for c in _split_cols(ln)[1:]]
            header_idx = i
            break
    if header_idx is None or not cols:
        return None

    scenario = scenario or "Existing"
    control_type = _coerce_control(control)
    sc = IntersectionScenario(
        intersection_id=inter_id or (title or "?"),
        name=title or f"Intersection {inter_id}",
        control_type=control_type,
        methodology=_coerce_method(method),
        scenario=scenario,
        cycle_length_s=cycle,
        corridor=corridor,
        source_software="Synchro/HCM",
        movements={m: new_movement(m) for m in cols if m in MOVEMENTS},
    )

    # Data rows below the header, until the summary section.
    for ln in lines[header_idx + 1:]:
        low = ln.strip().lower()
        if low.startswith("intersection summary"):
            break
        label = _match_label(low)
        if label is None:
            continue
        attr, caster = _SYNCHRO_ROWS[label]
        # Row values start after the label text; align to the tail N tokens.
        toks = _split_cols(ln)
        values = toks[-len(cols):] if len(toks) >= len(cols) else []
        for mv, raw in zip(cols, values):
            mvt = sc.movements.get(mv)
            if mvt is None:
                continue
            if caster is str:
                val = raw.strip()
                if val and val not in ("-", "--"):
                    setattr(mvt, attr, val if attr != "los" else val.upper())
            else:
                val = _num(raw)
                if val is not None:
                    setattr(mvt, attr, val)

    # Fill LOS from delay where the report omitted it.
    signalized = sc.control_type == ControlType.SIGNALIZED
    for mvt in sc.movements.values():
        if mvt.los is None and mvt.delay_s is not None:
            mvt.los = los_from_delay(mvt.delay_s, signalized)

    # Intersection summary.
    sc.overall_delay_s = _num(find(r"Overall Delay[^:]*:\s*([0-9.]+)"))
    sc.overall_los = find(r"Overall LOS:\s*([A-F])")
    if sc.overall_los is None and sc.overall_delay_s is not None:
        sc.overall_los = los_from_delay(sc.overall_delay_s, signalized)
    sc.yellow_s = _num(find(r"Yellow[^:]*:\s*([0-9.]+)"))
    sc.all_red_s = _num(find(r"All-?Red[^:]*:\s*([0-9.]+)"))
    sc.crosswalk_ft = _num(find(r"Crosswalk Length[^:]*:\s*([0-9.]+)"))
    sc.ped_clearance_s = _num(find(r"Ped Clearance[^:]*:\s*([0-9.]+)"))
    return sc


def _match_label(low: str) -> Optional[str]:
    for key in _SYNCHRO_ROWS:
        if low.startswith(key):
            # Avoid "lanes" matching "lane configurations".
            if key == "lanes" and low.startswith("lane config"):
                continue
            return key
    return None


def _coerce_control(s: Optional[str]) -> ControlType:
    if not s:
        return ControlType.SIGNALIZED
    s = s.lower()
    if "round" in s:
        return ControlType.ROUNDABOUT
    if "awsc" in s or "all-way" in s or "all way" in s:
        return ControlType.AWSC
    if "twsc" in s or "two-way" in s or "stop" in s:
        return ControlType.TWSC
    return ControlType.SIGNALIZED


def _coerce_method(s: Optional[str]) -> Methodology:
    if not s:
        return Methodology.HCM7
    s = s.upper()
    if "6" in s:
        return Methodology.HCM6
    if "SYNCHRO" in s:
        return Methodology.SYNCHRO
    return Methodology.HCM7


# --- UTDF CSV ----------------------------------------------------------------

def parse_utdf_csv(path: str | Path) -> List[IntersectionScenario]:
    """Parse a Synchro UTDF CSV (sectioned by [Lanes], [Volume], [Timing]...).

    UTDF stores one record type per section; columns are movements, rows are
    record names (Volume, Lanes, Speed, ...). We transpose into per-intersection
    scenarios. The scenario name is taken from a ``[Scenario]`` hint row if
    present, else the file stem.
    """
    rows = list(csv.reader(Path(path).open(encoding="utf-8", errors="replace")))
    scenario_name = Path(path).stem
    corridor = None
    # Index sections.
    sections: Dict[str, List[List[str]]] = {}
    current = None
    for row in rows:
        if not row or all(c.strip() == "" for c in row):
            continue
        tag = row[0].strip()
        if tag.startswith("[") and tag.endswith("]"):
            current = tag.strip("[]").lower()
            sections[current] = []
            continue
        if current == "network":
            if tag.lower() == "scenario" and len(row) > 1:
                scenario_name = row[1].strip() or scenario_name
            if tag.lower() == "corridor" and len(row) > 1:
                corridor = row[1].strip() or None
            continue
        if current is not None:
            sections.setdefault(current, []).append(row)

    # Each movement-bearing section shares a column header: INTID + movement cols.
    inter_ids = _utdf_intersection_ids(sections)
    out: List[IntersectionScenario] = []
    for iid, meta in inter_ids.items():
        sc = IntersectionScenario(
            intersection_id=iid,
            name=meta.get("name", f"Intersection {iid}"),
            control_type=_coerce_control(meta.get("control")),
            methodology=Methodology.HCM7,
            scenario=scenario_name,
            corridor=corridor,
            source_software="Synchro UTDF",
            movements={},
        )
        for sec_name, rows_ in sections.items():
            _apply_utdf_section(sc, sec_name, rows_, iid)
        signalized = sc.control_type == ControlType.SIGNALIZED
        for mvt in sc.movements.values():
            if mvt.los is None and mvt.delay_s is not None:
                mvt.los = los_from_delay(mvt.delay_s, signalized)
        if sc.overall_los is None and sc.overall_delay_s is not None:
            sc.overall_los = los_from_delay(sc.overall_delay_s, signalized)
        out.append(sc)
    return out


# UTDF record-name -> Movement attribute.
_UTDF_FIELDS = {
    "lanes": ("lanes", _FLOAT),
    "volume": ("volume_vph", _FLOAT),
    "storage": ("storage_ft", _FLOAT),
    "phf": ("phf", _FLOAT),
    "peds": (None, None),
    "heavy": ("heavy_veh_pct", _FLOAT),
    "satflow": ("sat_flow_vphgpl", _FLOAT),
    "vc": ("vc_ratio", _FLOAT),
    "delay": ("delay_s", _FLOAT),
    "queue95": ("queue95_ft", _FLOAT),
    "queue50": ("queue50_ft", _FLOAT),
    "split": ("split_s", _FLOAT),
}


def _utdf_header(rows_: List[List[str]]) -> Optional[List[str]]:
    for row in rows_:
        if row and row[0].strip().upper() in ("RECORDNAME", "RECORD", "INTID"):
            return [c.strip().upper() for c in row]
    return None


def _utdf_intersection_ids(sections) -> Dict[str, Dict[str, str]]:
    ids: Dict[str, Dict[str, str]] = {}
    for sec_name, rows_ in sections.items():
        header = _utdf_header(rows_)
        if not header or "INTID" not in header:
            continue
        iid_col = header.index("INTID")
        name_col = header.index("NAME") if "NAME" in header else None
        ctrl_col = header.index("CONTROL") if "CONTROL" in header else None
        for row in rows_:
            if not row or row[0].strip().upper() in ("RECORDNAME", "RECORD", "INTID"):
                continue
            if len(row) <= iid_col:
                continue
            iid = row[iid_col].strip()
            if not iid or not re.match(r"^\w+$", iid):
                continue
            meta = ids.setdefault(iid, {})
            if name_col is not None and len(row) > name_col and row[name_col].strip():
                meta.setdefault("name", row[name_col].strip())
            if ctrl_col is not None and len(row) > ctrl_col and row[ctrl_col].strip():
                meta.setdefault("control", row[ctrl_col].strip())
    return ids


def _apply_utdf_section(sc: IntersectionScenario, sec_name, rows_, iid):
    header = _utdf_header(rows_)
    if not header or "INTID" not in header:
        return
    iid_col = header.index("INTID")
    rec_col = 0
    # Movement columns present in this section header.
    mv_cols = [(i, c) for i, c in enumerate(header) if c in MOVEMENTS]
    # Text columns that must never be read as a numeric value (names contain digits
    # like "2nd Ave"); the scalar value lives in VALUE or the first non-text column.
    text_cols = {header.index(c) for c in ("RECORDNAME", "RECORD", "NAME", "CONTROL")
                 if c in header}
    val_col = header.index("VALUE") if "VALUE" in header else None

    def scalar(row):
        if val_col is not None and len(row) > val_col:
            v = _num(row[val_col])
            if v is not None:
                return v
        for i in range(iid_col + 1, len(row)):
            if i in text_cols:
                continue
            v = _num(row[i])
            if v is not None:
                return v
        return None

    for row in rows_:
        if not row or row[0].strip().upper() in ("RECORDNAME", "RECORD", "INTID"):
            continue
        if len(row) <= iid_col or row[iid_col].strip() != iid:
            continue
        rec = row[rec_col].strip().lower().replace(" ", "")
        # Intersection-level records.
        if rec in ("cyclelength", "cycle"):
            v = scalar(row)
            if v is not None:
                sc.cycle_length_s = v
            continue
        if rec in ("overalldelay", "intdelay"):
            v = scalar(row)
            if v is not None:
                sc.overall_delay_s = v
            continue
        if rec in ("yellow",):
            sc.yellow_s = scalar(row)
            continue
        if rec in ("allred", "all-red"):
            sc.all_red_s = scalar(row)
            continue
        if rec in ("crosswalk", "crosswalkft"):
            sc.crosswalk_ft = scalar(row)
            continue
        if rec in ("pedclearance", "fdw"):
            sc.ped_clearance_s = scalar(row)
            continue
        field = _UTDF_FIELDS.get(rec)
        if not field or field[0] is None:
            continue
        attr, caster = field
        for i, mv in mv_cols:
            if i >= len(row):
                continue
            mvt = sc.movements.setdefault(mv, new_movement(mv))
            val = _num(row[i])
            if val is not None:
                setattr(mvt, attr, val)


def _first_num(cells: List[str]) -> Optional[float]:
    for c in cells:
        v = _num(c)
        if v is not None:
            return v
    return None


# --- HCS7 text / XML ---------------------------------------------------------

def parse_hcs7_text(path: str | Path) -> List[IntersectionScenario]:
    """Parse an HCS7 ``.txt`` summary or ``.xus`` XML export (single intersection)."""
    p = Path(path)
    if p.suffix.lower() == ".xus":
        return _parse_hcs7_xml(p)
    # The HCS7 .txt summary is close enough to the generic HCM report layout.
    return parse_synchro_text(p)


def _parse_hcs7_xml(path: Path) -> List[IntersectionScenario]:
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return []

    def g(tag, default=None):
        el = root.find(f".//{tag}")
        return el.text.strip() if el is not None and el.text else default

    sc = IntersectionScenario(
        intersection_id=g("IntersectionId", "HCS7"),
        name=g("IntersectionName", "HCS7 Intersection"),
        control_type=_coerce_control(g("ControlType")),
        methodology=Methodology.HCM7,
        scenario=g("Scenario", "Existing"),
        cycle_length_s=_num(g("CycleLength")),
        corridor=g("Corridor"),
        source_software="HCS7",
        movements={},
    )
    for mv_el in root.findall(".//Movement"):
        mv = (mv_el.get("name") or mv_el.findtext("Name") or "").upper()
        if mv not in MOVEMENTS:
            continue
        mvt = new_movement(mv)
        mvt.volume_vph = _num(mv_el.findtext("Volume"))
        mvt.phf = _num(mv_el.findtext("PHF"))
        mvt.heavy_veh_pct = _num(mv_el.findtext("HeavyVehicles"))
        mvt.sat_flow_vphgpl = _num(mv_el.findtext("SatFlow"))
        mvt.vc_ratio = _num(mv_el.findtext("VC"))
        mvt.delay_s = _num(mv_el.findtext("Delay"))
        mvt.storage_ft = _num(mv_el.findtext("Storage"))
        mvt.queue95_ft = _num(mv_el.findtext("Queue95"))
        mvt.queue50_ft = _num(mv_el.findtext("Queue50"))
        los = mv_el.findtext("LOS")
        mvt.los = los.strip().upper() if los else los_from_delay(mvt.delay_s)
        sc.movements[mv] = mvt
    sc.overall_delay_s = _num(g("OverallDelay"))
    sc.overall_los = g("OverallLOS") or los_from_delay(sc.overall_delay_s)
    sc.crosswalk_ft = _num(g("CrosswalkLength"))
    sc.ped_clearance_s = _num(g("PedClearance"))
    sc.yellow_s = _num(g("Yellow"))
    sc.all_red_s = _num(g("AllRed"))
    return [sc]


# --- SIDRA CSV ---------------------------------------------------------------

_SIDRA_MOVEMENT_MAP = {
    # SIDRA "approach + turn" phrasing -> NEMA code.
    ("north", "l"): "NBL", ("north", "t"): "NBT", ("north", "r"): "NBR",
    ("south", "l"): "SBL", ("south", "t"): "SBT", ("south", "r"): "SBR",
    ("east", "l"): "EBL", ("east", "t"): "EBT", ("east", "r"): "EBR",
    ("west", "l"): "WBL", ("west", "t"): "WBT", ("west", "r"): "WBR",
}


def parse_sidra_csv(path: str | Path) -> List[IntersectionScenario]:
    """Parse a SIDRA Intersection movement-summary CSV export."""
    reader = csv.DictReader(Path(path).open(encoding="utf-8", errors="replace"))
    fields = {(f or "").strip().lower(): f for f in (reader.fieldnames or [])}

    def col(*names):
        for n in names:
            if n in fields:
                return fields[n]
        return None

    c_app = col("approach", "approach name")
    c_mv = col("movement", "turn")
    c_vol = col("demand (veh/h)", "volume", "vol")
    c_delay = col("delay (s)", "control delay", "avg delay")
    c_los = col("los", "level of service")
    c_vc = col("deg. sat.", "v/c", "degree of saturation")
    c_q95 = col("95% queue (ft)", "queue (ft)", "back of queue (ft)")

    sc = IntersectionScenario(
        intersection_id=Path(path).stem,
        name=Path(path).stem.replace("_", " "),
        control_type=ControlType.SIGNALIZED,
        methodology=Methodology.HCM7,
        scenario="Existing",
        source_software="SIDRA",
        movements={},
    )
    for row in reader:
        app = (row.get(c_app) or "").strip().lower() if c_app else ""
        mv_raw = (row.get(c_mv) or "").strip().lower() if c_mv else ""
        key = None
        for (ap, tn), code in _SIDRA_MOVEMENT_MAP.items():
            if ap in app and mv_raw.startswith(tn):
                key = code
                break
        if key is None:
            continue
        mvt = new_movement(key)
        mvt.volume_vph = _num(row.get(c_vol)) if c_vol else None
        mvt.delay_s = _num(row.get(c_delay)) if c_delay else None
        mvt.vc_ratio = _num(row.get(c_vc)) if c_vc else None
        mvt.queue95_ft = _num(row.get(c_q95)) if c_q95 else None
        los = (row.get(c_los) or "").strip().upper() if c_los else ""
        mvt.los = los or los_from_delay(mvt.delay_s)
        sc.movements[key] = mvt
    return [sc]


# --- Dispatcher --------------------------------------------------------------

def parse_file(path: str | Path) -> List[IntersectionScenario]:
    """Dispatch to the right parser by extension and content sniffing."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".xus":
        return parse_hcs7_text(p)
    if suffix in (".txt", ""):
        head = p.read_text(encoding="utf-8", errors="replace")[:4000].lower()
        if "hcs7" in head or "highway capacity software" in head:
            return parse_hcs7_text(p)
        return parse_synchro_text(p)
    if suffix == ".csv":
        head = p.read_text(encoding="utf-8", errors="replace")[:2000]
        low = head.lower()
        if head.lstrip().startswith("[") or "recordname" in low or "intid" in low:
            return parse_utdf_csv(p)
        if "approach" in low or "sidra" in low or "deg. sat" in low:
            return parse_sidra_csv(p)
        # Default CSV: try UTDF then SIDRA.
        res = parse_utdf_csv(p)
        return res or parse_sidra_csv(p)
    # Last resort: try the text report parser.
    return parse_synchro_text(p)


def parse_paths(paths: List[str | Path]) -> List[IntersectionScenario]:
    """Parse several files and flatten into one scenario list."""
    out: List[IntersectionScenario] = []
    for p in paths:
        try:
            out.extend(parse_file(p))
        except Exception:  # pragma: no cover - keep one bad file from killing a batch
            continue
    return out
