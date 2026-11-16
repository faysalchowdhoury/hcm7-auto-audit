"""Download real NGSIM arterial trajectory data from the USDOT ITS DataHub.

Source: "Next Generation Simulation (NGSIM) Vehicle Trajectories and Supporting
Data" (dataset 8ect-6jqj) on data.transportation.gov, a public US DOT dataset.

We keep the Peachtree Street (Atlanta) and/or Lankershim Blvd (Los Angeles)
signalized-arterial sites, which carry the intersection id, approach direction,
and turn movement needed to reconstruct HCM movement-level operations.

Usage:
    python scripts/download_data.py --site peachtree --out data/ngsim
"""
from __future__ import annotations

import argparse
import gzip
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

DATASET = "8ect-6jqj"
BASE = f"https://data.transportation.gov/resource/{DATASET}.json"
COLUMNS = ["vehicle_id", "frame_id", "global_time", "local_x", "local_y",
           "v_length", "v_vel", "v_class", "int_id", "section_id",
           "direction", "movement", "lane_id"]
PAGE = 50000


def fetch_page(site: str, offset: int, timeout: int = 120) -> list:
    import json
    params = {
        "$select": ",".join(COLUMNS),
        "$where": f"location='{site}'",
        "$order": "vehicle_id,frame_id",
        "$limit": PAGE,
        "$offset": offset,
    }
    url = BASE + "?" + urllib.parse.urlencode(params, safe="(),'=")
    req = urllib.request.Request(url, headers={"User-Agent": "hcm7-auto-audit/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def download(site: str, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{site}.csv.gz"
    import csv
    n = 0
    with gzip.open(out, "wt", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        offset = 0
        while True:
            for attempt in range(4):
                try:
                    rows = fetch_page(site, offset)
                    break
                except Exception as e:  # transient network/server errors
                    if attempt == 3:
                        raise
                    print(f"  retry {attempt + 1} at offset {offset}: {e}", file=sys.stderr)
                    time.sleep(3 * (attempt + 1))
            if not rows:
                break
            for row in rows:
                writer.writerow({c: row.get(c, "") for c in COLUMNS})
            n += len(rows)
            print(f"  {site}: {n} rows", flush=True)
            if len(rows) < PAGE:
                break
            offset += PAGE
    print(f"wrote {out} ({n} rows, {out.stat().st_size / 1e6:.1f} MB)")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--site", default="peachtree",
                    choices=["peachtree", "lankershim"], nargs="+",
                    help="NGSIM arterial site(s) to download")
    ap.add_argument("--out", default="data/ngsim", help="output directory")
    args = ap.parse_args()
    sites = args.site if isinstance(args.site, list) else [args.site]
    for s in sites:
        download(s, Path(args.out))


if __name__ == "__main__":
    main()
