import csv
import json
import struct
from pathlib import Path

import pytest

from src.hcm7audit.audit import analyze, load_scenarios
from src.hcm7audit.cli import main
from src.hcm7audit.warrants import screen

DATA = Path(__file__).resolve().parents[1] / "sample_data" / "demo_corridor.json"


@pytest.fixture(scope="module")
def data():
    return load_scenarios(DATA)


def test_analysis_is_complete(data):
    movements, summaries = analyze(data)
    assert len(summaries) == 2 * len(data["signalized"])
    assert all(r["delay_s"] > 0 and r["capacity_vph"] > 0 for r in movements)


def test_hourly_profile_reproduces_peak_hour_counts(data):
    for result in screen(data):
        node = next(n for n in data["signalized"] + data["unsignalized"]
                    if n["name"] == result["intersection"])
        for hour, period in ((7, "AM"), (17, "PM")):
            row = next(h for h in result["hours"] if h["hour"] == hour)
            v = node["volumes"][period]
            assert row["major"] == sum(v["EB"]) + sum(v["WB"])
            assert row["minor"] == max(sum(v["NB"]), sum(v["SB"]))


def test_bad_timing_is_rejected(tmp_path, data):
    broken = json.loads(json.dumps(data))
    broken["signalized"][0]["timing"]["AM"]["major_left"] += 5
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(broken), encoding="utf-8")
    with pytest.raises(ValueError):
        load_scenarios(path)


def test_cli_writes_tables_and_300dpi_white_figures(tmp_path):
    assert main(["--input", str(DATA), "--out", str(tmp_path / "o"),
                 "--assets", str(tmp_path / "a")]) == 0
    with (tmp_path / "o" / "audit_movements.csv").open(encoding="utf-8") as handle:
        assert len(list(csv.DictReader(handle))) == 72
    figures = sorted((tmp_path / "a").glob("fig*.png"))
    assert len(figures) == 3
    import matplotlib.image as mpimg
    for figure in figures:
        raw = figure.read_bytes()
        at = raw.index(b"pHYs") + 4
        assert struct.unpack(">I", raw[at:at + 4])[0] == 11811  # 300 DPI in px/m
        assert tuple(mpimg.imread(figure)[0, 0][:3]) == (1.0, 1.0, 1.0)
