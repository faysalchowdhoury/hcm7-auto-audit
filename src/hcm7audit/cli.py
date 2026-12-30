"""Command line runner."""
from __future__ import annotations

import argparse
from pathlib import Path

from .audit import analyze, load_scenarios
from .export import warrant_table, write_csv
from .warrants import screen


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="run_audit.py",
        description="Audit signalized intersections and screen signal / all-way stop warrants.")
    parser.add_argument("--input", default="sample_data/demo_corridor.json",
                        help="scenario JSON file (default: %(default)s)")
    parser.add_argument("--out", default="outputs", help="CSV folder (default: %(default)s)")
    parser.add_argument("--assets", default="assets", help="figure folder (default: %(default)s)")
    parser.add_argument("--no-figures", action="store_true", help="skip figure rendering")
    args = parser.parse_args(argv)

    data = load_scenarios(args.input)
    movements, summaries = analyze(data)
    warrants = screen(data)

    out = Path(args.out)
    written = [write_csv(movements, out / "audit_movements.csv"),
               write_csv(summaries, out / "audit_intersections.csv"),
               write_csv(warrant_table(warrants), out / "warrant_screening.csv")]
    if not args.no_figures:
        from .figures import render_all
        written += render_all(movements, summaries, warrants, Path(args.assets))

    print(f"{data['corridor']}\n")
    print(f"{'Intersection':<16}{'Peak':<6}{'Delay':>7}  LOS  {'Xc':>5}  "
          f"{'v/c>1':>5}  {'Bays over':>9}")
    for s in summaries:
        print(f"{s['intersection']:<16}{s['period']:<6}{s['delay_s']:>7.1f}   {s['los']}   "
              f"{s['critical_vc']:>5.2f}  {s['movements_over_capacity']:>5}  "
              f"{s['bays_over_storage']:>9}")
    print("\nWarrants (W1 8-hour, W2 4-hour, W3 peak hour, AWS all-way stop volume)")
    for r in warrants:
        flags = "  ".join(f"{label}={'MET' if r[key]['met'] else 'no'}" for label, key in
                          (("W1", "warrant1"), ("W2", "warrant2"), ("W3", "warrant3"),
                           ("AWS", "all_way_stop")))
        print(f"{r['intersection']:<16}{flags}")
    print("\nWrote:\n" + "\n".join(f"  {p.as_posix()}" for p in written))
    return 0
