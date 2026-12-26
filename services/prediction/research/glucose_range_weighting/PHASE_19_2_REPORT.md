# Phase 19.2 — Improved carbohydrate absorption and timing

## Meal timing and data audit

Phase 19.1 found a 15-minute median predicted peak delay among 456 pairs with interior peaks. Its bounded shortening probe reduced rapid-rise underprediction and increased 120-minute MAE on the diagnostic sample. Phase 17 identified future meal and bolus availability as a major contributor to deployment errors. This phase isolates carbohydrate delivery and absorption against the frozen Phase 15 P15-G5 path.

The development parquet has 11,412 announcements. All 11,412 start recorded consumption in the same five-minute bin, and the following exact-mass consumption courses match all 11,412 announcements. Total grams agree at 592,657 g. For 10,557 meals (92.5%), consumption extends beyond the first bin. The mean meal-level center-of-mass delay is 4.67 minutes relative to its announcement. The export resolves timing at five minutes, so this audit establishes a delivery-shape difference and cannot resolve sub-bin timing.

`CarbSize` equals `carbs_g` on all 881,280 development rows. A0's GRU receives 24 hours of five-minute history. It pools prior rows into 15-minute bins with mean glucose/basal and bolus/carbohydrate sums divided by three, and retains the origin row separately. The matched research simulator uses announced grams on the original five-minute grid, including for the last six hours of replay. It adds the dose to D1 at the **start** of an interval and returns glucose at the **end**. Replay projects Q1 to each successive observed CGM boundary. The origin dose enters the first forecast interval once. The audit found no five-minute clock shift to correct. C1 replaces the verified whole-dose impulse approximation with a forward spread of the same grams. Development-only average delays were 2.22, 5.37 and 8.28 minutes for the <45 g, 45–<75 g and ≥75 g bands. The production forecasting path has its own confirmed-consumption input contract.

## Locked experiment

Selection used the three archived patient-disjoint folds across 17 development patients and 36,499 origins. C1 templates were fitted on the other patients in each fold, then refit on all development patients for validation. Other rules use fixed candidate settings and strictly historical, same-patient information. The screen prioritized development constraints on low detection, normal accuracy and 120-minute performance, followed by 60-minute high accuracy and MAE. The development results and selected settings were committed as `9d94026` before the Phase 19.2 validation run. A0 had prior training exposure to the development cohort.

| Model | Locked modification |
|---|---|
| C1 | Apply the development meal-size delivery template forward from the announcement. |
| C2 | Shorten tmax_g for a recent announced meal and observed positive 15-minute CGM trend. The taper starts above 0.5 mg/dL/min, reaches zero weight at 90 minutes since announcement and caps shortening at 20%. |
| C3 | Route 25% of grams through a pathway with tmax_g at 0.65× the frozen gastric estimate and 75% through a pathway at 1.10×, within the existing bounds. |
| C4 | Blend up to 50% toward a peak-aware tmax_g fit from the prior 28 days of completed, isolated, same-patient meals in the same size band. Require at least four meals and shrink toward frozen G2 with low support. |
| C5 | Combine C3's two pathways with C1's forward delivery template. This pair had the fewest development margin misses among combinations. |

Validation uses the original six patients and the same 10,881 windows as Phase 15 in both modes. Known inputs disclose the recorded future announcements and boluses, and the deployment proxy retains the origin's known controls with origin-held basal and no later new inputs. A scheduled C1 portion can continue after origin from a known announcement. Recorded consumption contributed only to the development audit and fixed delivery templates. C2 and C4 use context at or before origin. The 120-minute response must be complete before it can influence C4. The gastric estimates and residual inputs are identical between modes for the same origin.

Every candidate produces a raw forecast and a forecast with the exact frozen P15-G5 correction from the A0+G2 deployment ledger. The original gate receives the frozen A0+G2 trajectory. It therefore does not adjust to changes in the candidate trajectory. No GRU retraining or change to insulin dynamics, Q1 alignment, dose optimization or production code was made. The six testing patients stayed unopened.

The research-only Padova override remains in force. The current parquet SHA-256 is `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`. The baseline manifest expected `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`. The original strict integrity check is unchanged.

## Matched validation results

C4 is the only tested variant that met the stricter 60/120-minute objective in both forecast modes. All five candidates passed all six original guardrail comparisons, including low detection recovery, against the frozen A0 and three A1 seed controls in both modes. The candidate forecasts are deterministic.

MAE is in mg/dL. Accuracy is percent using strict absolute error below 22 mg/dL for low (<70) and normal (70–180), and below 30 mg/dL for high (>180). At 60 minutes there were 255 low, 9,743 normal and 883 high targets. Values below use the frozen residual correction for C1–C5.

### Known inputs

| Model | 30m MAE | 30m overall % | 60m MAE | 60m low % | 60m normal % | 60m high % | 60m overall % | 120m MAE | 120m high % | 120m overall % | Trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 13.78 | 82.94 | 17.86 | 62.35 | 75.15 | 46.55 | 72.53 | 22.80 | 40.23 | 59.01 | 16.65 |
| A0+G2 | 13.30 | 83.99 | 16.97 | 70.20 | 76.29 | 49.26 | 73.95 | 21.80 | 48.96 | 60.85 | 15.90 |
| P15-G5 | 12.61 | 85.67 | 16.41 | 73.33 | 77.07 | 53.00 | 75.03 | 21.57 | 52.47 | 61.95 | 15.38 |
| C1 | 12.87 | 84.72 | 17.07 | 73.33 | 75.66 | 48.58 | 73.41 | 21.89 | 49.09 | 61.26 | 15.75 |
| C2 | 12.52 | 85.75 | 16.40 | 73.33 | 76.92 | 54.13 | 74.98 | 21.65 | 52.21 | 61.85 | 15.38 |
| C3 | 12.42 | 86.10 | 16.09 | 72.55 | 77.80 | 54.36 | 75.77 | 21.55 | 52.73 | 62.09 | 15.24 |
| C4 | 12.44 | 85.79 | 16.15 | 73.33 | 77.36 | 54.02 | 75.37 | 21.40 | 53.52 | 62.31 | 15.19 |
| C5 | 12.52 | 85.90 | 16.50 | 72.16 | 76.90 | 51.76 | 74.74 | 21.68 | 51.30 | 61.74 | 15.40 |

### Deployment proxy

| Model | 30m MAE | 30m overall % | 60m MAE | 60m low % | 60m normal % | 60m high % | 60m overall % | 120m MAE | 120m high % | 120m overall % | Trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 13.84 | 82.84 | 19.97 | 63.14 | 71.50 | 41.45 | 68.86 | 29.21 | 13.28 | 50.87 | 19.25 |
| A0+G2 | 13.33 | 83.90 | 19.26 | 71.76 | 72.59 | 42.81 | 70.15 | 28.89 | 16.15 | 52.07 | 18.73 |
| P15-G5 | 12.63 | 85.55 | 18.63 | 74.90 | 73.36 | 45.41 | 71.12 | 28.03 | 16.93 | 53.87 | 18.03 |
| C1 | 12.96 | 84.46 | 19.07 | 73.73 | 72.17 | 43.60 | 69.89 | 28.09 | 16.80 | 53.62 | 18.26 |
| C2 | 12.54 | 85.64 | 18.63 | 74.90 | 73.20 | 46.66 | 71.09 | 28.10 | 16.54 | 53.76 | 18.04 |
| C3 | 12.40 | 86.10 | 18.38 | 74.51 | 74.15 | 44.73 | 71.77 | 28.09 | 16.28 | 53.89 | 17.93 |
| C4 | 12.46 | 85.66 | 18.37 | 74.90 | 73.63 | 46.77 | 71.48 | 27.88 | 17.58 | 54.28 | 17.84 |
| C5 | 12.60 | 85.66 | 18.68 | 72.94 | 73.17 | 45.64 | 70.93 | 28.09 | 16.67 | 53.63 | 18.05 |

### Effect before and after residual correction

Each cell shows the 60-minute change in MAE (mg/dL) and high accuracy (percentage points) against the matching reference. Raw forecasts use A0+G2 as their reference. Corrected forecasts use P15-G5.

| Model | Known raw | Known corrected | Proxy raw | Proxy corrected |
| --- | --- | --- | --- | --- |
| C1 | +0.73 / -3.96 | +0.66 / -4.42 | +0.45 / -1.47 | +0.43 / -1.81 |
| C2 | -0.02 / +0.79 | -0.01 / +1.13 | -0.02 / +0.91 | -0.01 / +1.25 |
| C3 | -0.35 / +1.13 | -0.32 / +1.36 | -0.26 / -0.68 | -0.25 / -0.68 |
| C4 | -0.27 / +0.57 | -0.26 / +1.02 | -0.27 / +0.68 | -0.26 / +1.36 |
| C5 | +0.13 / -1.25 | +0.09 / -1.25 | +0.05 / +0.11 | +0.04 / +0.23 |

### C4 detection and transitions

| 60m mode | Low recall % | False / missed lows | High recall % | False / missed highs |
| --- | --- | --- | --- | --- |
| Known inputs | 37.65 → 37.65 | 58 / 159 → 58 / 159 | 58.10 → 60.59 | 305 / 370 → 280 / 348 |
| Deployment proxy | 38.43 → 38.43 | 76 / 157 → 76 / 157 | 51.87 → 54.36 | 277 / 425 → 250 / 403 |

Paired cohort MAE from P15-G5 to C4, in mg/dL.

| Condition | Known 60m | Proxy 60m | Known 120m | Proxy 120m |
| --- | --- | --- | --- | --- |
| Rapid rise | 39.51 → 36.92 | 55.23 → 52.63 | 61.39 → 60.62 | 150.51 → 150.13 |
| Rapid fall | 24.89 → 24.05 | 24.83 → 23.99 | 20.59 → 18.37 | 21.12 → 18.84 |
| Normal → high | 37.32 → 34.73 | 49.47 → 46.86 | 34.31 → 33.66 | 86.97 → 86.61 |
| Normal → low | 17.35 → 17.38 | 17.06 → 17.10 | 22.67 → 22.63 | 22.31 → 22.24 |

C4 preserved the 60-minute low accuracy and recall in both modes and reduced false high alerts by 25 with known inputs and 27 in the proxy. At 60 minutes, high MAE fell by 2.30 and 2.31 mg/dL, respectively. Low MAE rose by 0.02 mg/dL in each mode, and normal-to-low MAE rose by 0.03 and 0.04 mg/dL. At 120 minutes, C4 generated one extra false low in each mode and three extra known-input false highs. These are trade-offs outside the predeclared strict 60-minute detection checks.

C4 reduced 60-minute MAE in four of six patients in both modes. Equal-patient MAE fell by 0.23 mg/dL in each mode, with high accuracy up 0.82 pp with known inputs and 1.00 pp in the proxy. The largest MAE gain was 1.23 mg/dL in child#010, who contributed substantially to the pooled improvement. Two patients had no low targets at 60 minutes and are omitted from the equal-patient low accuracy and recall averages.

### Peak timing and physiological validity

Among the 979 known-input early-meal windows, C3 advanced the median modeled appearance peak from 65 to 55 minutes and reduced the CGM peak magnitude bias from −11.33 to −7.71 mg/dL after residual correction. Median predicted CGM peak delay among interior pairs remained 15 minutes. C4 improved peak MAE from 25.28 to 24.93 mg/dL (68.62 to 68.25 in the proxy), with the same median delay. C1 delayed the modeled appearance peak to 70 minutes and increased median CGM peak delay to 20 minutes. C5 also had a 20-minute median CGM peak delay. Interior-pair counts differ by model, so the timing summaries are descriptive. Proxy peak cohorts are defined retrospectively from the same events and those events were withheld from the proxy.

The depot mass ledger balanced to 2.56×10⁻¹³ g or better. C1/C5 retained deferred consumption beyond the 120-minute boundary in the mass ledger. All forecasts were finite and positive. The original bounds and observed Q1 were preserved. Negative endogenous glucose production remained at 1,222/10,881 windows (11.23%) with known inputs and 1,040/10,881 (9.56%) in the proxy. This persisted at 16,851 and 15,737 of 261,144 forecast boundaries, respectively. It is a physiological limitation shared by the frozen insulin dynamics.

## Recommendation

Advance frozen C4 to independent patient validation as the strongest balanced research candidate. Its 60-minute gains come with largely stable low detection and improved 120-minute performance, but the patient-specific gains vary and peak delay persists. Keep A0 in production. C3 is informative as a timing analysis because an earlier modeled appearance peak alone left the CGM peak delay unchanged and weakened low detection. C1 shows that more faithful consumption timing alone can worsen forecasts calibrated to announced impulses. The much larger proxy error for 120-minute rapid rises still supports investigating future-event availability separately.

## Reproduction and results

Run `python run_phase19_2.py validate` with the committed lock and the existing local research assets. To reproduce development selection, check out plan commit `d67bc94` in a separate worktree and run `python run_phase19_2.py develop` with the same assets. The research and prediction suites passed all 213 tests, including the new timing, mass, native-parity, bounds and historical-availability checks.

- [Locked settings](phase19_2/validation_lock.json), [fold scores](phase19_2/development_fold_scores.csv), [development ranking](phase19_2/development_ranking.csv) and [timing audit](phase19_2/meal_timing_audit.csv)
- [All horizons, range MAEs, accuracy, detection and per-patient results](phase19_2/validation_metrics.csv), [equal-patient summaries](phase19_2/validation_equal_patient.csv) and [paired changes](phase19_2/validation_changes.csv)
- [Cohorts and transitions](phase19_2/validation_cohorts.csv), [peak timing and magnitude](phase19_2/validation_peaks.csv), [physiology](phase19_2/validation_physiology.csv) and [delivery ledger](phase19_2/validation_delivery.csv)
- [Original guardrails](phase19_2/validation_guardrails.csv), [strict objective](phase19_2/validation_strict_objective.csv) and [validation provenance](phase19_2/validation_audit.json)
