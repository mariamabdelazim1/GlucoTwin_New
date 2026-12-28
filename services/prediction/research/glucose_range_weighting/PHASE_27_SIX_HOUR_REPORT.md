# Frozen A0 and R6 — Six-hour deployment-proxy forecast

The original Phase 27 held-basal input protocol was extended from 24 to 72 five-minute steps on the same six previously exposed Padova testing patients. From 12,882 original 120-minute origins, 12 lack a complete six-hour CGM target and are excluded before scoring. Eligible counts are adolescent#008: 2,145, adolescent#009: 2,145, adult#001: 2,145, adult#002: 2,145, child#001: 2,145, child#006: 2,145. 0 additional shared exclusions arise from nonfinite forecasts. All reported MAEs and threshold accuracies use the same 12,870 complete windows at every horizon and for every seed. No model was retrained or tuned.

A single GRU parameter estimate per model and forecast origin is reused for the original-horizon verification and six-hour continuation, using the frozen A0 encoder or the frozen Phase 21 F5 seed-specific encoder plus C4 timing personalization and S3 hidden-state initialization. The seven parameters then remain fixed for all 360 minutes. The proxy retains only events already known at the origin; all subsequent meal and bolus inputs are zero and basal is held at its origin value. There are no observed CGM corrections after initialization. The 5–120 minute R6 prediction readout is exactly the original Phase 27 G5/R6 corrected prefix. Minutes 125–360 are the uncorrected continuous physiological rollout from the same origin state. Postprocessing never alters the solver states, and no learned offsets are extrapolated. The R6 velocity envelope is zero at 120 minutes; a residual G5 correction can remain at the boundary, so the readout may have a small handoff seam. The physiological trajectory remains continuous.

## Endpoint MAE

| Horizon | A0 MAE (mg/dL) | R6 MAE ± SD (mg/dL) | MAE reduction (mg/dL) | Improvement |
|---|---:|---:|---:|---:|
| 5 min | 3.084 | 2.604 ± 0.019 | 0.480 | 15.563% |
| 30 min | 12.423 | 11.471 ± 0.006 | 0.953 | 7.669% |
| 60 min | 17.559 | 16.758 ± 0.027 | 0.801 | 4.561% |
| 90 min | 21.696 | 21.428 ± 0.043 | 0.268 | 1.235% |
| 120 min | 25.209 | 25.265 ± 0.036 | -0.056 | -0.221% |
| 180 min | 32.752 | 33.119 ± 0.398 | -0.367 | -1.121% |
| 240 min | 35.292 | 35.553 ± 0.646 | -0.261 | -0.741% |
| 300 min | 40.053 | 40.238 ± 0.806 | -0.185 | -0.463% |
| 360 min | 40.753 | 40.729 ± 0.837 | 0.024 | 0.059% |

All endpoint errors use the individual future boundary. R6 averages the three per-seed metrics (42, 123 and 2026), with sample SD. Reductions and percent improvements use unrounded values.

## Accuracy by horizon

The original strict absolute-error thresholds are <22 mg/dL for low (<70) and normal (70–180), and <30 mg/dL for high (>180). Accuracy is computed per range at the specified endpoint, using actual glucose for range membership solely in evaluation. Percentages below are seed means in low / normal / high / overall order.

| Horizon | A0 low / normal / high / overall | R6 low / normal / high / overall |
|---|---:|---:|
| 5 min | 99.86% / 99.94% / 99.91% / 99.93% | 99.82% / 99.93% / 99.91% / 99.92% |
| 30 min | 90.91% / 87.73% / 69.59% / 86.38% | 93.39% / 89.28% / 79.94% / 88.73% |
| 60 min | 71.11% / 76.87% / 53.21% / 74.31% | 74.80% / 77.46% / 62.25% / 75.87% |
| 90 min | 58.86% / 71.03% / 38.42% / 67.33% | 62.99% / 70.65% / 44.93% / 67.85% |
| 120 min | 49.03% / 64.97% / 21.69% / 60.53% | 50.83% / 63.34% / 23.93% / 59.40% |
| 180 min | 56.66% / 52.86% / 2.22% / 48.28% | 63.02% / 51.64% / 2.00% / 47.58% |
| 240 min | 48.40% / 46.06% / 1.23% / 42.51% | 60.98% / 45.34% / 0.85% / 42.56% |
| 300 min | 53.31% / 40.03% / 1.31% / 37.10% | 61.98% / 40.32% / 0.79% / 37.78% |
| 360 min | 56.61% / 36.36% / 2.46% / 34.71% | 65.23% / 37.20% / 1.01% / 35.79% |

## Full trajectory metrics

The full trajectory scores every one of the 72 targets across all selected windows. It is separate from 360-minute endpoint MAE.

| Model | Trajectory MAE (mg/dL) | Low accuracy | Normal accuracy | High accuracy | Overall accuracy |
|---|---:|---:|---:|---:|---:|
| A0 | 29.315 ± 0.000 | 59.78% | 57.49% | 20.20% | 54.35% |
| P24-R6 | 29.291 ± 0.391 | 66.66% | 57.41% | 22.33% | 54.86% |

## Per-patient six-hour performance

| Patient | A0 360-minute MAE | R6 360-minute MAE ± SD | A0 trajectory MAE | R6 trajectory MAE ± SD |
|---|---:|---:|---:|---:|
| adolescent#008 | 49.538 | 50.144 ± 1.145 | 35.828 | 36.389 ± 0.466 |
| adolescent#009 | 44.745 | 44.465 ± 0.593 | 29.553 | 29.674 ± 0.168 |
| adult#001 | 46.666 | 44.448 ± 1.957 | 29.812 | 28.657 ± 1.009 |
| adult#002 | 26.652 | 24.746 ± 0.836 | 18.168 | 17.089 ± 0.473 |
| child#001 | 33.036 | 35.072 ± 1.080 | 29.798 | 30.566 ± 0.522 |
| child#006 | 43.879 | 45.497 ± 0.155 | 32.733 | 33.374 ± 0.085 |

## Verification and exclusions

The original five endpoint MAEs were independently replayed on the full archived cohort for both models, all seeds and every patient. The maximum absolute difference from the prior saved endpoint MAE is 3.5527137e-15 mg/dL. Both six-hour paths retain the corresponding original short-horizon predictions exactly. The following comparison isolates the change due to requiring a six-hour target.

| Horizon | Original A0 | Extended-cohort A0 | Original R6 | Extended-cohort R6 |
|---|---:|---:|---:|---:|
| 5 min | 3.085 | 3.084 | 2.605 | 2.604 |
| 30 min | 12.429 | 12.423 | 11.474 | 11.471 |
| 60 min | 17.562 | 17.559 | 16.757 | 16.758 |
| 90 min | 21.708 | 21.696 | 21.434 | 21.428 |
| 120 min | 25.216 | 25.209 | 25.269 | 25.265 |

## Numerical stability

The following counts are per seed over the entire six-hour eligible cohort before any numerical exclusion. Negative endogenous glucose production (EGP; X3 > 1) is reported separately from finite/nonpositive glucose and invalid physical state. Finite nonpositive predictions, if any, are evaluated as emitted and flagged.

| Model | Seed | Nonfinite windows | Nonpositive glucose windows | Invalid state windows | Negative EGP windows | Negative EGP steps |
|---|---:|---:|---:|---:|---:|---:|
| P24-R6 | 42 | 0 | 0 | 0 | 802 | 1.41% |
| A0 | 42 | 0 | 0 | 0 | 1316 | 2.83% |
| P24-R6 | 123 | 0 | 0 | 0 | 811 | 1.47% |
| A0 | 123 | 0 | 0 | 0 | 1316 | 2.83% |
| P24-R6 | 2026 | 0 | 0 | 0 | 911 | 1.67% |
| A0 | 2026 | 0 | 0 | 0 | 1316 | 2.83% |

## Interpretation

Both models deteriorate substantially beyond the original training horizon. From 120 to 360 minutes, A0 endpoint MAE increases by 15.543 mg/dL (61.7%) and R6 by 15.464 mg/dL (61.2%). R6 improves short horizons through 90 minutes, but the relative advantage is negligible at six hours. High-range endpoint threshold accuracy falls below 3% for both models. Future meals and insulin events remain unknown over the entire six-hour interval. Forecasting beyond the original two-hour training horizon is extrapolative and the exploratory retest cannot establish clinical forecasting reliability. The difference in error reflects physiology, parameter estimation and unobserved future events together; it does not identify individual causal effects.

The original research-only dataset mismatch remains disclosed (expected `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`, actual `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`). Production model, integrity checks and dose optimizers remain unchanged.

## Files

Run `python phase27_six_hour.py` in the existing research environment. [Endpoint MAE](phase27/six_hour_endpoint_mae.csv) · [All 72 MAE steps](phase27/six_hour_mae_by_step.csv) · [MAE graph](phase27/six_hour_mae.png) · [Per-patient/seed metrics](phase27/six_hour_metrics_by_seed_patient.csv) · [Mean/SD](phase27/six_hour_metrics_mean_sd.csv) · [Full trajectory metrics](phase27/six_hour_trajectory_metrics_by_seed.csv) · [Numerical stability](phase27/six_hour_numerical_stability.csv) · [Exclusions](phase27/six_hour_exclusions.csv) · [Short-horizon verification](phase27/six_hour_shorter_horizon_reproduction.csv) · [Audit](phase27/six_hour_audit.json).

All 31 relevant automated tests passed, including exact origin-control continuation, endpoint indexing, matched target availability and unchanged raw physiological tail.
