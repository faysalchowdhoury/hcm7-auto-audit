# hcm7-auto-audit

**Zero-touch HCM 7th Edition QA/QC auditor and multi-scenario report generator**, built
on **real** signalized-arterial field data.

Traffic-operations engineers and DOT reviewers spend hours re-checking capacity analyses
(Synchro, HCS7, SIDRA) for the same recurring coding mistakes before a submittal is
accepted. `hcm7-auto-audit` parses those exports into one schema, runs six HCM 7th
Edition / MUTCD QA/QC checks, and produces a live-formula Excel workbook and a
standalone HTML submittal report — in one click.

It is validated on **real NGSIM field measurements** from the Peachtree St corridor in
Atlanta: on the real, well-operating corridor the auditor raises **zero critical
false positives**, and when the same corridor is perturbed with labeled modeling
defects it flags every one.

![Workflow](docs/figures/hcm7_audit_workflow.png)

## Data (real, public)

The sample corridor is reconstructed from the **NGSIM Peachtree Street** vehicle
trajectories (Atlanta, GA), a public US DOT dataset on the ITS DataHub
([`8ect-6jqj`](https://data.transportation.gov/d/8ect-6jqj), `location = peachtree`:
five signalized intersections at 10th–14th St, ~874k trajectory rows).

`src/ngsim_loader.py` **measures** HCM movement-level operations directly from the
trajectories — volume, % heavy vehicles, control delay (travel-time method), LOS,
95th-percentile back-of-queue, and saturation flow (discharge headway). Design inputs
not present in trajectory data (turn-bay storage, PHF, cycle/clearance, crosswalk
geometry) are coded with typical values and clearly labeled. See
[`docs/DATA.md`](docs/DATA.md) for the full measured-vs-coded breakdown and methodology.

```bash
python scripts/download_data.py --site peachtree --out data/ngsim   # fetch real data
python scripts/build_sample.py  --data data/ngsim/peachtree.csv.gz  # rebuild sample_data
```

Measured existing condition (real NGSIM field data, 29 movements across 5 intersections):

| Intersection | Overall delay | LOS |
|---|--:|:--:|
| Peachtree & 10th | 34.3 s | C |
| Peachtree & 11th | 19.5 s | B |
| Peachtree & 12th | 15.3 s | B |
| Peachtree & 13th |  4.4 s | A |
| Peachtree & 14th | 22.4 s | C |

## Supported inputs (`src/parsers.py`)

Deterministic, fault-tolerant parsers that normalize into the unified
`IntersectionScenario` schema (`src/schema.py`):

| Software | Formats |
|---|---|
| **Synchro** | HCM 6th/7th intersection report text; UTDF `.csv` (Lanes/Volume/Timing sections) |
| **HCS7** | `.xus` XML and `.txt` summary |
| **SIDRA Intersection** | movement-summary `.csv` |

Missing fields degrade to `None` rather than raising; the dispatcher (`parse_file`)
routes by extension and content sniffing.

## QA/QC rule engine (`src/auditor.py`)

Each finding carries a severity, rule id, movement, actual-vs-expected values, a
manual citation, and an actionable fix.

| Rule | Severity | Checks |
|---|---|---|
| **HCM7-Q01** | CRITICAL | 95th-pct turn-bay queue exceeds coded storage (spillback into through lane) |
| **MUTCD-P01** | CRITICAL | Pedestrian clearance (FDW) ≥ crosswalk length ÷ 3.5 ft/s (MUTCD 4E.06) |
| **HCM7-S01** | WARNING | Adjusted saturation flow outside 1,450–2,050 vphgpl without justification |
| **HCM7-V01** | WARNING | PHF / %HV inconsistent across scenarios at the same movement (copy-paste error) |
| **HCM7-T01** | WARNING | Mismatched cycle lengths in a coordinated group; lost-time vs. clearance sanity |
| **DOT-LOS01** | CRITICAL | Movement degrading from acceptable (A–D) to failing (E/F) or v/c > 0.95 in Build |

Thresholds live in `AuditConfig` and are overridable per agency.

## Results

**On the real field data the auditor is clean.** Auditing the measured NGSIM Peachtree
existing condition raises **0 critical and 0 LOS/queue/ped false positives** — only a
single low-saturation-flow note at one approach (an estimate from a 17-minute window),
flagged for field review. Compliance score 79/100.

**On injected defects it is complete.** The `Peachtree_MultiScenario` dataset adds two
horizon-year *projections* (documented growth) with four labeled modeling defects
injected. The auditor detects all four:

| Injected defect | Rule fired |
|---|---|
| Int-1 NBL turn bay coded 120 ft < 95th-pct queue | HCM7-Q01 (critical) |
| Int-3 FDW 11 s for a 64 ft crosswalk | MUTCD-P01 (critical) |
| Int-1 SBL projected LOS D (No-Build) → F (Build) | DOT-LOS01 (critical) |
| Int-2 NBT %HV copy-paste jump to 9 % | HCM7-V01 (warning) |

![Corridor audit](docs/figures/corridor_los_queue_audit.png)

## Deliverables (`src/exporters.py`)

* **Excel workbook** (`openpyxl`) — `Executive_Summary`, `Movement_Comparison` (with
  **live Excel formulas** such as `=K2-C2` for delay delta and
  `=IF(M2>N2,"SPILLBACK","OK")` — no hardcoded calculated columns), and a filterable
  `QA_QC_Audit_Log`.
* **Standalone HTML report** — single self-contained file with scenario filters,
  LOS badges, queue-to-storage progress bars, and collapsible audit cards, ready to
  email to a DOT reviewer.

## Interactive app (`app.py`)

```bash
pip install -r requirements.txt
streamlit run app.py
```

One-click **Load Peachtree corridor (real + projections)**, or drag-and-drop your own
`.txt` / `.csv` / `.xus` exports. Three tabs: multi-scenario LOS & delay matrix with
bottleneck charts; severity-filtered QA/QC audit with queue-vs-storage gauges; and
one-click Excel / HTML export.

## Quickstart

```bash
pip install -r requirements.txt
pytest                                   # 19 tests
python scripts/download_data.py          # real NGSIM Peachtree data
python scripts/build_sample.py           # rebuild sample_data from it
python scripts/generate_figures.py       # 300-DPI figures -> docs/figures/
streamlit run app.py
```

## Layout

```
src/schema.py         unified IntersectionScenario / Movement schema + LOS tables
src/parsers.py        Synchro / HCS7 / SIDRA parsers + dispatcher
src/ngsim_loader.py   measure real HCM operations from NGSIM trajectories
src/writers.py        serialise scenarios back to Synchro text / UTDF
src/auditor.py        six-rule HCM7 / MUTCD / DOT QA/QC engine
src/exporters.py      live-formula Excel workbook + standalone HTML report
app.py                Streamlit app
scripts/              download_data.py, build_sample.py, generate_figures.py
sample_data/          real Peachtree existing + multi-scenario demo (Synchro + UTDF)
tests/                pytest suite (parsers, all six rules, real-data audit, xlsx)
```

## Limitations

The sample corridor is one 17-minute NGSIM observation; saturation flow from such a
window is an estimate, not a full HCM field study. Horizon-year No-Build/Build
conditions are projections, not observed, and the four demonstration defects are
injected and labeled — the real existing condition is used to show the auditor's
(near-zero) false-positive behavior. The rules encode common DOT review triggers but
do not replace engineering judgment or the current manuals.

## License

MIT. NGSIM is public US DOT data (ITS DataHub). HCM and MUTCD thresholds are cited for
convenience; confirm against the current editions and your agency's policy.
