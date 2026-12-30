# Peachtree St Corridor sample data

Built from **real** NGSIM Peachtree (Atlanta) field trajectories (`scripts/download_data.py` + `scripts/build_sample.py`).

- `Peachtree_Existing.*` -- real field-measured existing condition.
- `Peachtree_MultiScenario.*` -- real existing + horizon-year projections with four labeled modeling defects injected for QA/QC testing.

See `docs/DATA.md` for provenance and the measured-vs-coded field breakdown.
- `demo_corridor.json` -- **hypothetical** counts, geometry and timing for the HCM analysis engine (`run_audit.py`). Not field data.
