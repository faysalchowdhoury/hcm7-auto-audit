# hcm7-auto-audit

HCM-based auditing of signalized intersections and corridors, in two tools that share one repository:

| Tool | Use it to | Demonstrated on | Run |
|---|---|---|---|
| [Analysis engine](#1-analysis-engine-from-counts-to-los-queues-and-warrants) | compute delay, LOS, v/c and queues from counts, and screen MUTCD warrants | a **hypothetical** corridor | `python run_audit.py` |
| [QA/QC auditor](#2-qaqc-auditor-check-synchro-hcs7-and-sidra-analyses) | check existing Synchro, HCS7 and SIDRA analyses for coding errors | **real** NGSIM Peachtree data, plus labeled injected defects | `streamlit run app.py` |

The two tools use separate code and data. The NGSIM results apply to the QA/QC auditor only; **the analysis engine has not been validated** against field data, HCS or other software.
Not affiliated with or endorsed by TRB or FHWA.

## 1. Analysis engine: from counts to LOS, queues and warrants

> **The corridor in this section is hypothetical.** "Demonstration Arterial" and its counts, geometry and signal timing were written to exercise the engine. They say nothing about any real street.

### Findings for the demonstration corridor

Four signalized intersections (A Street to D Boulevard), AM and PM peak hours, plus two
stop-controlled candidates (E Lane and F Court).

| Intersection | AM delay (s) / LOS | PM delay (s) / LOS | PM critical v/c | Turn bays over storage, AM / PM |
|---|---|---|---:|---|
| A Street | 33.9 / C | 40.2 / D | 0.78 | 2 / 3 |
| B Avenue | 42.7 / D | **69.3 / E** | **1.05** | 4 / 5 |
| C Road | 24.7 / C | 29.1 / C | 0.73 | 0 / 0 |
| D Boulevard | 48.9 / D | **69.2 / E** | **1.00** | 6 / 6 |

1. **B Avenue PM is the worst case.** The southbound through/right group runs at v/c 1.35,
   214 s/veh, with a 95th percentile queue of about 1,420 ft. The PM plan in this scenario
   is identical to the AM plan; a retimed plan has not been tested.
2. **D Boulevard PM is at capacity** (critical v/c 1.00), with southbound through/right at
   v/c 1.10.
3. **Turn-bay storage is short in 26 of 40 bay-hours.** The B Avenue northbound left needs
   about 377 ft in a 125 ft bay in the PM.
4. **Intersection LOS hides movement failures.** C Road is LOS C overall in the PM, yet four
   of its lane groups are LOS E.
5. **Warrants:** E Lane meets signal Warrants 1, 2 and 3 on volume but not the all-way stop
   volume warrant. F Court is the reverse. Warrant 3 is intended for unusual cases only, and
   no met warrant by itself justifies a device.

#### Level of service heatmap

![LOS and delay by movement, AM and PM](assets/fig1_los_heatmap_corridor.png)

#### v/c ratio against queue and storage

![Turn-bay v/c against queue over storage](assets/fig2_vc_vs_queue_length.png)

#### Warrant screening

![MUTCD warrant screening dashboard](assets/fig3_warrant_screening_dashboard.png)

### Run it

Python 3.10 or newer.

```bash
pip install -r requirements.txt
python run_audit.py          # CSVs -> outputs/, figures -> assets/
```


Options: `--input my_corridor.json`, `--out DIR`, `--assets DIR`, `--no-figures`.

To audit your own corridor, copy [`sample_data/demo_corridor.json`](sample_data/demo_corridor.json).
Volumes are `[left, through, right]` per approach, EB/WB is the major street, and the four
phase splits must add to the cycle length. The bundled hourly counts are the peak-hour
volumes scaled by `hourly_profile`.

### Sample output

[`outputs/audit_movements.csv`](outputs/audit_movements.csv) (selected columns):

| intersection | period | approach | movement | vc_ratio | delay_s | los | queue95_ft | storage_ft |
|---|---|---|---|---:|---:|---|---:|---:|
| A Street | AM | EB | L | 0.625 | 57.0 | E | 251.8 | 250 |
| A Street | AM | EB | TR | 0.782 | 30.0 | C | 844.7 | |
| A Street | AM | WB | L | 0.454 | 49.3 | D | 173.0 | 250 |
| A Street | AM | WB | TR | 0.542 | 23.9 | C | 528.6 | |

[`outputs/warrant_screening.csv`](outputs/warrant_screening.csv) (selected columns):

| intersection | control | w1_met | w2_hours_above_curve | w3_hours_above_curve | aws_hours | aws_met |
|---|---|---|---:|---:|---:|---|
| E Lane | two-way stop | True | 8 | 4 | 6 | False |
| F Court | two-way stop | False | 0 | 0 | 9 | True |

[`outputs/audit_intersections.csv`](outputs/audit_intersections.csv) holds approach and
intersection delay, LOS, critical v/c and exception counts.

### Method and simplifications

| Quantity | Implementation |
|---|---|
| Saturation flow | `s0 N fw fHV fa fLU fLT fRT` |
| Uniform delay d1 | Queue accumulation polygon with platoon ratio by arrival type |
| Incremental delay d2 | `900T[(X-1) + sqrt((X-1)^2 + 8kIX/(cT))]`, T = 0.25 h |
| LOS | 10 / 20 / 35 / 55 / 80 s; lane groups with v/c > 1 are F |
| Queue | Polygon back of queue plus `c d2 / 3600`, per lane |
| Warrant 1 | Table 4C-1, including the 80% combination and 70% / 56% columns |
| Warrants 2 and 3 | Figures 4C-1 to 4C-4, read from the PDF vector paths |
| All-way stop | Section 2B.16 (Warrant D, 8-hour volume) |

Where this differs from a full HCM 7th Edition analysis:

* Pretimed control with protected-only left turns. No actuated, permitted or
  protected-permitted phasing.
* Heavy-vehicle factor is `1 / (1 + P_HV)` (car equivalent of 2.0) on level grade, not the
  combined heavy-vehicle and grade equation of the operational method.
* The 95th percentile factor `1.6 + exp(-Q/30)` is the HCM 2000 pretimed form.
* No initial queue (d3 = 0), upstream filtering I = 1, no right-turn-on-red.
* Parking, bus, pedestrian/bicycle and spillback factors are 1.0. Oversaturated
  approaches do not meter downstream arrivals.

Warrant screening covers volumes only. It does not apply right-turn reductions, Warrant 3
delay criterion A, signal Warrants 4 to 9, or the other all-way stop warrants. Hours below
where a printed curve begins are counted as not meeting it. Digitized curve floors agree
with the printed values to within about 3 vph, so treat points that close to a curve as
borderline.

## 2. QA/QC auditor: check Synchro, HCS7 and SIDRA analyses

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

### Data (real, public)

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

### Supported inputs (`src/parsers.py`)

Deterministic, fault-tolerant parsers that normalize into the unified
`IntersectionScenario` schema (`src/schema.py`):

| Software | Formats |
|---|---|
| **Synchro** | HCM 6th/7th intersection report text; UTDF `.csv` (Lanes/Volume/Timing sections) |
| **HCS7** | `.xus` XML and `.txt` summary |
| **SIDRA Intersection** | movement-summary `.csv` |

Missing fields degrade to `None` rather than raising; the dispatcher (`parse_file`)
routes by extension and content sniffing.

### QA/QC rule engine (`src/auditor.py`)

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

### Results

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

### Deliverables (`src/exporters.py`)

* **Excel workbook** (`openpyxl`) — `Executive_Summary`, `Movement_Comparison` (with
  **live Excel formulas** such as `=K2-C2` for delay delta and
  `=IF(M2>N2,"SPILLBACK","OK")` — no hardcoded calculated columns), and a filterable
  `QA_QC_Audit_Log`.
* **Standalone HTML report** — single self-contained file with scenario filters,
  LOS badges, queue-to-storage progress bars, and collapsible audit cards, ready to
  email to a DOT reviewer.

### Interactive app (`app.py`)

```bash
pip install -r requirements.txt
streamlit run app.py
```

One-click **Load Peachtree corridor (real + projections)**, or drag-and-drop your own
`.txt` / `.csv` / `.xus` exports. Three tabs: multi-scenario LOS & delay matrix with
bottleneck charts; severity-filtered QA/QC audit with queue-vs-storage gauges; and
one-click Excel / HTML export.

### Limitations

The sample corridor is one 17-minute NGSIM observation; saturation flow from such a
window is an estimate, not a full HCM field study. Horizon-year No-Build/Build
conditions are projections, not observed, and the four demonstration defects are
injected and labeled — the real existing condition is used to show the auditor's
(near-zero) false-positive behavior. The rules encode common DOT review triggers but
do not replace engineering judgment or the current manuals.

### Run it

```bash
pip install -r requirements.txt
python scripts/download_data.py          # real NGSIM Peachtree data
python scripts/build_sample.py           # rebuild sample_data from it
python scripts/generate_figures.py       # 300-DPI figures -> docs/figures/
streamlit run app.py
```

## Tests

```bash
pip install -r requirements.txt
pytest
```

## Layout

```
src/hcm7audit/        analysis engine: hcm, audit, warrants, figures, export, cli
src/*.py              QA/QC auditor: schema, parsers, auditor, exporters, writers, ngsim_loader
run_audit.py          analysis engine runner
app.py                Streamlit app for the QA/QC auditor
sample_data/          real Peachtree files and the hypothetical demo_corridor.json
outputs/, assets/     analysis engine CSVs and figures
docs/                 data provenance and auditor figures
scripts/, tools/      data download, figure and MUTCD curve extraction scripts
tests/                pytest suite
```

## Sources

* Transportation Research Board, *Highway Capacity Manual*, 7th Edition (2022), Chapter 19.
* FHWA, [*Manual on Uniform Traffic Control Devices*, 11th Edition](https://mutcd.fhwa.dot.gov/)
  (2023), Sections 2B.12 to 2B.17 and 4C.01 to 4C.04.

## License

MIT. NGSIM is public US DOT data (ITS DataHub). HCM and MUTCD thresholds are cited for
convenience; confirm against the current editions and your agency's policy.
