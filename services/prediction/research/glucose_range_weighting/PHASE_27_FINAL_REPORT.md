# Phase 27 — Final frozen model evaluation and selection

## Final recommendation

**S3 is the recommended final research model for the graduation project under the precommitted multi-horizon accuracy, alert and physiological eligibility criteria.** R6 achieves the highest numerical composite score and lowest 60-minute and full-trajectory MAE across both cohorts and both forecast modes. However, R6 and F5+S3 miss one original 120-minute known-input testing guardrail, and the incremental R6 false-low rate increases versus its frozen F5+S3 parent. S3 has the highest composite score among models satisfying every eligibility comparison. It also achieves the strongest tested 60-minute low-glucose accuracy across both forecast modes. The production A0 checkpoint remains unchanged. This is the final exploratory research comparison; no model is integrated into production.

## Frozen configurations and provenance

The original research progression established C4 gastric-appearance personalization, S3 hidden-state EKF and H2 horizon blending in Phases 19–20. Phase 21 added pretrained IOB/COB features in F4 and an EGP penalty in F5; F5+S3 provided meaningful physiological improvement on validation. Phase 22's adaptive model selector, Phase 25's circadian correction and Phase 26's confidence attenuation did not yield sufficient point-forecast gains to supplant the frozen references. Phase 24's R6 confidence-gated rapid-change correction provided a small additional validation improvement. The present comparison includes the seven requested frozen source paths, with no new tuning or training.

| Model | Frozen configuration |
| --- | --- |
| A0 | Original GRU–Hovorka production reference |
| C4 | A0 with locked carbohydrate-appearance personalization and Phase 15 prediction correction |
| S3 | C4 with frozen Q2/gut-state constrained EKF |
| H2 | Original S3/C4/A0 smooth linear trajectory blend preserving endpoints at 30/60/120 minutes |
| F4+S3 | Frozen pretrained A0 fine-tuning with IOB/COB features, transferred C4 and S3 |
| F5+S3 | F4 feature recipe plus the Phase 21 negative-EGP penalty, transferred C4 and S3 |
| P24-R6 (R6) | Exact frozen Phase 24 confidence-gated velocity adjustment on F5+S3 |

The pre-existing F4/F5 checkpoints for seeds 42, 123 and 2026 were verified by SHA-256 against the Phase 21 lock. A0, C4, S3 and H2 are deterministic; their identical values are replicated in each matched seed comparison. For F4/F5, the locked gastric multiplier and Phase 15 residual increments were transferred exactly as in Phase 21. R6 uses only original causal historical indicators and the frozen F5+S3 deployment-proxy path; its 120-minute endpoints are exactly those of F5+S3 in both modes. H2's 120-minute endpoints exactly equal original A0. The physiological parameter bounds, repeated Q1 alignment and original simulator equations are unchanged.

### Population and historical exposure

Validation uses the original six patients and 10,881 windows. Testing uses the original six reserved Padova patients and 12,882 windows (2,147 per patient). The explicit existing testing adapter verified each test timestamp, patient, source history, known-input and deployment-proxy controls and target/window digest against the previously committed identities. It assigned the verified testing-only data an internal validation evaluation role for the frozen historical calibration code, and saved all outcomes with the true testing label. No development or other dataset rows enter this testing role.

The testing cohort was previously evaluated in the earlier exploratory Padova phases, including Phases 10.5, 15.5, 19.6 and 20. H2's horizon choices reflect earlier testing outcomes. F4+S3, F5+S3 and R6 are frozen from later validation-only phases; this evaluates their transfer to the previously exposed cohort. Pretrained A0/F4/F5 have prior development training exposure, and validation was repeatedly used for research decisions. The final retest and any combined-cohort model recommendation are therefore **exploratory**. No new independent clinical or simulation-patient validation is established.

Only the original `model_ready_5min.parquet` was used. Its SHA-256 `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017` differs from A0's expected `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`. The exact previously authorized research-only hash override was preserved; production integrity checks remain unchanged. The exact original A0 fine-tuning source and checkpoint-matching dataset are unavailable, as disclosed in Phase 21. The short pretrained F4/F5 objective was reconstructed. Known-input mode is a diagnostic scenario with realized future therapy disclosed. Deployment proxy retains only origin-known meals/boluses and origin-held basal. Both historical personalization and residual feedback use completed causal history.

## Precommitted selection protocol

The evaluation and selection plan was committed at `288c8fe` before evaluating either cohort. Its selection rules were fixed before testing. Validation was reproduced and its scores, digests and selection outputs committed at `90cf42d` before the explicit testing adapter opened the test patients. The locally generated testing-access audit records 1 evaluation attempt(s) under these locks. No thresholds, checkpoint weights, selection coefficients or correction settings were changed after test access.

The overall research score weights 30/60/120-minute outcomes 0.20/0.60/0.20, and at each horizon combines 65% balanced threshold accuracy (equal weight low/normal/high), 20% overall threshold accuracy and 15% mean low/high detection F1. It is scaled to 0–100. The final comparison gives validation and testing equal weight, and each scenario and seed equal weight. This explicitly prioritizes the 60-minute range-accuracy objective while considering the other two horizons and detection precision/recall. Score is a prespecified research ranking, not an established clinical performance metric. Horizon/range accuracy and MAE winners are also reported independently, with ties retained.

Recommendation eligibility requires all original acceptance and low-detection recovery guardrails against A0 and archived A1 for every seed, mode and cohort, no invalid source state windows, and negative-EGP window-rate increase ≤0.75 percentage points vs A0 (the existing Phase 19.5 screening margin). A0 is the baseline fallback and is exempt from comparative improvement checks. The additional locked R6 complexity rule requires improvement in the combined score over F5+S3, preservation of mean 60-minute low/normal/high/overall accuracy and recall, MAE and both false-positive rates. If R6 fails, the highest remaining eligible model is recommended. The stricter earlier per-seed no-worsening objectives are reported separately. All comparisons use all original windows; no prediction is excluded.

## Baseline reproduction

The validation results for all seven frozen paths reproduced Phase 24 and the exact compatible cached forecasts. Testing A0/C4/S3/H2 reproduce the Phase 20 archive, A0/C4/S3 reproduce Phase 19.6, and A0 reproduces Phase 15.5 and Phase 10.5. Pooled and patient-level endpoint and trajectory counts/metrics matched within the previously used numeric tolerance. The largest absolute archived testing metric difference was 7.63e−6. At the priority known-input 60-minute testing horizon, A0 reproduces the historical 15.74 mg/dL MAE, 77.12% overall accuracy and 62.04% high accuracy. No adjustment was made to force reference agreement.

## Final point-forecast metrics

Accuracy uses absolute error strictly below 22 mg/dL for actual glucose <70 or 70–180, and strictly below 30 mg/dL for actual glucose >180. MAE is mg/dL. Values are mean ± sample SD across the three matched seeds when variable. All per-seed and per-patient range metrics are saved in the CSVs. MAE range and accuracy range columns list low / normal / high in order. Overall accuracy and overall MAE have their own columns. The percentage-point deltas are vs matched A0 and follow low / normal / high / overall order.

### Validation — original 10,881 windows

#### Known inputs, 30 minutes

| Model | MAE | L / N / H MAE | Overall % | L / N / H % | Δ L / N / H / all (pp) |
| --- | --- | --- | --- | --- | --- |
| A0 | 13.78 | 15.24 / 12.19 / 33.76 | 82.94 | 75.47 / 84.97 / 59.48 | — |
| C4 | 12.44 | 12.51 / 11.41 / 25.65 | 85.79 | 86.04 / 87.26 / 66.80 | +10.57 / +2.29 / +7.32 / +2.85 |
| S3 | 12.30 | 12.13 / 11.30 / 25.25 | 86.19 | 86.79 / 87.65 / 67.19 | +11.32 / +2.68 / +7.71 / +3.24 |
| H2 | 12.30 | 12.13 / 11.30 / 25.25 | 86.19 | 86.79 / 87.65 / 67.19 | +11.32 / +2.68 / +7.71 / +3.24 |
| F4+S3 | 12.24 ± 0.06 | 12.16 / 11.32 / 24.20 | 86.17 ± 0.11 | 86.42 / 87.50 / 68.93 | +10.94 / +2.53 / +9.46 / +3.23 |
| F5+S3 | 12.25 ± 0.05 | 12.16 / 11.34 / 24.12 | 86.16 ± 0.09 | 86.42 / 87.50 / 68.89 | +10.94 / +2.53 / +9.41 / +3.22 |
| P24-R6 | 12.15 ± 0.05 | 12.05 / 11.24 / 23.84 | 86.36 ± 0.06 | 86.42 / 87.67 / 69.50 | +10.94 / +2.70 / +10.02 / +3.42 |

#### Known inputs, 60 minutes

| Model | MAE | L / N / H MAE | Overall % | L / N / H % | Δ L / N / H / all (pp) |
| --- | --- | --- | --- | --- | --- |
| A0 | 17.86 | 19.99 / 15.37 / 44.73 | 72.53 | 62.35 / 75.15 / 46.55 | — |
| C4 | 16.15 | 16.61 / 14.63 / 32.78 | 75.37 | 73.33 / 77.36 / 54.02 | +10.98 / +2.21 / +7.47 / +2.84 |
| S3 | 16.04 | 16.13 / 14.53 / 32.71 | 75.79 | 74.51 / 77.73 / 54.81 | +12.16 / +2.58 / +8.27 / +3.26 |
| H2 | 16.15 | 16.61 / 14.63 / 32.78 | 75.37 | 73.33 / 77.36 / 54.02 | +10.98 / +2.21 / +7.47 / +2.84 |
| F4+S3 | 15.98 ± 0.12 | 16.09 / 14.59 / 31.29 | 75.76 ± 0.26 | 75.16 / 77.56 / 56.06 | +12.81 / +2.41 / +9.51 / +3.23 |
| F5+S3 | 15.98 ± 0.10 | 16.09 / 14.60 / 31.16 | 75.74 ± 0.24 | 74.90 / 77.54 / 56.21 | +12.55 / +2.38 / +9.66 / +3.21 |
| P24-R6 | 15.90 ± 0.10 | 15.87 / 14.54 / 30.99 | 75.92 ± 0.25 | 76.08 / 77.68 / 56.44 | +13.73 / +2.53 / +9.89 / +3.39 |

#### Known inputs, 120 minutes

| Model | MAE | L / N / H MAE | Overall % | L / N / H % | Δ L / N / H / all (pp) |
| --- | --- | --- | --- | --- | --- |
| A0 | 22.80 | 29.40 / 20.84 / 45.61 | 59.01 | 44.32 / 60.87 / 40.23 | — |
| C4 | 21.40 | 24.57 / 20.27 / 34.81 | 62.31 | 60.23 / 63.05 / 53.52 | +15.91 / +2.18 / +13.28 / +3.30 |
| S3 | 21.33 | 24.09 / 20.20 / 34.84 | 62.49 | 60.98 / 63.22 / 53.52 | +16.67 / +2.36 / +13.28 / +3.47 |
| H2 | 22.80 | 29.40 / 20.84 / 45.61 | 59.01 | 44.32 / 60.87 / 40.23 | +0.00 / +0.00 / +0.00 / +0.00 |
| F4+S3 | 21.38 ± 0.07 | 23.79 / 20.35 / 33.73 | 62.70 ± 0.35 | 62.25 / 63.21 / 56.29 | +17.93 / +2.34 / +16.06 / +3.69 |
| F5+S3 | 21.29 ± 0.05 | 23.83 / 20.28 / 33.46 | 62.90 ± 0.27 | 62.12 / 63.42 / 56.47 | +17.80 / +2.56 / +16.23 / +3.89 |
| P24-R6 | 21.29 ± 0.05 | 23.83 / 20.28 / 33.46 | 62.90 ± 0.27 | 62.12 / 63.42 / 56.47 | +17.80 / +2.56 / +16.23 / +3.89 |

#### Deployment proxy, 30 minutes

| Model | MAE | L / N / H MAE | Overall % | L / N / H % | Δ L / N / H / all (pp) |
| --- | --- | --- | --- | --- | --- |
| A0 | 13.84 | 14.84 / 12.26 / 33.78 | 82.84 | 76.23 / 84.84 / 59.35 | — |
| C4 | 12.46 | 12.05 / 11.44 / 25.68 | 85.66 | 86.04 / 87.13 / 66.67 | +9.81 / +2.28 / +7.32 / +2.82 |
| S3 | 12.33 | 11.68 / 11.34 / 25.27 | 86.08 | 87.17 / 87.52 / 67.06 | +10.94 / +2.68 / +7.71 / +3.23 |
| H2 | 12.33 | 11.68 / 11.34 / 25.27 | 86.08 | 87.17 / 87.52 / 67.06 | +10.94 / +2.68 / +7.71 / +3.23 |
| F4+S3 | 12.26 ± 0.04 | 11.71 / 11.35 / 24.22 | 86.05 ± 0.09 | 86.79 / 87.37 / 68.80 | +10.57 / +2.52 / +9.46 / +3.21 |
| F5+S3 | 12.27 ± 0.04 | 11.71 / 11.36 / 24.14 | 86.06 ± 0.09 | 86.79 / 87.39 / 68.76 | +10.57 / +2.54 / +9.41 / +3.22 |
| P24-R6 | 12.17 ± 0.04 | 11.60 / 11.27 / 23.87 | 86.25 ± 0.07 | 86.79 / 87.55 / 69.37 | +10.57 / +2.71 / +10.02 / +3.41 |

#### Deployment proxy, 60 minutes

| Model | MAE | L / N / H MAE | Overall % | L / N / H % | Δ L / N / H / all (pp) |
| --- | --- | --- | --- | --- | --- |
| A0 | 19.97 | 19.50 / 16.97 / 53.23 | 68.86 | 63.14 / 71.50 / 41.45 | — |
| C4 | 18.37 | 16.02 / 16.20 / 42.98 | 71.48 | 74.90 / 73.63 / 46.77 | +11.76 / +2.13 / +5.32 / +2.62 |
| S3 | 18.28 | 15.55 / 16.12 / 42.91 | 71.90 | 76.08 / 74.00 / 47.45 | +12.94 / +2.50 / +6.00 / +3.03 |
| H2 | 18.37 | 16.02 / 16.20 / 42.98 | 71.48 | 74.90 / 73.63 / 46.77 | +11.76 / +2.13 / +5.32 / +2.62 |
| F4+S3 | 18.20 ± 0.08 | 15.51 / 16.16 / 41.55 | 71.88 ± 0.21 | 76.73 / 73.84 / 48.89 | +13.59 / +2.34 / +7.44 / +3.02 |
| F5+S3 | 18.19 ± 0.06 | 15.50 / 16.16 / 41.41 | 71.90 ± 0.20 | 76.47 / 73.84 / 49.11 | +13.33 / +2.35 / +7.66 / +3.04 |
| P24-R6 | 18.12 ± 0.06 | 15.29 / 16.10 / 41.24 | 72.09 ± 0.20 | 77.65 / 74.00 / 49.38 | +14.51 / +2.50 / +7.93 / +3.22 |

#### Deployment proxy, 120 minutes

| Model | MAE | L / N / H MAE | Overall % | L / N / H % | Δ L / N / H / all (pp) |
| --- | --- | --- | --- | --- | --- |
| A0 | 29.21 | 28.56 / 24.28 / 92.57 | 50.87 | 44.32 / 53.98 / 13.28 | — |
| C4 | 27.88 | 23.63 / 23.26 / 88.55 | 54.28 | 60.98 / 56.96 / 17.58 | +16.67 / +2.99 / +4.30 / +3.41 |
| S3 | 27.86 | 23.15 / 23.25 / 88.71 | 54.29 | 61.74 / 56.94 / 17.71 | +17.42 / +2.96 / +4.43 / +3.42 |
| H2 | 29.21 | 28.56 / 24.28 / 92.57 | 50.87 | 44.32 / 53.98 / 13.28 | +0.00 / +0.00 / +0.00 / +0.00 |
| F4+S3 | 27.83 ± 0.24 | 22.88 / 23.27 / 88.05 | 54.47 ± 0.72 | 63.01 / 57.05 / 18.45 | +18.69 / +3.08 / +5.16 / +3.60 |
| F5+S3 | 27.71 ± 0.20 | 22.93 / 23.13 / 88.02 | 54.83 ± 0.61 | 62.88 / 57.44 / 18.53 | +18.56 / +3.47 / +5.25 / +3.96 |
| P24-R6 | 27.71 ± 0.20 | 22.93 / 23.13 / 88.02 | 54.83 ± 0.61 | 62.88 / 57.44 / 18.53 | +18.56 / +3.47 / +5.25 / +3.96 |

### Testing — original 12,882 windows

#### Known inputs, 30 minutes

| Model | MAE | L / N / H MAE | Overall % | L / N / H % | Δ L / N / H / all (pp) |
| --- | --- | --- | --- | --- | --- |
| A0 | 12.60 | 11.72 / 11.51 / 24.39 | 85.99 | 89.55 / 87.37 / 69.52 | — |
| C4 | 11.80 | 10.71 / 11.09 / 19.74 | 87.49 | 91.33 / 88.17 / 77.99 | +1.79 / +0.80 / +8.47 / +1.51 |
| S3 | 11.75 | 10.52 / 11.06 / 19.66 | 87.75 | 91.88 / 88.43 / 78.08 | +2.34 / +1.06 / +8.56 / +1.76 |
| H2 | 11.75 | 10.52 / 11.06 / 19.66 | 87.75 | 91.88 / 88.43 / 78.08 | +2.34 / +1.06 / +8.56 / +1.76 |
| F4+S3 | 11.74 ± 0.03 | 10.63 / 11.07 / 19.24 | 87.81 ± 0.08 | 91.52 / 88.41 / 79.19 | +1.97 / +1.04 / +9.67 / +1.82 |
| F5+S3 | 11.74 ± 0.02 | 10.65 / 11.08 / 19.21 | 87.81 ± 0.11 | 91.56 / 88.38 / 79.44 | +2.02 / +1.01 / +9.91 / +1.82 |
| P24-R6 | 11.65 ± 0.02 | 10.58 / 11.00 / 18.95 | 88.19 ± 0.12 | 91.93 / 88.76 / 79.86 | +2.38 / +1.39 / +10.34 / +2.20 |

#### Known inputs, 60 minutes

| Model | MAE | L / N / H MAE | Overall % | L / N / H % | Δ L / N / H / all (pp) |
| --- | --- | --- | --- | --- | --- |
| A0 | 15.74 | 16.97 / 14.13 / 29.49 | 77.12 | 69.71 / 79.27 / 62.04 | — |
| C4 | 15.00 | 15.97 / 14.07 / 22.84 | 78.65 | 74.47 / 79.71 / 71.57 | +4.77 / +0.44 / +9.53 / +1.54 |
| S3 | 15.00 | 15.75 / 14.06 / 23.02 | 78.70 | 75.04 / 79.78 / 71.08 | +5.33 / +0.51 / +9.04 / +1.58 |
| H2 | 15.00 | 15.97 / 14.07 / 22.84 | 78.65 | 74.47 / 79.71 / 71.57 | +4.77 / +0.44 / +9.53 / +1.54 |
| F4+S3 | 14.94 ± 0.08 | 16.08 / 14.06 / 22.23 | 78.77 ± 0.33 | 73.40 / 79.81 / 72.61 | +3.69 / +0.53 / +10.57 / +1.66 |
| F5+S3 | 14.94 ± 0.06 | 16.12 / 14.06 / 22.15 | 78.64 ± 0.29 | 73.17 / 79.67 / 72.58 | +3.46 / +0.39 / +10.55 / +1.52 |
| P24-R6 | 14.88 ± 0.06 | 15.94 / 14.01 / 22.08 | 78.78 ± 0.24 | 73.59 / 79.82 / 72.50 | +3.88 / +0.55 / +10.46 / +1.67 |

#### Known inputs, 120 minutes

| Model | MAE | L / N / H MAE | Overall % | L / N / H % | Δ L / N / H / all (pp) |
| --- | --- | --- | --- | --- | --- |
| A0 | 18.85 | 24.54 / 17.33 / 30.85 | 67.54 | 47.65 / 69.84 / 57.05 | — |
| C4 | 19.19 | 23.47 / 18.18 / 26.79 | 65.85 | 50.83 / 66.94 / 64.71 | +3.19 / -2.90 / +7.66 / -1.69 |
| S3 | 19.09 | 23.48 / 18.08 / 26.71 | 66.13 | 51.11 / 67.23 / 64.90 | +3.46 / -2.61 / +7.85 / -1.41 |
| H2 | 18.85 | 24.54 / 17.33 / 30.85 | 67.54 | 47.65 / 69.84 / 57.05 | +0.00 / +0.00 / +0.00 / +0.00 |
| F4+S3 | 19.12 ± 0.20 | 23.70 / 18.13 / 26.40 | 66.01 ± 0.68 | 49.63 / 67.16 / 65.12 | +1.99 / -2.68 / +8.07 / -1.53 |
| F5+S3 | 19.10 ± 0.17 | 23.63 / 18.12 / 26.31 | 65.99 ± 0.55 | 49.31 / 67.12 / 65.44 | +1.66 / -2.71 / +8.39 / -1.56 |
| P24-R6 | 19.10 ± 0.17 | 23.63 / 18.12 / 26.31 | 65.99 ± 0.55 | 49.31 / 67.12 / 65.44 | +1.66 / -2.71 / +8.39 / -1.56 |

#### Deployment proxy, 30 minutes

| Model | MAE | L / N / H MAE | Overall % | L / N / H % | Δ L / N / H / all (pp) |
| --- | --- | --- | --- | --- | --- |
| A0 | 12.43 | 11.13 / 11.34 / 24.39 | 86.36 | 90.78 / 87.72 / 69.52 | — |
| C4 | 11.63 | 10.09 / 10.94 / 19.74 | 88.03 | 92.85 / 88.70 / 77.99 | +2.06 / +0.98 / +8.47 / +1.67 |
| S3 | 11.59 | 9.91 / 10.91 / 19.66 | 88.26 | 93.26 / 88.93 / 78.08 | +2.48 / +1.21 / +8.56 / +1.90 |
| H2 | 11.59 | 9.91 / 10.91 / 19.66 | 88.26 | 93.26 / 88.93 / 78.08 | +2.48 / +1.21 / +8.56 / +1.90 |
| F4+S3 | 11.56 ± 0.01 | 10.02 / 10.91 / 19.24 | 88.35 ± 0.06 | 92.89 / 88.95 / 79.19 | +2.11 / +1.23 / +9.67 / +1.99 |
| F5+S3 | 11.56 ± 0.01 | 10.06 / 10.91 / 19.21 | 88.34 ± 0.09 | 92.89 / 88.91 / 79.44 | +2.11 / +1.19 / +9.91 / +1.98 |
| P24-R6 | 11.47 ± 0.01 | 9.98 / 10.84 / 18.95 | 88.72 ± 0.08 | 93.26 / 89.29 / 79.86 | +2.48 / +1.56 / +10.34 / +2.35 |

#### Deployment proxy, 60 minutes

| Model | MAE | L / N / H MAE | Overall % | L / N / H % | Δ L / N / H / all (pp) |
| --- | --- | --- | --- | --- | --- |
| A0 | 17.56 | 16.65 / 15.26 / 38.79 | 74.31 | 71.11 / 76.86 / 53.16 | — |
| C4 | 16.89 | 15.63 / 15.20 / 32.77 | 75.69 | 76.02 / 77.26 / 61.30 | +4.91 / +0.40 / +8.13 / +1.38 |
| S3 | 16.91 | 15.41 / 15.22 / 32.95 | 75.69 | 76.44 / 77.28 / 60.97 | +5.33 / +0.42 / +7.81 / +1.39 |
| H2 | 16.89 | 15.63 / 15.20 / 32.77 | 75.69 | 76.02 / 77.26 / 61.30 | +4.91 / +0.40 / +8.13 / +1.38 |
| F4+S3 | 16.82 ± 0.04 | 15.74 / 15.18 / 32.17 | 75.83 ± 0.19 | 74.66 / 77.40 / 62.37 | +3.55 / +0.54 / +9.20 / +1.53 |
| F5+S3 | 16.81 ± 0.03 | 15.78 / 15.18 / 32.09 | 75.72 ± 0.16 | 74.38 / 77.29 / 62.34 | +3.27 / +0.43 / +9.18 / +1.42 |
| P24-R6 | 16.76 ± 0.03 | 15.60 / 15.14 / 32.01 | 75.88 ± 0.12 | 74.80 / 77.46 / 62.28 | +3.69 / +0.60 / +9.12 / +1.57 |

#### Deployment proxy, 120 minutes

| Model | MAE | L / N / H MAE | Overall % | L / N / H % | Δ L / N / H / all (pp) |
| --- | --- | --- | --- | --- | --- |
| A0 | 25.22 | 24.08 / 20.28 / 77.82 | 60.53 | 49.03 / 64.98 / 21.67 | — |
| C4 | 25.40 | 22.87 / 20.78 / 75.63 | 59.25 | 52.77 / 63.02 / 24.03 | +3.74 / -1.96 / +2.37 / -1.29 |
| S3 | 25.36 | 22.88 / 20.73 / 75.68 | 59.46 | 52.77 / 63.24 / 24.22 | +3.74 / -1.74 / +2.55 / -1.08 |
| H2 | 25.22 | 24.08 / 20.28 / 77.82 | 60.53 | 49.03 / 64.98 / 21.67 | +0.00 / +0.00 / +0.00 / +0.00 |
| F4+S3 | 25.29 ± 0.06 | 23.08 / 20.62 / 75.76 | 59.39 ± 0.26 | 51.15 / 63.29 / 24.03 | +2.12 / -1.69 / +2.37 / -1.14 |
| F5+S3 | 25.27 ± 0.04 | 23.02 / 20.59 / 75.91 | 59.42 ± 0.16 | 50.83 / 63.36 / 23.90 | +1.80 / -1.62 / +2.24 / -1.12 |
| P24-R6 | 25.27 ± 0.04 | 23.02 / 20.59 / 75.91 | 59.42 ± 0.16 | 50.83 / 63.36 / 23.90 | +1.80 / -1.62 / +2.24 / -1.12 |

## Detection performance

Point alerts use strict <70 and >180 thresholds. Recall and precision are by actual range and alert calls, respectively. False alarms and missed readings are counts, averaged across three seeds for variable models. These are prediction detection metrics, separate from threshold-error accuracy.

### Validation · Known inputs · 30 minutes

| Model | Low recall / precision % | False / missed low | High recall / precision % | False / missed high |
| --- | --- | --- | --- | --- |
| A0 | 38.87 / 70.07 | 44.0 / 162.0 | 55.56 / 62.78 | 252.0 / 340.0 |
| C4 | 50.19 / 65.52 | 70.0 / 132.0 | 63.14 / 68.41 | 223.0 / 282.0 |
| S3 | 52.45 / 65.88 | 72.0 / 126.0 | 63.79 / 68.35 | 226.0 / 277.0 |
| H2 | 52.45 / 65.88 | 72.0 / 126.0 | 63.79 / 68.35 | 226.0 / 277.0 |
| F4+S3 | 52.58 / 66.46 | 70.3 / 125.7 | 65.80 / 67.63 | 241.3 / 261.7 |
| F5+S3 | 52.96 / 66.40 | 71.0 / 124.7 | 65.93 / 67.33 | 245.0 / 260.7 |
| P24-R6 | 53.33 / 66.15 | 72.3 / 123.7 | 66.27 / 67.96 | 239.3 / 258.0 |

### Validation · Known inputs · 60 minutes

| Model | Low recall / precision % | False / missed low | High recall / precision % | False / missed high |
| --- | --- | --- | --- | --- |
| A0 | 25.10 / 65.31 | 34.0 / 191.0 | 39.52 / 56.47 | 269.0 / 534.0 |
| C4 | 37.65 / 62.34 | 58.0 / 159.0 | 60.59 / 65.64 | 280.0 / 348.0 |
| S3 | 40.78 / 61.54 | 65.0 / 151.0 | 60.59 / 64.54 | 294.0 / 348.0 |
| H2 | 37.65 / 62.34 | 58.0 / 159.0 | 60.59 / 65.64 | 280.0 / 348.0 |
| F4+S3 | 41.70 / 61.83 | 65.7 / 148.7 | 64.10 / 63.83 | 322.3 / 317.0 |
| F5+S3 | 42.35 / 62.67 | 64.3 / 147.0 | 64.29 / 63.44 | 328.3 / 315.3 |
| P24-R6 | 42.61 / 61.63 | 67.7 / 146.3 | 64.59 / 63.49 | 329.0 / 312.7 |

### Validation · Known inputs · 120 minutes

| Model | Low recall / precision % | False / missed low | High recall / precision % | False / missed high |
| --- | --- | --- | --- | --- |
| A0 | 14.02 / 47.44 | 41.0 / 227.0 | 40.76 / 41.29 | 445.0 / 455.0 |
| C4 | 34.47 / 50.00 | 91.0 / 173.0 | 61.85 / 46.25 | 552.0 / 293.0 |
| S3 | 35.23 / 48.19 | 100.0 / 171.0 | 62.37 / 46.46 | 552.0 / 289.0 |
| H2 | 14.02 / 47.44 | 41.0 / 227.0 | 40.76 / 41.29 | 445.0 / 455.0 |
| F4+S3 | 39.14 / 48.70 | 109.0 / 160.7 | 64.50 / 45.76 | 589.7 / 272.7 |
| F5+S3 | 39.65 / 49.78 | 105.7 / 159.3 | 64.76 / 45.29 | 603.0 / 270.7 |
| P24-R6 | 39.65 / 49.78 | 105.7 / 159.3 | 64.76 / 45.29 | 603.0 / 270.7 |

### Validation · Deployment proxy · 30 minutes

| Model | Low recall / precision % | False / missed low | High recall / precision % | False / missed high |
| --- | --- | --- | --- | --- |
| A0 | 40.75 / 70.13 | 46.0 / 157.0 | 55.56 / 62.87 | 251.0 / 340.0 |
| C4 | 53.21 / 64.98 | 76.0 / 124.0 | 63.14 / 68.51 | 222.0 / 282.0 |
| S3 | 54.72 / 64.73 | 79.0 / 120.0 | 63.79 / 68.44 | 225.0 / 277.0 |
| H2 | 54.72 / 64.73 | 79.0 / 120.0 | 63.79 / 68.44 | 225.0 / 277.0 |
| F4+S3 | 54.84 / 65.27 | 77.3 / 119.7 | 65.80 / 67.63 | 241.3 / 261.7 |
| F5+S3 | 54.84 / 65.07 | 78.0 / 119.7 | 65.93 / 67.33 | 245.0 / 260.7 |
| P24-R6 | 55.22 / 64.84 | 79.3 / 118.7 | 66.27 / 68.02 | 238.7 / 258.0 |

### Validation · Deployment proxy · 60 minutes

| Model | Low recall / precision % | False / missed low | High recall / precision % | False / missed high |
| --- | --- | --- | --- | --- |
| A0 | 25.49 / 58.56 | 46.0 / 190.0 | 37.37 / 57.39 | 245.0 / 553.0 |
| C4 | 38.43 / 56.32 | 76.0 / 157.0 | 54.36 / 65.75 | 250.0 / 403.0 |
| S3 | 41.96 / 56.02 | 84.0 / 148.0 | 54.47 / 64.65 | 263.0 / 402.0 |
| H2 | 38.43 / 56.32 | 76.0 / 157.0 | 54.36 / 65.75 | 250.0 / 403.0 |
| F4+S3 | 42.61 / 55.83 | 86.0 / 146.3 | 57.04 / 63.64 | 289.3 / 379.3 |
| F5+S3 | 43.27 / 56.68 | 84.3 / 144.7 | 57.19 / 63.18 | 295.3 / 378.0 |
| P24-R6 | 43.40 / 55.80 | 87.7 / 144.3 | 57.49 / 63.25 | 296.0 / 375.3 |

### Validation · Deployment proxy · 120 minutes

| Model | Low recall / precision % | False / missed low | High recall / precision % | False / missed high |
| --- | --- | --- | --- | --- |
| A0 | 14.77 / 38.24 | 63.0 / 225.0 | 9.77 / 22.26 | 262.0 / 693.0 |
| C4 | 35.98 / 43.38 | 124.0 / 169.0 | 15.89 / 27.92 | 315.0 / 646.0 |
| S3 | 36.36 / 41.92 | 133.0 / 168.0 | 16.02 / 27.95 | 317.0 / 645.0 |
| H2 | 14.77 / 38.24 | 63.0 / 225.0 | 9.77 / 22.26 | 262.0 / 693.0 |
| F4+S3 | 40.28 / 42.30 | 145.3 / 157.7 | 16.88 / 27.84 | 337.3 / 638.3 |
| F5+S3 | 40.78 / 43.37 | 140.7 / 156.3 | 17.10 / 27.73 | 343.3 / 636.7 |
| P24-R6 | 40.78 / 43.37 | 140.7 / 156.3 | 17.10 / 27.73 | 343.3 / 636.7 |

### Testing · Known inputs · 30 minutes

| Model | Low recall / precision % | False / missed low | High recall / precision % | False / missed high |
| --- | --- | --- | --- | --- |
| A0 | 48.42 / 60.48 | 230.0 / 375.0 | 62.25 / 70.49 | 283.0 / 410.0 |
| C4 | 55.43 / 57.49 | 298.0 / 324.0 | 70.90 / 74.76 | 260.0 / 316.0 |
| S3 | 56.53 / 57.97 | 298.0 / 316.0 | 71.18 / 74.83 | 260.0 / 313.0 |
| H2 | 56.53 / 57.97 | 298.0 / 316.0 | 71.18 / 74.83 | 260.0 / 313.0 |
| F4+S3 | 54.88 / 59.29 | 274.0 / 328.0 | 71.98 / 74.05 | 274.0 / 304.3 |
| F5+S3 | 54.61 / 59.05 | 275.3 / 330.0 | 72.19 / 73.78 | 278.7 / 302.0 |
| P24-R6 | 54.97 / 58.95 | 278.3 / 327.3 | 72.16 / 74.43 | 269.3 / 302.3 |

### Testing · Known inputs · 60 minutes

| Model | Low recall / precision % | False / missed low | High recall / precision % | False / missed high |
| --- | --- | --- | --- | --- |
| A0 | 37.03 / 44.30 | 332.0 / 449.0 | 56.45 / 68.70 | 313.0 / 530.0 |
| C4 | 40.81 / 44.50 | 363.0 / 422.0 | 68.36 / 71.36 | 334.0 / 385.0 |
| S3 | 41.37 / 44.43 | 369.0 / 418.0 | 68.53 / 71.83 | 327.0 / 383.0 |
| H2 | 40.81 / 44.50 | 363.0 / 422.0 | 68.36 / 71.36 | 334.0 / 385.0 |
| F4+S3 | 40.02 / 45.55 | 341.0 / 427.7 | 70.50 / 70.82 | 353.7 / 359.0 |
| F5+S3 | 40.25 / 45.82 | 339.3 / 426.0 | 70.56 / 70.70 | 356.0 / 358.3 |
| P24-R6 | 40.77 / 45.23 | 352.0 / 422.3 | 70.72 / 70.84 | 354.3 / 356.3 |

### Testing · Known inputs · 120 minutes

| Model | Low recall / precision % | False / missed low | High recall / precision % | False / missed high |
| --- | --- | --- | --- | --- |
| A0 | 21.19 / 23.57 | 496.0 / 569.0 | 61.02 / 67.68 | 308.0 / 412.0 |
| C4 | 25.76 / 26.16 | 525.0 / 536.0 | 68.68 / 63.24 | 422.0 / 331.0 |
| S3 | 25.76 / 26.31 | 521.0 / 536.0 | 68.50 / 63.56 | 415.0 / 333.0 |
| H2 | 21.19 / 23.57 | 496.0 / 569.0 | 61.02 / 67.68 | 308.0 / 412.0 |
| F4+S3 | 25.07 / 26.52 | 501.3 / 541.0 | 70.17 / 62.18 | 451.7 / 315.3 |
| F5+S3 | 25.02 / 26.37 | 504.3 / 541.3 | 70.58 / 62.24 | 453.0 / 311.0 |
| P24-R6 | 25.02 / 26.37 | 504.3 / 541.3 | 70.58 / 62.24 | 453.0 / 311.0 |

### Testing · Deployment proxy · 30 minutes

| Model | Low recall / precision % | False / missed low | High recall / precision % | False / missed high |
| --- | --- | --- | --- | --- |
| A0 | 50.34 / 59.90 | 245.0 / 361.0 | 62.25 / 70.64 | 281.0 / 410.0 |
| C4 | 57.91 / 56.89 | 319.0 / 306.0 | 70.90 / 74.83 | 259.0 / 316.0 |
| S3 | 59.01 / 57.35 | 319.0 / 298.0 | 71.18 / 74.90 | 259.0 / 313.0 |
| H2 | 59.01 / 57.35 | 319.0 / 298.0 | 71.18 / 74.90 | 259.0 / 313.0 |
| F4+S3 | 57.40 / 58.67 | 294.0 / 309.7 | 71.98 / 74.10 | 273.3 / 304.3 |
| F5+S3 | 57.13 / 58.44 | 295.3 / 311.7 | 72.19 / 73.83 | 278.0 / 302.0 |
| P24-R6 | 57.50 / 58.35 | 298.3 / 309.0 | 72.16 / 74.47 | 268.7 / 302.3 |

### Testing · Deployment proxy · 60 minutes

| Model | Low recall / precision % | False / missed low | High recall / precision % | False / missed high |
| --- | --- | --- | --- | --- |
| A0 | 37.73 / 41.13 | 385.0 / 444.0 | 49.88 / 71.41 | 243.0 / 610.0 |
| C4 | 42.08 / 41.15 | 429.0 / 413.0 | 59.98 / 73.22 | 267.0 / 487.0 |
| S3 | 42.64 / 41.14 | 435.0 / 409.0 | 60.15 / 73.86 | 259.0 / 485.0 |
| H2 | 42.08 / 41.15 | 429.0 / 413.0 | 59.98 / 73.22 | 267.0 / 487.0 |
| F4+S3 | 41.23 / 42.00 | 406.0 / 419.0 | 61.98 / 72.96 | 279.7 / 462.7 |
| F5+S3 | 41.37 / 42.20 | 404.0 / 418.0 | 62.09 / 72.90 | 281.0 / 461.3 |
| P24-R6 | 41.89 / 41.69 | 417.7 / 414.3 | 62.26 / 73.12 | 278.7 / 459.3 |

### Testing · Deployment proxy · 120 minutes

| Model | Low recall / precision % | False / missed low | High recall / precision % | False / missed high |
| --- | --- | --- | --- | --- |
| A0 | 22.02 / 20.28 | 625.0 / 563.0 | 25.07 / 60.50 | 173.0 / 792.0 |
| C4 | 26.59 / 22.07 | 678.0 / 530.0 | 26.49 / 54.90 | 230.0 / 777.0 |
| S3 | 26.59 / 22.07 | 678.0 / 530.0 | 26.30 / 55.16 | 226.0 / 779.0 |
| H2 | 22.02 / 20.28 | 625.0 / 563.0 | 25.07 / 60.50 | 173.0 / 792.0 |
| F4+S3 | 25.67 / 22.12 | 652.3 / 536.7 | 26.55 / 52.13 | 258.0 / 776.3 |
| F5+S3 | 25.67 / 22.03 | 655.3 / 536.7 | 26.74 / 52.28 | 258.3 / 774.3 |
| P24-R6 | 25.67 / 22.03 | 655.3 / 536.7 | 26.74 / 52.28 | 258.3 / 774.3 |

## Full trajectory, physiological validity and computation

Full-trajectory MAE covers all 24 five-minute forecast points. The negative-EGP window frequency is the fraction of windows with at least one x3>1 (negative endogenous glucose production) within the first 30, 60 or 120 minutes. The boundary statistic is per forecast timestep. H2 is a blend of active source predictions with shared underlying insulin dynamics. R6 is a prediction-layer correction on F5+S3 physiology; their EGP flags are equal. The tested source simulations and outputs are finite, positive and retain valid initial and hidden states. No S3 replay-filter fallback was recorded in either cohort.

### Validation · Known inputs

| Model | Trajectory MAE | EGP windows 30 / 60 / 120 % | EGP 120 boundary % | Core ms/window |
| --- | --- | --- | --- | --- |
| A0 | 16.65 | 5.73 / 7.44 / 11.23 | 6.45 | 0.1052 |
| C4 | 15.19 | 5.73 / 7.44 / 11.23 | 6.45 | 0.1052 |
| S3 | 15.07 | 5.73 / 7.44 / 11.23 | 6.45 | 0.2883 |
| H2 | 15.52 | 5.73 / 7.44 / 11.23 | 6.45 | 0.3175 |
| F4+S3 | 15.05 ± 0.08 | 6.86 / 8.70 / 12.91 | 7.63 | 0.3298 |
| F5+S3 | 15.03 ± 0.07 | 2.67 / 3.99 / 6.30 | 3.25 | 0.3353 |
| P24-R6 | 14.99 ± 0.07 | 2.67 / 3.99 / 6.30 | 3.25 | 0.3735 |

### Validation · Deployment proxy

| Model | Trajectory MAE | EGP windows 30 / 60 / 120 % | EGP 120 boundary % | Core ms/window |
| --- | --- | --- | --- | --- |
| A0 | 19.25 | 5.73 / 7.36 / 9.56 | 6.03 | 0.1052 |
| C4 | 17.84 | 5.73 / 7.36 / 9.56 | 6.03 | 0.1052 |
| S3 | 17.75 | 5.73 / 7.36 / 9.56 | 6.03 | 0.2883 |
| H2 | 18.15 | 5.73 / 7.36 / 9.56 | 6.03 | 0.3175 |
| F4+S3 | 17.70 ± 0.02 | 6.86 / 8.61 / 10.89 | 7.10 | 0.3297 |
| F5+S3 | 17.66 ± 0.01 | 2.67 / 3.95 / 5.22 | 2.99 | 0.3353 |
| P24-R6 | 17.62 ± 0.02 | 2.67 / 3.95 / 5.22 | 2.99 | 0.3676 |

### Testing · Known inputs

| Model | Trajectory MAE | EGP windows 30 / 60 / 120 % | EGP 120 boundary % | Core ms/window |
| --- | --- | --- | --- | --- |
| A0 | 14.48 | 7.39 / 9.32 / 12.51 | 6.91 | 0.1064 |
| C4 | 14.02 | 7.39 / 9.32 / 12.51 | 6.91 | 0.1062 |
| S3 | 13.97 | 7.39 / 9.32 / 12.51 | 6.91 | 0.2942 |
| H2 | 13.95 | 7.39 / 9.32 / 12.51 | 6.91 | 0.3246 |
| F4+S3 | 13.95 ± 0.09 | 8.38 / 10.44 / 14.07 | 7.84 | 0.3277 |
| F5+S3 | 13.95 ± 0.08 | 4.48 / 6.05 / 8.52 | 4.25 | 0.3281 |
| P24-R6 | 13.91 ± 0.08 | 4.48 / 6.05 / 8.52 | 4.25 | 0.3644 |

### Testing · Deployment proxy

| Model | Trajectory MAE | EGP windows 30 / 60 / 120 % | EGP 120 boundary % | Core ms/window |
| --- | --- | --- | --- | --- |
| A0 | 16.87 | 7.39 / 9.02 / 10.11 | 6.14 | 0.1060 |
| C4 | 16.41 | 7.39 / 9.02 / 10.11 | 6.14 | 0.1059 |
| S3 | 16.39 | 7.39 / 9.02 / 10.11 | 6.14 | 0.2943 |
| H2 | 16.36 | 7.39 / 9.02 / 10.11 | 6.14 | 0.3239 |
| F4+S3 | 16.33 ± 0.04 | 8.38 / 10.05 / 11.35 | 6.96 | 0.3276 |
| F5+S3 | 16.32 ± 0.02 | 4.48 / 5.76 / 6.46 | 3.61 | 0.3282 |
| P24-R6 | 16.29 ± 0.02 | 4.48 / 5.76 / 6.46 | 3.61 | 0.3586 |

CPU batched prepared-history timings include the encoder, replay, S3 filter, rollout and applicable postprocessing. H2 reuses common A0/C4/S3 core stages; R6 includes history features, the causal gate, and an additional deployment path in known-input mode. Frozen historical preparation, including earlier meal calibration and residual ledger generation, is measured separately (18.10 s validation, 20.23 s testing). These are batched research core timings and separate cohort-level preparation costs. End-to-end single-patient service latency can differ.

F5+S3 and R6 preserve the F5 EGP improvement in both cohorts. On testing, negative-EGP window rate falls from 12.51% to 8.52% known, and 10.11% to 6.46% proxy, relative to A0/S3. F4+S3 increases EGP sufficiently to breach the prelocked physiological margin in multiple matched comparisons. S3 has the unchanged A0 insulin-response flags. This trade-off is relevant even though S3 passes the selection eligibility rule.

## Per-patient results and transfer

All per-patient horizon and range metrics, detection counts, physiological rates and seed variation are available in the CSVs. The following patient table uses 60-minute MAE / overall accuracy, averaged over matched seeds. Testing has equal window counts across patients; validation has uneven coverage, and equal-patient metrics are saved separately.

### Validation · Known inputs

| Patient | A0 | C4 | S3 | H2 | F4+S3 | F5+S3 | P24-R6 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| adolescent#003 | 13.55 / 81.56% | 13.49 / 81.74% | 13.44 / 82.35% | 13.49 / 81.74% | 13.44 / 82.05% | 13.45 / 82.01% | 13.43 / 81.99% |
| adolescent#006 | 16.78 / 72.24% | 16.29 / 73.96% | 16.16 / 74.06% | 16.29 / 73.96% | 16.34 / 73.79% | 16.31 / 73.95% | 16.26 / 74.01% |
| adult#003 | 17.76 / 68.05% | 16.38 / 71.03% | 16.37 / 71.03% | 16.38 / 71.03% | 16.45 / 71.46% | 16.46 / 71.46% | 16.44 / 71.59% |
| adult#010 | 14.01 / 80.39% | 14.07 / 80.20% | 13.69 / 81.32% | 14.07 / 80.20% | 13.53 / 80.83% | 13.59 / 80.69% | 13.56 / 80.78% |
| child#003 | 31.99 / 39.73% | 31.33 / 39.73% | 31.40 / 39.04% | 31.33 / 39.73% | 32.32 / 38.58% | 32.12 / 38.81% | 32.18 / 39.50% |
| child#010 | 26.24 / 62.65% | 19.47 / 72.33% | 19.48 / 72.71% | 19.47 / 72.33% | 19.00 / 73.17% | 18.99 / 73.13% | 18.73 / 73.70% |

### Validation · Deployment proxy

| Patient | A0 | C4 | S3 | H2 | F4+S3 | F5+S3 | P24-R6 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| adolescent#003 | 14.82 / 78.90% | 14.81 / 79.04% | 14.80 / 79.60% | 14.81 / 79.04% | 14.74 / 79.40% | 14.76 / 79.34% | 14.75 / 79.29% |
| adolescent#006 | 18.80 / 67.54% | 18.13 / 69.45% | 18.01 / 69.54% | 18.13 / 69.45% | 18.19 / 69.17% | 18.14 / 69.32% | 18.09 / 69.40% |
| adult#003 | 19.82 / 63.86% | 18.26 / 66.70% | 18.25 / 66.65% | 18.26 / 66.70% | 18.29 / 66.99% | 18.28 / 67.04% | 18.25 / 67.18% |
| adult#010 | 16.53 / 74.01% | 16.60 / 73.73% | 16.24 / 74.90% | 16.60 / 73.73% | 16.11 / 74.51% | 16.13 / 74.44% | 16.10 / 74.52% |
| child#003 | 32.55 / 41.10% | 32.10 / 41.10% | 32.21 / 40.41% | 32.10 / 41.10% | 32.81 / 40.87% | 32.67 / 41.32% | 32.73 / 42.01% |
| child#010 | 29.04 / 61.90% | 23.13 / 70.56% | 23.15 / 70.94% | 23.13 / 70.56% | 22.68 / 71.46% | 22.68 / 71.43% | 22.43 / 72.09% |

### Testing · Known inputs

| Patient | A0 | C4 | S3 | H2 | F4+S3 | F5+S3 | P24-R6 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| adolescent#008 | 16.24 / 76.71% | 16.33 / 76.39% | 16.18 / 76.62% | 16.33 / 76.39% | 15.93 / 77.71% | 15.97 / 77.30% | 15.87 / 77.50% |
| adolescent#009 | 12.48 / 85.51% | 12.37 / 85.93% | 12.20 / 86.40% | 12.37 / 85.93% | 12.26 / 86.38% | 12.28 / 86.24% | 12.25 / 86.34% |
| adult#001 | 13.19 / 83.37% | 12.43 / 85.84% | 12.44 / 85.93% | 12.43 / 85.84% | 12.50 / 85.41% | 12.51 / 85.25% | 12.50 / 85.24% |
| adult#002 | 11.79 / 86.73% | 11.92 / 86.68% | 11.76 / 87.28% | 11.92 / 86.68% | 11.53 / 87.64% | 11.48 / 87.56% | 11.48 / 87.52% |
| child#001 | 18.02 / 70.98% | 18.05 / 70.10% | 18.16 / 69.68% | 18.05 / 70.10% | 18.26 / 69.45% | 18.25 / 69.40% | 18.17 / 69.76% |
| child#006 | 22.73 / 59.39% | 18.93 / 66.98% | 19.23 / 66.28% | 18.93 / 66.98% | 19.16 / 66.05% | 19.12 / 66.06% | 18.99 / 66.36% |

### Testing · Deployment proxy

| Patient | A0 | C4 | S3 | H2 | F4+S3 | F5+S3 | P24-R6 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| adolescent#008 | 17.65 / 74.66% | 17.81 / 74.48% | 17.72 / 74.57% | 17.81 / 74.48% | 17.53 / 75.44% | 17.56 / 75.08% | 17.46 / 75.31% |
| adolescent#009 | 14.36 / 81.14% | 14.30 / 81.32% | 14.19 / 81.65% | 14.30 / 81.32% | 14.20 / 81.65% | 14.23 / 81.51% | 14.21 / 81.59% |
| adult#001 | 14.45 / 79.46% | 13.37 / 83.14% | 13.39 / 83.28% | 13.37 / 83.14% | 13.40 / 83.00% | 13.39 / 82.92% | 13.39 / 82.89% |
| adult#002 | 11.65 / 86.91% | 11.80 / 86.68% | 11.67 / 87.10% | 11.80 / 86.68% | 11.41 / 87.80% | 11.35 / 87.73% | 11.35 / 87.69% |
| child#001 | 22.30 / 66.33% | 22.30 / 65.49% | 22.42 / 65.16% | 22.30 / 65.49% | 22.39 / 65.01% | 22.40 / 64.91% | 22.32 / 65.35% |
| child#006 | 24.96 / 57.34% | 21.73 / 63.02% | 22.04 / 62.41% | 21.73 / 63.02% | 21.98 / 62.10% | 21.95 / 62.16% | 21.82 / 62.44% |

S3 improves 60-minute MAE versus A0 in all six validation patients in both modes, five of six testing patients with known inputs and three of six testing patients in the proxy. R6 improves five of six testing patients in each mode, and improves six of six known-input testing patients versus F5+S3. The overall averages are useful, but patient-specific variation remains substantial.

### Transfer of 60-minute improvements from validation to testing

Each cell lists mean change vs A0 as validation → testing. MAE is in mg/dL and accuracy changes are percentage points. This uses matched A0 on each cohort rather than comparing absolute error across cohorts with differing glucose distributions.

Known inputs

| Model | Δ MAE | Δ low pp | Δ normal pp | Δ high pp | Δ overall pp |
| --- | --- | --- | --- | --- | --- |
| C4 | -1.71 → -0.74 | +10.98 → +4.77 | +2.21 → +0.44 | +7.47 → +9.53 | +2.84 → +1.54 |
| S3 | -1.82 → -0.74 | +12.16 → +5.33 | +2.58 → +0.51 | +8.27 → +9.04 | +3.26 → +1.58 |
| H2 | -1.71 → -0.74 | +10.98 → +4.77 | +2.21 → +0.44 | +7.47 → +9.53 | +2.84 → +1.54 |
| F4+S3 | -1.88 → -0.80 | +12.81 → +3.69 | +2.41 → +0.53 | +9.51 → +10.57 | +3.23 → +1.66 |
| F5+S3 | -1.88 → -0.80 | +12.55 → +3.46 | +2.38 → +0.39 | +9.66 → +10.55 | +3.21 → +1.52 |
| P24-R6 | -1.96 → -0.86 | +13.73 → +3.88 | +2.53 → +0.55 | +9.89 → +10.46 | +3.39 → +1.67 |

Deployment proxy

| Model | Δ MAE | Δ low pp | Δ normal pp | Δ high pp | Δ overall pp |
| --- | --- | --- | --- | --- | --- |
| C4 | -1.60 → -0.67 | +11.76 → +4.91 | +2.13 → +0.40 | +5.32 → +8.13 | +2.62 → +1.38 |
| S3 | -1.70 → -0.65 | +12.94 → +5.33 | +2.50 → +0.42 | +6.00 → +7.81 | +3.03 → +1.39 |
| H2 | -1.60 → -0.67 | +11.76 → +4.91 | +2.13 → +0.40 | +5.32 → +8.13 | +2.62 → +1.38 |
| F4+S3 | -1.77 → -0.74 | +13.59 → +3.55 | +2.34 → +0.54 | +7.44 → +9.20 | +3.02 → +1.53 |
| F5+S3 | -1.78 → -0.75 | +13.33 → +3.27 | +2.35 → +0.43 | +7.66 → +9.18 | +3.04 → +1.42 |
| P24-R6 | -1.85 → -0.80 | +14.51 → +3.69 | +2.50 → +0.60 | +7.93 → +9.12 | +3.22 → +1.57 |

All six research candidates improve overall 60-minute MAE and threshold accuracy over A0 in both validation and testing modes. The low and normal gains shrink on the testing cohort; high accuracy gains largely transfer and increase for S3. R6 has the lowest 60-minute and full-trajectory MAE in both cohorts/modes, but the testing low-range ranking favors S3. Testing 120-minute overall accuracy/MAE favors the original A0/H2 endpoints despite the larger high-range accuracy gain of the personalized and fitted models. The cohort-level changes and patient variability are exploratory generalization evidence only.

## Horizon and glucose-range winners

Accuracy winner is the highest observed threshold accuracy, with lower MAE as a tie-break. MAE winner is listed independently. Combined means give validation and testing equal weight, the two modes equal weight and three matched seeds equal weight. All cohort-specific and mode-specific winners (including exact ties) appear in the saved CSV. The following overall horizon comparison is averaged across both modes in each cohort.

| Cohort | Horizon | Best overall accuracy | Accuracy % | Best overall MAE | MAE |
| --- | --- | --- | --- | --- | --- |
| validation | 30 | P24-R6 | 86.31 | P24-R6 | 12.16 |
| validation | 60 | P24-R6 | 74.00 | P24-R6 | 17.01 |
| validation | 120 | F5+S3 / P24-R6 | 58.87 | F5+S3 / P24-R6 | 24.50 |
| testing | 30 | P24-R6 | 88.45 | P24-R6 | 11.56 |
| testing | 60 | P24-R6 | 77.33 | P24-R6 | 15.82 |
| testing | 120 | A0 / H2 | 64.04 | A0 / H2 | 22.03 |
| both | 30 | P24-R6 | 87.38 | P24-R6 | 11.86 |
| both | 60 | P24-R6 | 75.67 | P24-R6 | 16.41 |
| both | 120 | F5+S3 / P24-R6 | 60.78 | F5+S3 / P24-R6 | 23.34 |

At the primary 60-minute horizon, the range winners in both cohorts (two-mode mean) and combined scores are as follows.

| Cohort | Range | Accuracy winner | Accuracy % | MAE winner | MAE |
| --- | --- | --- | --- | --- | --- |
| validation | low | P24-R6 | 76.86 | P24-R6 | 15.58 |
| validation | normal | S3 | 75.86 | P24-R6 | 15.32 |
| validation | high | P24-R6 | 52.91 | P24-R6 | 36.11 |
| testing | low | S3 | 75.74 | S3 | 15.58 |
| testing | normal | P24-R6 | 78.64 | P24-R6 | 14.57 |
| testing | high | F4+S3 | 67.49 | P24-R6 | 27.05 |
| both | low | P24-R6 | 75.53 | P24-R6 | 15.67 |
| both | normal | P24-R6 | 77.24 | P24-R6 | 14.95 |
| both | high | P24-R6 | 60.15 | P24-R6 | 31.58 |

All combined range winners by horizon are shown below. These rankings describe unconstrained performance, with guardrail eligibility assessed separately.

| Horizon | Range | Best accuracy | Accuracy % | Best MAE | MAE |
| --- | --- | --- | --- | --- | --- |
| 30 | low | H2 / S3 | 89.78 | P24-R6 | 11.05 |
| 30 | normal | P24-R6 | 88.31 | P24-R6 | 11.09 |
| 30 | high | P24-R6 | 74.65 | P24-R6 | 21.40 |
| 60 | low | P24-R6 | 75.53 | P24-R6 | 15.67 |
| 60 | normal | P24-R6 | 77.24 | P24-R6 | 14.95 |
| 60 | high | P24-R6 | 60.15 | P24-R6 | 31.58 |
| 120 | low | S3 | 56.65 | F5+S3 / P24-R6 | 23.35 |
| 120 | normal | F5+S3 / P24-R6 | 62.84 | F5+S3 / P24-R6 | 20.53 |
| 120 | high | F5+S3 / P24-R6 | 41.09 | F5+S3 / P24-R6 | 55.92 |

## Overall score, eligibility and final selection

| Model | Validation score | Testing score | Combined score | Weighted MAE | Eligible comparisons | Overall eligible |
| --- | --- | --- | --- | --- | --- | --- |
| P24-R6 | 67.055 | 70.321 | 68.688 | 16.889 | 11/12 | False |
| F4+S3 | 66.726 | 70.215 | 68.471 | 16.962 | 3/12 | False |
| F5+S3 | 66.779 | 70.155 | 68.467 | 16.948 | 11/12 | False |
| S3 | 66.161 | 70.254 | 68.208 | 17.013 | 12/12 | True |
| C4 | 65.580 | 70.112 | 67.846 | 17.071 | 12/12 | True |
| H2 | 63.942 | 69.905 | 66.924 | 17.164 | 12/12 | True |
| A0 | 58.572 | 66.706 | 62.639 | 18.107 | Baseline | True |

All experimental models pass all six original acceptance and low-detection recovery comparisons on validation. On testing, F4+S3, F5+S3 and R6 each fail the seed-42 known-input 120-minute MAE guard. The original A0 test MAE at this horizon is 18.8468 mg/dL, making the pre-existing 2% allowance 19.2237 mg/dL. F4+S3 is 19.3569; F5+S3 and R6 are 19.2971. The R6 result is inherited exactly from F5+S3 at this endpoint. F4 also exceeds the negative-EGP margin in multiple comparisons. S3, C4 and H2 pass every original guardrail comparison and all eligibility checks. The extended strict per-seed no-worsening objective versus A0 is unmet for every research candidate in both cohorts, principally because of detection trade-offs. This remains separate from eligibility and prevents treating the final recommendation as evidence for clinical deployment.

### Is R6's extra complexity justified?

The locked incremental rule compares R6 directly with F5+S3, with equal weight across cohort/mode/seed. The raw score gain is real within this exploratory comparison, but false-low rate preservation is required.

| Metric | R6 − F5+S3 |
| --- | --- |
| Combined composite score Δ | +0.221 |
| 60-minute MAE Δ (mg/dL) | -0.0651 |
| 60-minute low accuracy Δ (pp) | +0.799 |
| 60-minute normal accuracy Δ (pp) | +0.154 |
| 60-minute high accuracy Δ (pp) | +0.088 |
| 60-minute overall accuracy Δ (pp) | +0.167 |
| 60-minute low recall Δ (pp) | +0.355 |
| 60-minute high recall Δ (pp) | +0.233 |
| 60-minute false-low rate Δ (pp) | +0.070 |
| 60-minute false-high rate Δ (pp) | -0.005 |

R6 improves the combined score by 0.221 and mean 60-minute MAE by 0.065 mg/dL, with modest low/high accuracy and recall gains. Its mean false-low rate increases 0.070 percentage points, so the prelocked incremental justification condition fails. R6 and F5+S3 also inherit the same known-input 120-minute test guard failure. R6's extra gate adds about 0.03 ms/window in the measured deployment core, which is small computationally but introduces additional decision rules without satisfying the prespecified alert requirement. The best numerical candidate and recommended eligible model consequently differ.

### Graduation-project model

**Recommend S3 as the final project research forecasting model.** Its known-input testing 60-minute MAE is 15.00 mg/dL, with low 75.04%, normal 79.79%, high 71.08% and overall 78.70% accuracy. Against frozen A0 this is +5.33 / +0.51 / +9.04 / +1.58 percentage points for low / normal / high / overall. In the deployment proxy it gives 16.91 mg/dL MAE and 76.44% / 77.28% / 60.97% / 75.70% accuracy, improving A0 by +5.33 / +0.42 / +7.81 / +1.39 points. S3 has the highest eligible composite score, preserves the known-input 120-minute MAE margin on all seeds and produces the highest tested 60-minute low-range accuracy across modes. R6 offers smaller overall point error and greater high accuracy, plus the F5 physiological advantage, but misses the locked eligibility requirement and increases false-low rate relative to F5. S3 still increases false alerts versus A0, retains A0's negative-EGP frequency and inherits the shared Padova limitations. The final recommendation is a graduation-project research selection on previously exposed virtual patients. A0 remains the unchanged production model.

## Verification and saved deliverables

Run `python run_phase27.py validation`, commit its evaluation lock, then `python run_phase27.py testing` and `python run_phase27.py summarize` using the existing local Padova and checkpoint assets. The test stage checks the committed validation artifacts and records its access marker before using the verified adapter. All 289 automated research and prediction tests passed. The testing archive identities and metrics reproduced. No model binaries, datasets, generated checkpoints or raw forecast arrays were committed. No additional research technique or production integration was implemented.

- [Prelocked selection protocol](../glucose_range_weighting/phase27_plan.json), [pre-test validation lock](phase27/validation_selection_lock.json), [final selection](phase27/final_selection.json), [combined ranking](phase27/combined_ranking.csv), [all horizon and range winners](phase27/all_horizon_range_winners.csv)
- [Validation metrics](phase27/validation_metrics.csv), [testing metrics](phase27/testing_metrics.csv), [validation mean/SD](phase27/validation_mean_sd.csv), [testing mean/SD](phase27/testing_mean_sd.csv), [validation-to-testing transfer](phase27/validation_to_testing_transfer.csv)
- [Validation paired changes](phase27/validation_change_mean_sd.csv), [testing paired changes](phase27/testing_change_mean_sd.csv), [validation equal-patient results](phase27/validation_equal_patient.csv), [testing equal-patient results](phase27/testing_equal_patient.csv)
- [Validation physiology](phase27/validation_physiology.csv), [testing physiology](phase27/testing_physiology.csv), [validation timing](phase27/validation_runtime.csv), [testing timing](phase27/testing_runtime.csv)
- [Validation guardrails](phase27/validation_guardrails.csv), [testing guardrails](phase27/testing_guardrails.csv), [validation strict checks](phase27/validation_strict.csv), [testing strict checks](phase27/testing_strict.csv)
- [Validation archive reproduction](phase27/validation_archive_reproduction.csv), [testing archive reproduction](phase27/testing_archive_reproduction.csv), [validation audit](phase27/validation_audit.json), [testing audit](phase27/testing_audit.json), [testing access audit](phase27/testing_access_audit.json)
