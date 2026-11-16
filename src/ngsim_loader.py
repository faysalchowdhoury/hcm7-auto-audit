"""Reconstruct real HCM movement-level operations from NGSIM arterial trajectories.

Input: the public NGSIM trajectory CSV for a signalized-arterial site (Peachtree
St, Atlanta), fetched by ``scripts/download_data.py`` from data.transportation.gov.

For each intersection, main-street approach direction and turn movement we *measure*
(not model) the operational quantities an HCM analysis reports, so the QA/QC auditor
can be exercised against real field ground truth:

    volume (veh/h)          distinct vehicles on the movement, scaled to one hour
    heavy-vehicle %         share of trucks (NGSIM v_class == 3)
    control delay (s/veh)   travel-time method: actual approach travel time minus the
                            free-flow travel time at the approach 85th-percentile speed
    LOS                     HCM 7th Ed. signalized thresholds on control delay
    95th-pct queue (ft)     95th percentile of the per-frame back-of-queue distance
    saturation flow         3600 / median saturated discharge headway, measured only
                            from vehicles that were stopped in queue (may be None if
                            too few saturated cycles are observed)

Key methodology point: NGSIM sets ``int_id`` to 1..5 only while a vehicle is physically
within an intersection; on the upstream approach (where queues form) ``int_id`` is 0.
We therefore use ``int_id`` only to learn each vehicle's movement/direction membership,
then analyse that vehicle's *full* trajectory within a local_y band around the stop bar.
Timing uses frame_id (uniform 10 Hz). Documented in docs/DATA.md.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from .schema import (
    ControlType, IntersectionScenario, Methodology, los_from_delay, new_movement,
)

FPS = 10.0
DT = 1.0 / FPS
APPROACH_FT = 180.0
STOP_SPEED_FPS = 5.0
MIN_TRAVEL_FT = 20.0
HEAVY_CLASS = 3
MAIN_DIRS = {2: "NB", 4: "SB"}
MVT_SUFFIX = {1: "T", 2: "L", 3: "R"}

PEACHTREE_NAMES = {
    1: "Peachtree St & 10th St", 2: "Peachtree St & 11th St",
    3: "Peachtree St & 12th St", 4: "Peachtree St & 13th St",
    5: "Peachtree St & 14th St",
}


def load_trajectories(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype={"vehicle_id": str})
    for c in ("frame_id", "local_x", "local_y", "v_vel", "v_class",
              "int_id", "direction", "movement", "lane_id", "v_length"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["frame_id", "local_y", "v_vel", "direction"])
    return df


def _intersection_centers(df: pd.DataFrame) -> Dict[int, float]:
    """Stop-bar local_y per intersection, from the int_id-tagged points."""
    centers = {}
    for k in range(1, 6):
        pts = df.loc[df["int_id"] == k, "local_y"]
        if len(pts):
            centers[k] = float(pts.median())
    return centers


def _membership(df: pd.DataFrame) -> pd.DataFrame:
    """Distinct (vehicle, intersection, direction, movement) tuples from tags."""
    tag = df[df["int_id"].between(1, 5)]
    return tag[["vehicle_id", "int_id", "direction", "movement"]].drop_duplicates()


def _band(sub: pd.DataFrame, center: float, direction: int) -> pd.DataFrame:
    y = sub["local_y"]
    if direction == 2:    # NB travels +y; approach is below the stop bar
        return sub[(y >= center - APPROACH_FT) & (y <= center + 5)]
    return sub[(y <= center + APPROACH_FT) & (y >= center - 5)]  # SB


def _free_flow_fps(band_df: pd.DataFrame) -> float:
    moving = band_df.loc[band_df["v_vel"] > STOP_SPEED_FPS, "v_vel"]
    v = float(np.percentile(moving, 85)) if len(moving) else 25.0
    return max(v, 10.0)


def _control_delay(band_df: pd.DataFrame, v_ff: float) -> Optional[float]:
    delays = []
    for _vid, g in band_df.groupby("vehicle_id"):
        g = g.sort_values("frame_id")
        y = g["local_y"].to_numpy()
        f = g["frame_id"].to_numpy()
        if len(y) < 2:
            continue
        dist = abs(y[-1] - y[0])
        if dist < MIN_TRAVEL_FT:
            continue
        travel_t = (f[-1] - f[0]) * DT
        delays.append(max(0.0, travel_t - dist / v_ff))
    return float(np.mean(delays)) if delays else None


def _queue95(band_df: pd.DataFrame, center: float) -> Optional[float]:
    stopped = band_df[band_df["v_vel"] <= STOP_SPEED_FPS]
    if stopped.empty:
        return None
    dist = (stopped["local_y"] - center).abs()
    per_frame = dist.groupby(stopped["frame_id"]).max()
    if per_frame.empty:
        return None
    return float(np.percentile(per_frame.to_numpy(), 95))


def _saturation_flow(band_df: pd.DataFrame, center: float, direction: int) -> Optional[float]:
    """Saturation flow (veh/h/lane) from vehicles that were stopped then discharged."""
    headways = []
    for _lane, g in band_df.groupby("lane_id"):
        crossings = []
        for _vid, v in g.groupby("vehicle_id"):
            v = v.sort_values("frame_id")
            y = v["local_y"].to_numpy()
            s = v["v_vel"].to_numpy()
            f = v["frame_id"].to_numpy()
            if (s > STOP_SPEED_FPS).all():
                continue                      # never queued -> not a saturated discharge
            for i in range(len(y)):
                crossed = (y[i] >= center) if direction == 2 else (y[i] <= center)
                if crossed and s[i] > STOP_SPEED_FPS:
                    crossings.append(f[i])
                    break
        crossings = np.sort(np.array(crossings))
        if len(crossings) >= 2:
            h = np.diff(crossings) * DT
            headways.extend(h[(h >= 1.0) & (h <= 4.0)].tolist())
    if len(headways) < 6:
        return None
    return float(3600.0 / np.median(headways))


def build_scenarios(path: str | Path, site: str = "peachtree",
                    scenario_name: str = "Existing (NGSIM field)") -> List[IntersectionScenario]:
    """Return one IntersectionScenario per intersection, from real field measurements."""
    df = load_trajectories(path)
    centers = _intersection_centers(df)
    members = _membership(df)
    # one vehicle class per vehicle (constant in NGSIM)
    vclass = (df.dropna(subset=["v_class"]).groupby("vehicle_id")["v_class"].first())
    dur_s = max(1.0, (df["frame_id"].max() - df["frame_id"].min()) * DT)
    names = PEACHTREE_NAMES if site == "peachtree" else {}

    out: List[IntersectionScenario] = []
    for k in sorted(centers):
        center = centers[k]
        sc = IntersectionScenario(
            intersection_id=str(k),
            name=names.get(k, f"{site.title()} intersection {k}"),
            control_type=ControlType.SIGNALIZED,
            methodology=Methodology.HCM7,
            scenario=scenario_name,
            corridor=f"{site.title()} St Corridor (NGSIM)",
            source_software="NGSIM trajectories (measured)",
            movements={},
        )
        for direction, dname in MAIN_DIRS.items():
            dmem = members[(members["int_id"] == k) & (members["direction"] == direction)]
            if dmem.empty:
                continue
            app_vids = dmem["vehicle_id"].unique()
            app_band = _band(df[df["vehicle_id"].isin(app_vids)], center, direction)
            v_ff = _free_flow_fps(app_band)
            sat = _saturation_flow(app_band, center, direction)
            for mvt in (1, 2, 3):
                mids = dmem.loc[dmem["movement"] == mvt, "vehicle_id"].unique()
                nveh = len(mids)
                if nveh == 0:
                    continue
                band_m = _band(df[df["vehicle_id"].isin(mids)], center, direction)
                heavy = int((vclass.reindex(mids) == HEAVY_CLASS).sum())
                delay = _control_delay(band_m, v_ff)
                q95 = _queue95(band_m, center)
                name = dname + MVT_SUFFIX[mvt]
                sc.movements[name] = new_movement(
                    name,
                    volume_vph=round(nveh * 3600.0 / dur_s, 1),
                    heavy_veh_pct=round(100.0 * heavy / nveh, 1),
                    sat_flow_vphgpl=round(sat, 1) if sat else None,
                    delay_s=round(delay, 1) if delay is not None else None,
                    los=los_from_delay(delay) if delay is not None else None,
                    queue95_ft=round(q95, 1) if q95 is not None else None,
                )
        num = sum((m.volume_vph or 0) * m.delay_s
                  for m in sc.movements.values() if m.delay_s is not None)
        den = sum((m.volume_vph or 0)
                  for m in sc.movements.values() if m.delay_s is not None)
        if den > 0:
            sc.overall_delay_s = round(num / den, 1)
            sc.overall_los = los_from_delay(sc.overall_delay_s)
        out.append(sc)
    return out
