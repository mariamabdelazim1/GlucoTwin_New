# Phase 0.5 — current GRU–Hovorka benchmark

Date: 2026-12-14

Branch: `onboarding-redesign`

Checkpoint: `0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac`

Dataset: `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`

Result label: **Current checkpoint evaluated on the available research dataset under an authorized dataset-hash override.**

## Executive result

The current fine-tuned checkpoint was successfully evaluated. The production adapter still rejects the dataset because its SHA-256 differs from the checkpoint's recorded hash; the Phase 0.5 scripts accept only this one explicitly authorized expected/actual pair. Checkpoint integrity, protected source integrity, metadata, feature order, normalization, patient splits, units, timestamps, window construction, and numerical configuration were preserved.

On 12,882 fixed test episodes from six held-out patients, the current raw GRU–Hovorka achieved known-future-input endpoint MAE of 3.08, 12.60, 15.74, and 18.85 mg/dL at 5, 30, 60, and 120 minutes. Removing post-origin bolus and carbohydrate events increased 120-minute MAE to 25.22 mg/dL and RMSE to 36.84 mg/dL. Known-input 120-minute hypoglycemia recall was 21.2%; hyperglycemia recall was 61.0%.

The 48-hour test benchmark used 156 weekly windows—26 per test patient—with no CGM correction, reset, or parameter refresh after origin. Cumulative trajectory MAE was 16.24, 17.61, 17.88, 24.24, 30.35, and 32.81 mg/dL at 2, 4, 6, 12, 24, and 48 hours.

The benchmark is ready for Phase 1 as a fixed synthetic research benchmark, with two constraints: preserve the manifest and do not use test results for model or hyperparameter selection. Validation must remain the development split. This readiness is not a claim of clinical or real-world validity.

## 1. Compatibility decision

### 1.1 Hash override

| Item | Value |
|---|---|
| Expected dataset hash | `95b201…3d1d` |
| Available dataset hash | `21e9f…4017` |
| Strict production verification | Rejected, as designed |
| Research override | Applied only to the exact pair above |
| Checkpoint hash | Exact match |
| Feature/schema/split validation | Passed for the declared benchmark |

No production check was disabled or edited. The scripts first load the model through `final_model_adapter.load_final_model`, which verifies the checkpoint and protected native source, then confirm the exact authorized mismatch pair before performing independent structural validation.

### 1.2 Schema and content evidence

The current parquet has 1,455,319 rows and 18 columns. An archived `model_ready_5min_cleaned.parquet` has the same 1,455,319 rows and 11 columns. Every value in those 11 common columns, including row order, is exactly equal to the current file. The current file adds aliases and provenance columns; the two files also use different Parquet layout/serialization and have different hashes.

This is evidence that schema additions or serialization can explain at least some hash variation. It does **not** prove that either local file is byte- or content-identical to the unavailable checkpoint-recorded dataset. The expected `95b201…3d1d` file was not recovered.

### 1.3 Validated contracts

- Required model columns are present in the exact order: `cgm_mg_dl`, `basal_rate_u_per_hour`, `bolus_u`, `carbs_g`.
- Units are CGM mg/dL, basal U/hour, bolus U/interval, and announced carbohydrate g/interval.
- Stateful long-term simulation uses `consumed_carbs_g`, matching the existing optimizer physiology contract.
- `CGM == cgm_mg_dl`, `CarbSize == carbs_g`, `Basal == basal_u`, and `TotalBolusInsulinDelivered == bolus_u` exactly.
- The basal interval amount equals rate × covered minutes / 60 to numerical precision.
- All required values are finite; therapy and carbohydrate values are nonnegative; CGM is positive.
- Patient timestamps are unique and five-minute spaced.
- The checkpoint normalization vectors are finite, positive-scale, and shape-compatible.
- The complete 17 development / 6 validation / 6 testing patient map exactly matches checkpoint metadata.
- No patient crosses splits.

One `child#003` terminal validation row covers four source minutes. The original five-minute eligibility rule was not bypassed: that row is excluded. It does not occur in the test split or any reported test episode. Therefore compatibility passed for the declared research benchmark apart from the authorized file hash, with this predeclared validation-row exclusion.

## 2. Frozen benchmark

### Forecast benchmark

- Split: testing only.
- Patients: `adolescent#008`, `adolescent#009`, `adult#001`, `adult#002`, `child#001`, `child#006`.
- Episodes: 12,882, exactly 2,147 per patient.
- Origin stride: 24 rows / two hours.
- History: 288 complete five-minute intervals plus current boundary, shape `(289,4)`.
- Forecast: 24 five-minute steps through 120 minutes.
- Seed: 42; no stochastic episode sampling.
- Test results were not used for configuration or selection.

### Long-term benchmark

- Same six test patients.
- 156 windows, exactly 26 per patient.
- Weekly origin stride.
- 24-hour GRU history and six-hour physiological replay.
- Recorded basal, bolus, and consumed carbohydrate after origin.
- Fixed parameter vector for the entire 48-hour run.
- No future CGM input, Q1 alignment, state reset, GRU refresh, or correction after origin.

Exact split assignments, episode IDs, origins, forecast timestamps, eligibility, exclusions, hashes, preprocessing, and seeds are in `benchmark_manifest.json` and the result tables.

## 3. Real-episode smoke test

The smoke test used testing patient `adolescent#008` at `2027-01-02 00:00` and passed with finite outputs. Observed tensor shapes were:

`(1,289,4) → (1,288,4) → (1,96,3,4) → (1,96,4) → (1,97,4) → GRU (1,97,64) → head input (1,128) → parameters (1,7) → forecast (1,24)`.

This closes the Phase 0 real-sample trace blocker. The complete values and inferred parameter vector are in `logs/smoke_test.json`.

## 4. Forecast evaluation

Only raw GRU–Hovorka output was evaluated. The saved residual diagnostic is disabled by its validation selection and is not part of physiological candidate scoring.

### 4.1 Scenario definitions

**Known future inputs:** recorded future basal rate, bolus, and announced carbohydrate for every forecast interval. No future CGM.

**Deployment no-new-events:** recorded scheduled basal remains available; origin-row bolus/carbohydrate is retained because it is known at origin; later bolus and carbohydrate events are zero. No announcement timestamp exists, so later meals cannot be proven known and are treated as unannounced. No future CGM.

The two scenarios use identical episodes, histories, inferred parameters, basal sequence, and targets.

### 4.2 Endpoint metrics

| Scenario | Horizon | MAE | RMSE | Bias | Median AE | P90 AE | P95 AE |
|---|---:|---:|---:|---:|---:|---:|---:|
| Known inputs | 5 min | 3.08 | 4.27 | +0.17 | 2.31 | 6.57 | 8.58 |
| Known inputs | 30 min | 12.60 | 17.15 | +0.46 | 9.73 | 26.36 | 34.20 |
| Known inputs | 60 min | 15.74 | 21.12 | -0.34 | 12.23 | 33.06 | 42.78 |
| Known inputs | 120 min | 18.85 | 24.30 | -0.54 | 15.31 | 39.21 | 48.87 |
| Deployment | 5 min | 3.08 | 4.27 | +0.17 | 2.31 | 6.57 | 8.58 |
| Deployment | 30 min | 12.43 | 16.98 | -0.23 | 9.53 | 26.11 | 33.83 |
| Deployment | 60 min | 17.56 | 25.12 | -3.72 | 12.70 | 37.63 | 51.31 |
| Deployment | 120 min | 25.22 | 36.84 | -10.70 | 17.28 | 55.99 | 79.66 |

Each endpoint row contains 12,882 observations/episodes and six patients. Patient-macro MAE equals pooled MAE because every patient contributes the same number of episodes. Known-input macro-MAE 95% patient-bootstrap intervals are 2.70–3.49, 10.44–14.89, 12.99–19.04, and 17.10–20.62 mg/dL.

### 4.3 Cumulative trajectory metrics

| Scenario | Through horizon | MAE | RMSE | Bias |
|---|---:|---:|---:|---:|
| Known inputs | 5 min | 3.08 | 4.27 | +0.17 |
| Known inputs | 30 min | 8.80 | 12.72 | +0.39 |
| Known inputs | 60 min | 11.69 | 16.64 | +0.25 |
| Known inputs | 120 min | 14.48 | 19.85 | -0.18 |
| Deployment | 5 min | 3.08 | 4.27 | +0.17 |
| Deployment | 30 min | 8.73 | 12.63 | +0.16 |
| Deployment | 60 min | 11.97 | 17.53 | -0.95 |
| Deployment | 120 min | 16.87 | 26.08 | -4.24 |

Dependence on future events is small through 30 minutes, becomes visible by 60 minutes, and is substantial by 120 minutes. At 120 minutes, deployment MAE is 6.37 mg/dL and RMSE 12.53 mg/dL worse than known-input evaluation. The negative deployment bias indicates underprediction when later insulin and meal events are omitted; because both are omitted, the net direction reflects their timing and magnitude in this synthetic cohort, not a general physiological law.

## 5. Hypoglycemia and hyperglycemia detection

### Known future inputs

| Horizon | Hypo recall | Hypo precision | Hypo F1 | Hyper recall | Hyper precision | Hyper F1 |
|---:|---:|---:|---:|---:|---:|---:|
| 5 min | 86.98% | 91.95% | 89.40% | 92.61% | 95.13% | 93.85% |
| 30 min | 48.42% | 60.48% | 53.78% | 62.25% | 70.49% | 66.11% |
| 60 min | 37.03% | 44.30% | 40.34% | 56.45% | 68.70% | 61.98% |
| 120 min | 21.19% | 23.57% | 22.32% | 61.02% | 67.68% | 64.18% |

At 120 minutes, the hypo confusion counts are TP 153, TN 11,664, FP 496, FN 569; specificity is 95.92% and false-negative rate is 78.81%. Hyper counts are TP 645, TN 11,517, FP 308, FN 412; specificity is 97.40% and false-negative rate is 38.98%.

### Deployment no-new-events

| Horizon | Hypo recall | Hypo precision | Hypo F1 | Hyper recall | Hyper precision | Hyper F1 |
|---:|---:|---:|---:|---:|---:|---:|
| 5 min | 86.98% | 91.95% | 89.40% | 92.61% | 95.13% | 93.85% |
| 30 min | 50.34% | 59.90% | 54.71% | 62.25% | 70.64% | 66.18% |
| 60 min | 37.73% | 41.13% | 39.36% | 49.88% | 71.41% | 58.73% |
| 120 min | 22.02% | 20.28% | 21.12% | 25.07% | 60.50% | 35.45% |

At 120 minutes, deployment hyperglycemia recall collapses to 25.1%. Hypoglycemia recall is similarly low in both scenarios; deployment produces more false low predictions, increasing recall slightly while reducing precision.

### Error by observed range

For known inputs at 120 minutes:

| Observed glucose | n | MAE | RMSE | Bias |
|---|---:|---:|---:|---:|
| `<54` | 163 | 34.58 | 37.88 | +34.58 |
| `54–<70` | 559 | 21.61 | 26.17 | +20.65 |
| `70–180` | 11,103 | 17.33 | 21.97 | -0.54 |
| `>180–250` | 963 | 28.97 | 36.57 | -14.26 |
| `>250` | 94 | 50.06 | 60.54 | -45.99 |

The current checkpoint still regresses extremes toward the normal range. Full five-range tables for both scenarios and all horizons are saved in `glucose_range_metrics.csv`.

## 6. Long-term open-loop evaluation

| Horizon | Endpoint MAE | Endpoint RMSE | Endpoint bias | Trajectory MAE | Trajectory RMSE | Trajectory bias |
|---:|---:|---:|---:|---:|---:|---:|
| 2 h | 21.13 | 26.31 | +11.99 | 16.24 | 20.98 | +1.25 |
| 4 h | 17.67 | 22.80 | +6.67 | 17.61 | 22.88 | +5.77 |
| 6 h | 20.52 | 24.93 | -6.69 | 17.88 | 22.89 | +3.57 |
| 12 h | 36.37 | 45.05 | -3.48 | 24.24 | 31.72 | -4.36 |
| 24 h | 32.26 | 40.92 | +1.08 | 30.35 | 39.54 | -2.85 |
| 48 h | 34.61 | 43.54 | -0.95 | 32.81 | 42.28 | -2.45 |

Endpoint rows contain 156 observations; cumulative rows contain 3,744 / 7,488 / 11,232 / 22,464 / 44,928 / 89,856 observations. All contain 156 windows and six patients.

Compared with the previous five-patient pilot's cumulative MAE of 10.69 / 14.17 / 18.56 / 29.39 / 39.93 / 44.90, the new values differ by +5.55 / +3.44 / -0.68 / -5.15 / -9.58 / -12.09 mg/dL. This is not a controlled model comparison: the pilot used five development patients and one origin each, while Phase 0.5 uses all six test patients and 26 weekly origins each. Phase 0.5 is the frozen benchmark going forward.

## 7. Current parameter distributions

| Parameter | Bounds | Min–max | Mean | Median | SD | Within-patient SD RMS | Between-patient SD |
|---|---|---|---:|---:|---:|---:|---:|
| `si1` | .0002–.02 | .001137–.006189 | .003554 | .003221 | .001284 | .000303 | .001366 |
| `si2` | .00005–.005 | .000102–.001314 | .000411 | .000269 | .000301 | .000053 | .000325 |
| `si3` | .001–.1 | .009703–.069151 | .032808 | .026954 | .015938 | .003347 | .017069 |
| `tmax_i` | 15–180 | 40.08–151.99 | 98.18 | 104.36 | 28.98 | 7.66 | 30.62 |
| `tmax_g` | 10–180 | 25.87–125.42 | 67.67 | 67.46 | 21.17 | 7.25 | 21.78 |
| `egp0` | .002–.05 | .005300–.026939 | .010092 | .008109 | .004904 | .001234 | .005199 |
| `f01` | .001–.03 | .002107–.011770 | .006012 | .004998 | .002701 | .000661 | .002868 |

No estimate was within 1% of either log-space bound. Between-patient dispersion remains much larger than within-patient dispersion.

Strong all-episode Pearson correlations persist:

| Pair | Parent historical | Current |
|---|---:|---:|
| `f01–si3` | +0.998 | +0.979 |
| `egp0–si2` | +0.986 | +0.962 |
| `f01–si2` | +0.985 | +0.956 |
| `si1–tmax_i` | -0.975 | -0.973 |

The strongest current pairs also include `f01–tmax_i=-0.989` and `si2–si3=+0.989`. Median within-patient correlations for the four reference pairs are +0.997, +0.878, +0.993, and -0.925, but ranges vary widely by patient. Strong structure is therefore present both within some patients and between patient-specific means; individual parameters should still not be interpreted as uniquely identified physiology.

## 8. Parent versus current checkpoint

The parent and current known-input comparisons are unusually well matched: the 12,882 episode identities, all horizon rows, and observed target values match exactly. Both use the available dataset content, recorded future basal/bolus/announced carbohydrates, and the same architecture/simulator contract. Only the checkpoint differs.

| Horizon | Parent MAE | Current MAE | Change | Parent RMSE | Current RMSE |
|---:|---:|---:|---:|---:|---:|
| 5 min | 3.27 | 3.08 | -0.18 | 4.51 | 4.27 |
| 30 min | 12.72 | 12.60 | -0.11 | 17.44 | 17.15 |
| 60 min | 15.98 | 15.74 | -0.24 | 21.77 | 21.12 |
| 120 min | 18.76 | 18.85 | +0.09 | 24.55 | 24.30 |

The fine-tune provides small short-horizon improvements and essentially unchanged 120-minute overall MAE. At 120 minutes, hypoglycemia recall increases only from 19.25% to 21.19%. Hyperglycemia recall increases from 51.94% to 61.02%, and high-range biases are less severe, which is consistent with the high-glucose-weighting intent. It does not solve extreme-range regression.

The deployment scenario has no parent equivalent and must not be compared to historical parent known-input metrics.

## 9. Fine-tuning provenance

Verified from the checkpoint:

- Parent checkpoint SHA `23a2bb…d553`, parent best epoch 22.
- Fine-tuning mode, maximum 15 epochs, minimum 5, patience 5, best epoch 15.
- Adam-family learning rate recorded as 0.00025, batch 2048, seed 42.
- Fixed 70 kg, five solver substeps, two-layer GRU architecture unchanged.
- `high_weight=2.0`, `recent_raw=false`.
- Selection: first-hour range-balanced MAE with guardrails; validation scope 5–60 minutes.
- Embedded patient split map exactly matches the benchmark.

The parent source verifies a full-trajectory loss combining equally weighted normalized MSE and Huber terms plus a `1e-4` nominal log-parameter prior, trained through the simulator with AdamW and gradient clipping. It has no hypoglycemia-specific weighting.

The exact fine-tuning implementation remains unavailable. A protected manifest in the sibling final-gated experiment records hashes for missing `hovorka_high_glucose/results/weighted_2x` checkpoint, summary, and training-history artifacts, and confirms the current checkpoint identity, but the source script and the other two protected artifacts were not found. Consequently the exact placement of the 2× high-glucose weight, retention of the nominal prior, layer freezing policy, and any hypo term cannot be verified. No evidence of added hypoglycemia weighting was found. The current `optimize.py` header says 1.25× while checkpoint metadata says 2×; the checkpoint metadata is used, and the conflict remains documented.

## 10. Leakage and interpretation

- Patient-level splits are exact and disjoint.
- Forecast targets start strictly after the origin; future CGM is never an input.
- Episode histories overlap because origins are two hours apart. This lowers statistical independence but does not cross patient splits.
- Known-input evaluation intentionally uses recorded future therapy and announced meals; it is retrospective planned-input replay, not deployment performance.
- The deployment scenario is conservative and artificial: without announcement timestamps it treats every later meal and bolus as unknown, while retaining scheduled basal. Real deployments may know some events.
- The dataset is synthetic UVA/Padova and the predictor is Hovorka-inspired; the benchmark measures simulator-to-simulator generalization, not clinical performance.
- Patient bootstrap intervals contain only six patient units.
- Long-term weekly windows within a patient are correlated.
- The same test split is now visible for baseline reporting. Future Phase 1 choices must be made only on development/validation data; test reruns should be confirmation-only.

## 11. Artifacts and reproducibility

The Phase 0.5 directory contains:

- `evaluation_config.json`, `benchmark_manifest.json`, `dataset_compatibility.json`, `checkpoint_metadata.json`, `fine_tuning_provenance.json`, and `environment.json`.
- Exact episode IDs, origins, forecast timestamps, exclusions, forecast/long-term predictions, parameter predictions, per-patient metrics, range metrics, event confusion matrices, scenario comparison, and parent comparison under `results/`.
- Ten requested figures under `figures/`.
- Real smoke-test and full-run logs under `logs/`.
- Re-runnable research-only scripts under `scripts/`.

Large row-level predictions, the full forecast episode list, figures, and logs are Git-ignored; compact numerical result tables are retained. Original data/checkpoint files were read only. No production source, architecture, equation, optimizer, checkpoint, dataset, or integrity check was modified.

## 12. Phase 1 readiness decision

**Ready, with conditions.** Phase 0.5 establishes a reproducible current-checkpoint benchmark on the available dataset. Phase 1 may use the frozen development/validation splits, episode construction, hashes, scenarios, and metrics. It must not tune against the reported test results, change benchmark eligibility silently, or erase the authorized-hash-override label. Any Phase 1 comparison must report both known-input and deployment no-new-events scenarios and retain the extreme-range and event-detection metrics.
