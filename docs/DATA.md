# Data provenance and methodology

## Source

All field-measured quantities in this repository come from the **NGSIM Peachtree Street**
vehicle-trajectory dataset — a public US DOT dataset collected on Peachtree St between
10th and 14th Street in Atlanta, GA, and published on the USDOT ITS DataHub as
*"Next Generation Simulation (NGSIM) Vehicle Trajectories and Supporting Data"*
(dataset [`8ect-6jqj`](https://data.transportation.gov/d/8ect-6jqj)).

`scripts/download_data.py` fetches the `location = 'peachtree'` subset (~874,000
trajectory rows, five signalized intersections, one ~17-minute observation window) with
the columns needed to reconstruct movements: `vehicle_id, frame_id, local_x, local_y,
v_vel, v_class, int_id, direction, movement, lane_id`.

## Measured vs. coded

| Quantity | Source |
|---|---|
| Volume (veh/h) | **Measured** — distinct vehicles per movement, scaled to 1 h |
| Heavy-vehicle % | **Measured** — NGSIM `v_class == 3` (truck) |
| Control delay (s/veh) | **Measured** — travel-time method (below) |
| LOS | **Derived** — HCM 7th Ed. signalized thresholds on measured delay |
| 95th-pct queue (ft) | **Measured** — 95th percentile of per-frame back-of-queue |
| Saturation flow | **Measured (estimate)** — discharge headway of queued vehicles |
| Turn-bay storage (ft) | **Coded** — typical plan value (not in trajectory data) |
| PHF | **Coded** — 0.92 (a 17-min window cannot yield an hourly PHF) |
| Cycle / yellow / all-red | **Coded** — representative signal timing |
| Crosswalk length / FDW | **Coded** — representative geometry |

No-Build and Build scenarios in `Peachtree_MultiScenario.*` are **projections** from the
measured existing condition using a documented growth factor (No-Build ×1.08 volume,
Build ×1.16), with four **injected, labeled** modeling defects for QA/QC testing. The
real existing condition carries no injected defects and is used to demonstrate the
auditor's false-positive behavior.

## Measurement methodology

**Intersection location.** NGSIM tags `int_id = 1..5` only while a vehicle is physically
within an intersection; on the upstream approach (where queues form) `int_id = 0`. We
therefore use `int_id` only to learn each vehicle's movement/direction membership, then
analyse that vehicle's *full* trajectory within a ±180 ft `local_y` band around the stop
bar. Stop-bar positions (intersection centres) are the median `local_y` of the
`int_id`-tagged points: ≈ 189, 711, 1195, 1617, 2014 ft. Timing uses `frame_id` (uniform
10 Hz) rather than the raw `global_time` field.

**Control delay (travel-time method).** For each vehicle crossing the approach band,
delay = actual travel time − (distance travelled ÷ free-flow speed), where free-flow
speed is the 85th-percentile moving speed on that approach. Averaged over the movement's
vehicles, clamped at zero. (Example: Int-1 NB through — 41 % of vehicles stop, mean
control delay ≈ 35 s, LOS D.)

**95th-percentile queue.** Per frame, among stopped vehicles (speed ≤ 5 ft/s) of the
movement in the band, the back-of-queue is the farthest-upstream distance from the stop
bar; the reported value is the 95th percentile of that series over all frames.

**Saturation flow.** For each lane, the headways between successive vehicles that were
stopped in queue and then crossed the stop bar while moving; saturation flow =
3600 ÷ median saturated headway (1–4 s). Reported only where ≥ 6 saturated headways are
observed, else left blank. From a 17-minute window this is an estimate, not a full HCM
saturation-flow study, and is flagged as such by rule HCM7-S01 for one approach.

## Reproducing

```bash
python scripts/download_data.py --site peachtree --out data/ngsim
python scripts/build_sample.py  --data data/ngsim/peachtree.csv.gz
```

`data/` is gitignored; the committed `sample_data/` files are the serialized output so
the app and tests run without downloading. The download is deterministic (ordered by
`vehicle_id, frame_id`).
