# Phase 26 — Adaptive prediction uncertainty and confidence-based correction

## Frozen design and scope

Phase 21's F5+S3 reduced trajectory error and negative EGP while increasing false-high alerts. Phase 22's adaptive model selector did not consistently improve on F5+S3. Phase 24's R6 reduced 60-minute MAE and improved low/high accuracy, with modest additional false alarms. Phase 25's circadian personalization offered negligible incremental gain. Phase 26 keeps R6 as the primary point-forecast reference and studies uncertainty estimation, attenuation of its small correction, and probability-based alert decisions. The six frozen cached paths plus R6 reproduce their original Phase 24 metrics (F4+S3 is included as a historical reference). Three existing seeds 42, 123 and 2026 are evaluated. The GRU, gastric personalization, S3 EKF, original Q1 alignment, Hovorka simulator, parameter bounds and dose optimizers remain unchanged. R6 uses the same frozen F5+S3 physiology. U6 only scales its prediction-layer increment within the envelope of these two positive trajectories. No new physiological state or insulin-dosing model is fitted.

The original 17 development patients (36,499 windows) and six validation patients (10,881 windows) were used in both known-input and deployment-proxy modes. The frozen A0/F4/F5 checkpoints have prior training exposure to development patients; the validation cohort is a repeated research benchmark. Patient-disjoint development folds apply to the newly fitted uncertainty trees and gate models. Same-patient historical completed predictions can provide causal deployment signals. No testing patients were opened. Only the original Padova parquet was used. The research-only dataset mismatch remains exploratory: checkpoint expected `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`, local dataset `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`. Production integrity checks are unchanged.

## Historical uncertainty indicators

All inputs are computed at the forecast origin; both modes use the same causal indicator values. The known-input diagnostic retains its existing hypothetical recorded-future-treatment forecast, while all disagreement and past forecast-error indicators use the deployment proxy. Each earlier error is available only when its specific outcome time (origin+30/60/120 minutes) is at or before the current origin. Historical summaries use the same patient's past 24 hours and seven days and include counts, time since last completed response, absolute/signed errors, error SD, threshold misses, false alerts and R6 improvement over F5+S3. The latest observed CGM and trailing 30/60/120-minute CGM and increment SD are reconstructed from the corresponding original split, with matched origin timestamp and glucose verification.

| Variant | Method | Point path |
| --- | --- | --- |
| P26-U1 | Completed historical error summaries | Frozen R6 |
| P26-U2 | Disagreement across frozen sources and existing seeds, using deployment predictions only | Frozen R6 |
| P26-U3 | Historical glucose volatility, slopes, acceleration and current CGM | Frozen R6 |
| P26-U4 | Recent meals and boluses, IOB, COB and event timing | Frozen R6 |
| P26-U5 | All indicators plus clock, proxy trajectory, and frozen R6 increment | Frozen R6 |
| P26-U6 | Confidence/utility gate reducing the frozen R6 increment | Smooth attenuation toward F5+S3 |
| P26-U7 | Empirically calibrated intervals and probability-based low/high decisions | Frozen R6 |

We first audited the development indicators against absolute error, future threshold misses (unchanged 22/22/30 error criteria), large error ≥40 mg/dL and false alerts among actual point-alert calls. These outcomes were retrospective diagnostics. AUC 0.5 indicates chance ranking. Raw feature correlations are descriptive and may reflect prior patient exposure. The strongest five individual 60-minute indicators by absolute Spearman correlation are shown below.

### Known inputs

| Indicator | Abs-error Spearman | Threshold-miss AUC | False-low Spearman | False-high Spearman |
| --- | --- | --- | --- | --- |
| mae_7d | 0.135 | 0.595 | 0.051 | -0.022 |
| miss_fraction_7d | 0.128 | 0.592 | 0.073 | 0.018 |
| error_sd_7d | 0.125 | 0.588 | -0.003 | -0.017 |
| glucose_sd120 | 0.118 | 0.592 | 0.042 | 0.045 |
| glucose_sd60 | 0.113 | 0.583 | 0.085 | -0.007 |

### Deployment proxy

| Indicator | Abs-error Spearman | Threshold-miss AUC | False-low Spearman | False-high Spearman |
| --- | --- | --- | --- | --- |
| mae_7d | 0.147 | 0.605 | 0.054 | -0.000 |
| error_sd_7d | 0.139 | 0.601 | 0.015 | 0.000 |
| miss_fraction_7d | 0.139 | 0.599 | 0.070 | 0.056 |
| mae_24h | 0.115 | 0.576 | 0.037 | -0.020 |
| error_sd_24h | 0.109 | 0.573 | 0.026 | -0.019 |

Prior completed absolute error and threshold-miss rates over seven days were the strongest single error indicators. Recent CGM variability was also informative, particularly with known inputs. Single indicators had weak associations with false-low/high calls. Model disagreement and event exposure were substantially less predictive in isolation. The full raw audit covers every indicator and horizon.

## Patient-disjoint development calibration and lock

Each U1–U5 scale estimator is a positive shallow tree regression on absolute R6 error, clipped to 150 mg/dL for training, fitted separately for 30/60/120 minutes and forecast mode. Two tree sizes were compared (depth 3/minimum leaf 1,000 and depth 4/minimum leaf 800 pooled seed observations) using all three seeds. Population tree fits use two of the original patient folds; the remaining patient fold supplies out-of-fold scale predictions. Each family's setting is selected by mean held-fold exponential scale log score log(scale)+absolute error/scale, then absolute-scale MAE and threshold-miss AUC. This is selection evidence on development. The final chosen tree is refitted on all development patients.

| Variant | Grid | Scale log score | Scale MAE | Spearman | Miss AUC | Large-error AUC | False-low AUC | False-high AUC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P26-U5 | 1 | 3.559 | 8.732 | 0.166 | 0.608 | 0.717 | 0.551 | 0.466 |
| P26-U1 | 0 | 3.575 | 9.003 | 0.108 | 0.572 | 0.640 | 0.476 | 0.432 |
| P26-U4 | 1 | 3.575 | 8.927 | 0.105 | 0.571 | 0.648 | 0.495 | 0.468 |
| P26-U2 | 0 | 3.581 | 9.072 | 0.092 | 0.557 | 0.620 | 0.505 | 0.455 |
| P26-U3 | 1 | 3.584 | 9.086 | 0.071 | 0.545 | 0.576 | 0.542 | 0.443 |

U5 is the strongest development risk family. Its out-of-fold error-scale log score is 3.559 and large-error AUC is 0.717. False-low and false-high discrimination remain weak even with all indicators.

U6 compares confidence gates using U5's deployment scale relative to fit-patient 60th and 90th percentiles. The utility gate additionally estimates the expected normalized absolute-error gain of an active R6 increment using only fit-patient development responses, and attenuates uncertain, low-utility corrections. The utility model uses the same historical indicators and a shallow tree; scores average both development forecast modes. At inference the same causal deployment-derived gate applies to both modes. Strength 0.5 or 1.0 and risk-only or risk+utility were compared against frozen R6 under the original safety margins and strict criteria. The 30/60/120 retention factors lie in [0,1] and are interpolated by cubic smoothstep, preserving continuity from the observed origin and the exact 120-minute F5/R6 terminal value.

| config | margin_misses | strict_misses | mean_low_high_gain | delta_mae_60 | trajectory_delta_mae |
| --- | --- | --- | --- | --- | --- |
| 2 | 0.0 | 2.83333 | -0.00605 | 0.00027 | 6e-05 |
| 3 | 0.0 | 3.05556 | -0.00605 | 0.00055 | 0.00013 |
| 0 | 0.0 | 3.83333 | -0.01042 | 0.00305 | 0.00282 |
| 1 | 0.0 | 4.5 | -0.02021 | 0.00722 | 0.0064 |

The locked U6 gate is {'gate': 'utility', 'strength': 0.5}. Its held-fold MAE change is approximately zero, so the trial is deliberately conservative.

U1–U5 intervals use empirical signed residual quantiles standardized by out-of-fold development scales. Equal-tailed central 50%, 80%, 90% and 95% intervals are derived from this residual quantile function, with positive lower limits. Each frozen reference receives an unconditional empirical development residual interval at each horizon and mode, using a fixed development error scale. This is the interval comparison baseline. U6 recalibrates standardized residual quantiles from the out-of-fold attenuated trajectories. U7 uses the selected U5 scale and a conditional quantile distribution based on forecast-time point-glucose bands (<70, 70–<100, 100–<140, 140–<180, ≥180 mg/dL). Bands require at least 500 pooled seed-window observations and shrink toward the global residual distribution. The same distribution supplies low (<70) and high (>180) probabilities. Confidence groups are development scale tertiles with high confidence corresponding to smaller predicted error. These are empirical calibrations; repeated temporal observations and prior patient exposure preclude a formal independent-coverage guarantee.

Probability alert thresholds were selected using the development calibrated out-of-fold probability scores at the highest cutoff with pooled development recall at least as high as R6's strict point thresholds. Thresholds are separate for mode, horizon and event. All trees, gate settings, confidence cutoffs, calibration quantiles and probability thresholds were committed together at `e68a7e6` before validation. Development thresholds use the development calibration sample and are selection evidence. No setting was fitted or tuned using validation.

## Point-forecast results on all validation windows

Accuracy remains strict absolute error <22 mg/dL when actual glucose is low (<70) or normal (70–180), and <30 mg/dL for high (>180). MAE is in mg/dL. Values are mean ± sample SD across the three matched seeds when variable. U1–U5 and U7 all use exactly the same point forecasts as R6, so their point rows are grouped below. U6 is the sole candidate altering the point forecast. The evaluation includes every window; confidence never excludes a prediction.

### Known inputs, 30 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 13.7850 | 75.47 | 84.97 | 59.48 | 82.94 |
| C4 | 12.4366 | 86.04 | 87.26 | 66.80 | 85.79 |
| S3 | 12.2997 | 86.79 | 87.65 | 67.19 | 86.19 |
| H2 | 12.2997 | 86.79 | 87.65 | 67.19 | 86.19 |
| F4+S3 | 12.2438 ± 0.0567 | 86.42 ± 0.38 | 87.50 ± 0.13 | 68.93 ± 0.49 | 86.17 ± 0.11 |
| F5+S3 | 12.2546 ± 0.0475 | 86.42 ± 0.38 | 87.50 ± 0.07 | 68.89 ± 0.73 | 86.16 ± 0.09 |
| R6 / U1–U5 / U7 | 12.1496 ± 0.0464 | 86.42 ± 0.38 | 87.67 ± 0.05 | 69.50 ± 0.64 | 86.36 ± 0.06 |
| P26-U6 | 12.1497 ± 0.0464 | 86.42 ± 0.38 | 87.67 ± 0.05 | 69.50 ± 0.64 | 86.36 ± 0.06 |

### Known inputs, 60 minutes

| Model | MAE | Low % | Normal % | High % | Overall % | Trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- |
| A0 | 17.8597 | 62.35 | 75.15 | 46.55 | 72.53 | 16.6539 |
| C4 | 16.1480 | 73.33 | 77.36 | 54.02 | 75.37 | 15.1862 |
| S3 | 16.0380 | 74.51 | 77.73 | 54.81 | 75.79 | 15.0727 |
| H2 | 16.1480 | 73.33 | 77.36 | 54.02 | 75.37 | 15.5153 |
| F4+S3 | 15.9780 ± 0.1202 | 75.16 ± 0.60 | 77.56 ± 0.31 | 56.06 ± 0.49 | 75.76 ± 0.26 | 15.0526 ± 0.0845 |
| F5+S3 | 15.9794 ± 0.0986 | 74.90 ± 0.68 | 77.54 ± 0.28 | 56.21 ± 0.35 | 75.74 ± 0.24 | 15.0341 ± 0.0687 |
| R6 / U1–U5 / U7 | 15.9038 ± 0.0982 | 76.08 ± 0.68 | 77.68 ± 0.29 | 56.44 ± 0.46 | 75.92 ± 0.25 | 14.9860 ± 0.0677 |
| P26-U6 | 15.9049 ± 0.0982 | 76.08 ± 0.68 | 77.68 ± 0.29 | 56.36 ± 0.51 | 75.91 ± 0.25 | 14.9863 ± 0.0677 |

### Known inputs, 120 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 22.7999 | 44.32 | 60.87 | 40.23 | 59.01 |
| C4 | 21.4003 | 60.23 | 63.05 | 53.52 | 62.31 |
| S3 | 21.3258 | 60.98 | 63.22 | 53.52 | 62.49 |
| H2 | 22.7999 | 44.32 | 60.87 | 40.23 | 59.01 |
| F4+S3 | 21.3781 ± 0.0694 | 62.25 ± 0.22 | 63.21 ± 0.37 | 56.29 ± 0.27 | 62.70 ± 0.35 |
| F5+S3 | 21.2929 ± 0.0466 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| R6 / U1–U5 / U7 | 21.2929 ± 0.0466 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| P26-U6 | 21.2929 ± 0.0466 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |

### Deployment proxy, 30 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 13.8355 | 76.23 | 84.84 | 59.35 | 82.84 |
| C4 | 12.4584 | 86.04 | 87.13 | 66.67 | 85.66 |
| S3 | 12.3263 | 87.17 | 87.52 | 67.06 | 86.08 |
| H2 | 12.3263 | 87.17 | 87.52 | 67.06 | 86.08 |
| F4+S3 | 12.2608 ± 0.0439 | 86.79 ± 0.38 | 87.37 ± 0.09 | 68.80 ± 0.49 | 86.05 ± 0.09 |
| F5+S3 | 12.2699 ± 0.0376 | 86.79 ± 0.38 | 87.39 ± 0.06 | 68.76 ± 0.73 | 86.06 ± 0.09 |
| R6 / U1–U5 / U7 | 12.1660 ± 0.0367 | 86.79 ± 0.38 | 87.55 ± 0.04 | 69.37 ± 0.64 | 86.25 ± 0.07 |
| P26-U6 | 12.1661 ± 0.0367 | 86.79 ± 0.38 | 87.55 ± 0.04 | 69.37 ± 0.64 | 86.25 ± 0.07 |

### Deployment proxy, 60 minutes

| Model | MAE | Low % | Normal % | High % | Overall % | Trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- |
| A0 | 19.9738 | 63.14 | 71.50 | 41.45 | 68.86 | 19.2471 |
| C4 | 18.3719 | 74.90 | 73.63 | 46.77 | 71.48 | 17.8426 |
| S3 | 18.2771 | 76.08 | 74.00 | 47.45 | 71.90 | 17.7506 |
| H2 | 18.3719 | 74.90 | 73.63 | 46.77 | 71.48 | 18.1461 |
| F4+S3 | 18.2031 ± 0.0763 | 76.73 ± 0.60 | 73.84 ± 0.23 | 48.89 ± 0.13 | 71.88 ± 0.21 | 17.6973 ± 0.0217 |
| F5+S3 | 18.1915 ± 0.0630 | 76.47 ± 0.68 | 73.84 ± 0.21 | 49.11 ± 0.35 | 71.90 ± 0.20 | 17.6639 ± 0.0147 |
| R6 / U1–U5 / U7 | 18.1220 ± 0.0620 | 77.65 ± 0.68 | 74.00 ± 0.22 | 49.38 ± 0.41 | 72.09 ± 0.20 | 17.6185 ± 0.0151 |
| P26-U6 | 18.1230 ± 0.0620 | 77.65 ± 0.68 | 74.00 ± 0.22 | 49.30 ± 0.47 | 72.08 ± 0.20 | 17.6188 ± 0.0151 |

### Deployment proxy, 120 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 29.2066 | 44.32 | 53.98 | 13.28 | 50.87 |
| C4 | 27.8808 | 60.98 | 56.96 | 17.58 | 54.28 |
| S3 | 27.8644 | 61.74 | 56.94 | 17.71 | 54.29 |
| H2 | 29.2066 | 44.32 | 53.98 | 13.28 | 50.87 |
| F4+S3 | 27.8328 ± 0.2416 | 63.01 ± 0.22 | 57.05 ± 0.82 | 18.45 ± 0.20 | 54.47 ± 0.72 |
| F5+S3 | 27.7058 ± 0.2018 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| R6 / U1–U5 / U7 | 27.7058 ± 0.2018 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| P26-U6 | 27.7058 ± 0.2018 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |

## Point-forecast paired changes

Accuracy changes are low / normal / high / overall percentage points. Positive MAE delta indicates increased error. U7's point forecasts are R6; its alert findings are evaluated separately.

### Known inputs

| Model | Reference | Δ MAE | Δ L / N / H / All (pp) |
| --- | --- | --- | --- |
| P26-U6 | P24-R6 | +0.0011 | +0.00 / -0.00 / -0.08 / -0.01 |
| P26-U6 | F5+S3 | -0.0745 | +1.18 / +0.14 / +0.15 / +0.17 |
| P26-U7 | P24-R6 | +0.0000 | +0.00 / +0.00 / +0.00 / +0.00 |
| P26-U7 | F5+S3 | -0.0756 | +1.18 / +0.14 / +0.23 / +0.17 |

### Deployment proxy

| Model | Reference | Δ MAE | Δ L / N / H / All (pp) |
| --- | --- | --- | --- |
| P26-U6 | P24-R6 | +0.0010 | +0.00 / -0.00 / -0.08 / -0.01 |
| P26-U6 | F5+S3 | -0.0685 | +1.18 / +0.15 / +0.19 / +0.18 |
| P26-U7 | P24-R6 | +0.0000 | +0.00 / +0.00 / +0.00 / +0.00 |
| P26-U7 | F5+S3 | -0.0695 | +1.18 / +0.15 / +0.26 / +0.19 |

All original acceptance and low-detection recovery guardrails passed in all three seeds and both modes for all seven variants, with unchanged thresholds. No variant meets the strict joint point-improvement objective vs R6 (or F5+S3). U6's mean 60-minute MAE increases about 0.001 mg/dL and high accuracy decreases 0.08 pp in each mode. U6's terminal 120-minute predictions numerically equal frozen R6 exactly. Its attenuation occurs in only 3.28% of all windows at 60 minutes (17.22% have an active R6 increment). All corrected values are finite, positive and inside the original two-path envelope. The parent physiological states and EGP remain frozen.

## Uncertainty and calibration validation

Interval coverage is the observed fraction of targets inside the central interval, width is mean upper minus lower in mg/dL, and interval score penalizes wide intervals and uncovered targets (lower is preferred). Tables below show coverage for all 60-minute uncertainty methods including the fixed R6 interval and the selected U7 interval. All interval levels, references, horizons and per-patient outcomes remain in CSVs.

### Known inputs, 60 minutes

| Model | 90% coverage | 90% width | Interval score | Error Spearman | Large-error AUC | False-low AUC | False-high AUC |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P24-R6 | 81.34 | 51.57 | 102.46 | — | 0.500 | 0.500 | 0.500 |
| P26-U1 | 86.84 | 60.66 | 96.86 | 0.045 | 0.560 | 0.493 | 0.525 |
| P26-U2 | 82.65 | 54.00 | 99.37 | 0.094 | 0.634 | 0.412 | 0.446 |
| P26-U3 | 81.87 | 52.68 | 100.38 | 0.107 | 0.564 | 0.474 | 0.527 |
| P26-U4 | 80.73 | 51.67 | 103.46 | 0.031 | 0.539 | 0.505 | 0.658 |
| P26-U5 | 84.99 | 56.98 | 95.12 | 0.187 | 0.683 | 0.456 | 0.462 |
| P26-U6 | 84.99 | 56.98 | 95.14 | 0.187 | 0.683 | 0.456 | 0.461 |
| P26-U7 | 85.83 | 57.65 | 93.89 | 0.187 | 0.683 | 0.456 | 0.462 |

### Deployment proxy, 60 minutes

| Model | 90% coverage | 90% width | Interval score | Error Spearman | Large-error AUC | False-low AUC | False-high AUC |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P24-R6 | 81.14 | 58.43 | 124.25 | — | 0.500 | 0.500 | 0.500 |
| P26-U1 | 86.51 | 70.00 | 115.91 | 0.058 | 0.594 | 0.482 | 0.373 |
| P26-U2 | 83.00 | 64.05 | 122.69 | -0.003 | 0.536 | 0.416 | 0.320 |
| P26-U3 | 81.72 | 59.92 | 123.96 | 0.029 | 0.489 | 0.368 | 0.496 |
| P26-U4 | 82.61 | 61.53 | 122.51 | 0.052 | 0.556 | 0.516 | 0.465 |
| P26-U5 | 85.14 | 66.21 | 108.99 | 0.251 | 0.736 | 0.557 | 0.498 |
| P26-U6 | 85.13 | 66.20 | 109.02 | 0.251 | 0.736 | 0.557 | 0.499 |
| P26-U7 | 86.33 | 66.16 | 104.69 | 0.251 | 0.736 | 0.557 | 0.498 |

U7 improves interval score while requiring wider intervals than the fixed R6 baseline. U1 has slightly higher 60-minute coverage with wider intervals; U7 produces the most favorable interval score in both modes at 60 minutes. U5 and U7 have the same scale risk estimator. Discrimination of large errors is reasonable, but scale alone does not reliably distinguish false alarms among called events.

### Calibration across horizons

Empirical R6 and U7 coverage at each nominal level, plus 90% interval width and interval score. Values below nominal indicate undercoverage; the locked model does not guarantee independent-patient nominal coverage.

### Known inputs

| Horizon | Model | 50% coverage | 80% coverage | 90% coverage | 95% coverage | 90% width | 90% score |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 30 | P24-R6 | 44.18 | 73.32 | 84.71 | 90.63 | 42.82 | 76.17 |
| 30 | P26-U7 | 48.07 | 77.81 | 87.69 | 92.74 | 47.80 | 71.49 |
| 60 | P24-R6 | 41.41 | 69.80 | 81.34 | 88.39 | 51.57 | 102.46 |
| 60 | P26-U7 | 45.51 | 74.83 | 85.83 | 92.04 | 57.65 | 93.89 |
| 120 | P24-R6 | 35.92 | 64.27 | 77.75 | 85.30 | 63.37 | 138.49 |
| 120 | P26-U7 | 42.39 | 74.40 | 86.28 | 92.17 | 73.11 | 116.13 |

### Deployment proxy

| Horizon | Model | 50% coverage | 80% coverage | 90% coverage | 95% coverage | 90% width | 90% score |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 30 | P24-R6 | 44.07 | 72.93 | 84.25 | 90.54 | 42.50 | 76.14 |
| 30 | P26-U7 | 46.66 | 75.88 | 86.46 | 91.93 | 46.13 | 71.37 |
| 60 | P24-R6 | 41.45 | 69.24 | 81.14 | 88.78 | 58.43 | 124.25 |
| 60 | P26-U7 | 46.47 | 75.83 | 86.33 | 92.24 | 66.16 | 104.69 |
| 120 | P24-R6 | 37.74 | 68.30 | 82.26 | 89.67 | 89.49 | 186.34 |
| 120 | P26-U7 | 49.96 | 79.34 | 89.58 | 94.63 | 104.55 | 148.00 |

The 60-minute U7 empirical 90% coverage is 85.83% known and 86.33% proxy, versus 81.34% and 81.14% with fixed R6 intervals. The largest long-horizon coverage improvement occurs at 120 minutes: U7 reaches 86.28% known and 89.58% proxy. The intervals remain under nominal on this repeatedly used cohort.

## Accuracy by confidence level

All patients and windows remain in the main metrics. These are conditional diagnostic strata defined using locked development scale tertiles. Counts are mean per matched seed; their sum is 10,881. A distribution shift can create very unequal stratum sizes, especially in the deployment proxy.

### Known inputs

| Horizon | Confidence | Windows | MAE | Low % | Normal % | High % | Overall % | 90% coverage | 90% width |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 30 | high | 715.3 | 9.71 | 59.35 | 92.58 | 0.00 | 91.99 | 87.88 | 37.33 |
| 30 | medium | 6305.3 | 10.95 | 83.62 | 88.96 | 74.83 | 88.68 | 86.49 | 40.85 |
| 30 | low | 3860.3 | 14.56 | 96.10 | 83.99 | 69.19 | 81.52 | 89.60 | 61.09 |
| 60 | high | 571.7 | 12.66 | 49.05 | 84.31 | 100.00 | 84.25 | 85.09 | 43.81 |
| 60 | medium | 5918.7 | 13.61 | 77.53 | 82.05 | 42.26 | 81.23 | 85.36 | 49.41 |
| 60 | low | 4390.7 | 19.42 | 70.24 | 69.84 | 57.59 | 67.67 | 86.57 | 70.56 |
| 120 | high | 2231.7 | 17.34 | 68.46 | 76.35 | 40.42 | 73.19 | 81.93 | 53.13 |
| 120 | medium | 2319.0 | 16.07 | 78.03 | 77.63 | 57.31 | 76.58 | 85.62 | 57.36 |
| 120 | low | 6330.3 | 24.60 | 32.72 | 53.89 | 62.22 | 54.26 | 88.05 | 85.93 |

### Deployment proxy

| Horizon | Confidence | Windows | MAE | Low % | Normal % | High % | Overall % | 90% coverage | 90% width |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 30 | high | 23.0 | 10.42 | 95.00 | 0.00 | — | 82.61 | 69.57 | 22.94 |
| 30 | medium | 7395.3 | 10.68 | 87.52 | 89.50 | 0.00 | 89.28 | 85.86 | 39.14 |
| 30 | low | 3462.7 | 15.34 | 41.67 | 82.51 | 70.57 | 79.82 | 87.84 | 61.22 |
| 60 | high | 616.7 | 11.78 | 50.00 | 89.10 | 77.86 | 88.09 | 87.84 | 44.35 |
| 60 | medium | 414.0 | 15.92 | — | 74.59 | 87.45 | 76.47 | 81.41 | 50.19 |
| 60 | low | 9850.3 | 18.61 | 79.01 | 72.96 | 46.04 | 70.90 | 86.44 | 68.19 |
| 120 | high | 105.0 | 19.56 | 0.00 | 65.72 | 0.00 | 64.27 | 75.88 | 55.45 |
| 120 | medium | 5120.0 | 21.15 | 68.13 | 63.27 | 34.59 | 62.70 | 87.78 | 74.95 |
| 120 | low | 5656.0 | 33.79 | 51.85 | 51.60 | 15.23 | 47.53 | 91.47 | 132.26 |

At 60 minutes U7's high-confidence proxy group has 88.1% accuracy and MAE 11.78 mg/dL, while the low-confidence group has 70.9% accuracy and MAE 18.61 mg/dL. Approximately 90.5% of proxy validation windows are classified low confidence by the development cutoffs. This evidences a risk-ranking signal, alongside calibration shift. Confidence grouping is explanatory and does not filter or discard forecasts.

## Probability calibration and locked alert performance

Low/high probabilities are derived from the calibrated signed residual distribution. Brier score and ECE (ten equally spaced probability bins) are lower-is-better calibration diagnostics. ROC AUC and average precision evaluate event ranking. Evaluation event thresholds remain strict <70/>180. Point-alert policies are unchanged across U1–U5 and U7. The separate U7 locked probability policy applies the development threshold to every validation window, with no confidence-based exclusion.

### Known inputs, probability calibration

| Horizon | Event | Model | Brier | ECE | ROC AUC | Average precision |
| --- | --- | --- | --- | --- | --- | --- |
| 30 | low | P24-R6 | 0.0139 | 0.0102 | 0.982 | 0.644 |
| 30 | low | P26-U7 | 0.0135 | 0.0070 | 0.982 | 0.641 |
| 30 | high | P24-R6 | 0.0328 | 0.0141 | 0.963 | 0.761 |
| 30 | high | P26-U7 | 0.0319 | 0.0123 | 0.964 | 0.760 |
| 60 | low | P24-R6 | 0.0166 | 0.0156 | 0.969 | 0.527 |
| 60 | low | P26-U7 | 0.0161 | 0.0128 | 0.967 | 0.527 |
| 60 | high | P24-R6 | 0.0413 | 0.0156 | 0.948 | 0.712 |
| 60 | high | P26-U7 | 0.0402 | 0.0095 | 0.947 | 0.708 |
| 120 | low | P24-R6 | 0.0243 | 0.0370 | 0.904 | 0.371 |
| 120 | low | P26-U7 | 0.0218 | 0.0314 | 0.900 | 0.367 |
| 120 | high | P24-R6 | 0.0543 | 0.0415 | 0.923 | 0.547 |
| 120 | high | P26-U7 | 0.0451 | 0.0156 | 0.920 | 0.554 |

### Known inputs, locked probability alerts vs point R6

| Horizon | Event | R6 recall % | U7 recall % | R6 precision % | U7 precision % | R6 false | U7 false | R6 missed | U7 missed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 30 | low | 53.33 | 53.33 | 66.15 | 66.15 | 72.3 | 72.3 | 123.7 | 123.7 |
| 30 | high | 66.27 | 66.23 | 67.96 | 67.94 | 239.3 | 239.3 | 258.0 | 258.3 |
| 60 | low | 42.61 | 42.61 | 61.63 | 61.63 | 67.7 | 67.7 | 146.3 | 146.3 |
| 60 | high | 64.59 | 64.59 | 63.49 | 63.49 | 329.0 | 329.0 | 312.7 | 312.7 |
| 120 | low | 39.65 | 39.65 | 49.78 | 49.94 | 105.7 | 105.0 | 159.3 | 159.3 |
| 120 | high | 64.76 | 65.02 | 45.29 | 44.82 | 603.0 | 616.3 | 270.7 | 268.7 |

### Deployment proxy, probability calibration

| Horizon | Event | Model | Brier | ECE | ROC AUC | Average precision |
| --- | --- | --- | --- | --- | --- | --- |
| 30 | low | P24-R6 | 0.0139 | 0.0101 | 0.984 | 0.648 |
| 30 | low | P26-U7 | 0.0135 | 0.0061 | 0.983 | 0.648 |
| 30 | high | P24-R6 | 0.0331 | 0.0147 | 0.963 | 0.761 |
| 30 | high | P26-U7 | 0.0318 | 0.0141 | 0.966 | 0.763 |
| 60 | low | P24-R6 | 0.0175 | 0.0161 | 0.967 | 0.478 |
| 60 | low | P26-U7 | 0.0190 | 0.0243 | 0.950 | 0.466 |
| 60 | high | P24-R6 | 0.0477 | 0.0247 | 0.864 | 0.638 |
| 60 | high | P26-U7 | 0.0438 | 0.0099 | 0.927 | 0.667 |
| 120 | low | P24-R6 | 0.0240 | 0.0354 | 0.883 | 0.305 |
| 120 | low | P26-U7 | 0.0282 | 0.0582 | 0.845 | 0.293 |
| 120 | high | P24-R6 | 0.0813 | 0.0672 | 0.540 | 0.160 |
| 120 | high | P26-U7 | 0.0602 | 0.0151 | 0.799 | 0.271 |

### Deployment proxy, locked probability alerts vs point R6

| Horizon | Event | R6 recall % | U7 recall % | R6 precision % | U7 precision % | R6 false | U7 false | R6 missed | U7 missed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 30 | low | 55.22 | 55.22 | 64.84 | 64.84 | 79.3 | 79.3 | 118.7 | 118.7 |
| 30 | high | 66.27 | 66.27 | 68.02 | 68.17 | 238.7 | 237.0 | 258.0 | 258.0 |
| 60 | low | 43.40 | 43.40 | 55.80 | 55.80 | 87.7 | 87.7 | 144.3 | 144.3 |
| 60 | high | 57.49 | 57.49 | 63.25 | 63.25 | 296.0 | 296.0 | 375.3 | 375.3 |
| 120 | low | 40.78 | 40.78 | 43.37 | 43.49 | 140.7 | 140.0 | 156.3 | 156.3 |
| 120 | high | 17.10 | 19.05 | 27.73 | 33.02 | 343.3 | 298.0 | 636.7 | 621.7 |

At 60 minutes both locked probability decisions reproduce R6's calls for all seeds and modes. They therefore achieve no actual reduction in false or missed readings at the priority horizon. The strongest locked alert result is 120-minute deployment high detection: all three seeds have fewer false highs and missed highs. The probability rule improves recall by 1.95 pp and precision by 5.29 pp on average, with 45.3 fewer false highs and 15 fewer missed highs per seed. Known-input 120-minute high alerts increase false highs by 13.3 while missing two fewer on average. Known-input 30-minute high recall is fractionally lower. Thus the locked probability policy is useful as research evidence for the long-horizon proxy but has mixed transfer across scenarios.

## Retrospective matched-recall comparison

To directly compare ranking independent of operating-point choice, the validation probability scores are ranked with a causal point-glucose tie-break. For each seed, mode, horizon and reference, the retrospective ranking prefix is selected to have exactly the reference's true-positive count. This preserves recall and missed readings by construction. The retrospective cutoff uses validation outcome labels solely to measure false alarms at matched recall. It is a diagnostic and does not replace or modify any locked threshold. The mean false-alarm counts and changes versus R6 and F5+S3 are below; all methods and reference comparisons are in the matched-recall CSV.

### Known inputs

| Horizon | Event | Reference | Matched recall % | Reference false | U7 false | Δ false | Matched missed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 30 | low | P24-R6 | 53.33 | 72.3 | 71.7 | -0.7 | 123.7 |
| 30 | low | F5+S3 | 52.96 | 71.0 | 71.0 | +0.0 | 124.7 |
| 30 | high | P24-R6 | 66.27 | 239.3 | 236.3 | -3.0 | 258.0 |
| 30 | high | F5+S3 | 65.93 | 245.0 | 230.3 | -14.7 | 260.7 |
| 60 | low | P24-R6 | 42.61 | 67.7 | 66.7 | -1.0 | 146.3 |
| 60 | low | F5+S3 | 42.35 | 64.3 | 66.0 | +1.7 | 147.0 |
| 60 | high | P24-R6 | 64.59 | 329.0 | 326.7 | -2.3 | 312.7 |
| 60 | high | F5+S3 | 64.29 | 328.3 | 320.3 | -8.0 | 315.3 |
| 120 | low | P24-R6 | 39.65 | 105.7 | 103.0 | -2.7 | 159.3 |
| 120 | low | F5+S3 | 39.65 | 105.7 | 103.0 | -2.7 | 159.3 |
| 120 | high | P24-R6 | 64.76 | 603.0 | 602.0 | -1.0 | 270.7 |
| 120 | high | F5+S3 | 64.76 | 603.0 | 602.0 | -1.0 | 270.7 |

### Deployment proxy

| Horizon | Event | Reference | Matched recall % | Reference false | U7 false | Δ false | Matched missed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 30 | low | P24-R6 | 55.22 | 79.3 | 78.0 | -1.3 | 118.7 |
| 30 | low | F5+S3 | 54.84 | 78.0 | 75.7 | -2.3 | 119.7 |
| 30 | high | P24-R6 | 66.27 | 238.7 | 237.7 | -1.0 | 258.0 |
| 30 | high | F5+S3 | 65.93 | 245.0 | 231.3 | -13.7 | 260.7 |
| 60 | low | P24-R6 | 43.40 | 87.7 | 85.7 | -2.0 | 144.3 |
| 60 | low | F5+S3 | 43.27 | 84.3 | 84.3 | +0.0 | 144.7 |
| 60 | high | P24-R6 | 57.49 | 296.0 | 293.0 | -3.0 | 375.3 |
| 60 | high | F5+S3 | 57.19 | 295.3 | 284.7 | -10.7 | 378.0 |
| 120 | low | P24-R6 | 40.78 | 140.7 | 137.3 | -3.3 | 156.3 |
| 120 | low | F5+S3 | 40.78 | 140.7 | 137.3 | -3.3 | 156.3 |
| 120 | high | P24-R6 | 17.10 | 343.3 | 261.0 | -82.3 | 636.7 |
| 120 | high | F5+S3 | 17.10 | 343.3 | 261.0 | -82.3 | 636.7 |

At 60 minutes and exact R6 recall, the U7 ranking saves only one false low and 2.3 false highs known, and two false lows and three false highs proxy. At 120 minutes in the deployment proxy, the U7 ranking saves 82.3 false highs per seed at the same achieved R6 recall. The locked operating point already shows a smaller but real improvement on that cohort. These diagnostics distinguish potential alert ranking improvement from the actual prelocked alert behavior.

## Patient results and strict objectives

All point and interval metrics are saved for each patient and seed. The table gives R6 60-minute MAE, U6's mean paired MAE change, and 90% interval coverage/width under R6 and U7. Small patient cohorts are retained in pooled and equal-weight comparisons.

### Known inputs

| Patient | R6 MAE | U6 Δ MAE | R6 coverage / width | U7 coverage / width |
| --- | --- | --- | --- | --- |
| adolescent#003 | 13.43 | -0.0003 | 87.92% / 51.57 | 91.17% / 55.40 |
| adolescent#006 | 16.26 | -0.0002 | 78.93% / 51.57 | 84.68% / 57.01 |
| adult#003 | 16.44 | -0.0003 | 78.53% / 51.57 | 82.18% / 55.54 |
| adult#010 | 13.56 | -0.0002 | 86.63% / 51.57 | 92.67% / 61.18 |
| child#003 | 32.18 | -0.0155 | 42.24% / 51.57 | 46.80% / 57.29 |
| child#010 | 18.73 | +0.0075 | 77.33% / 51.57 | 81.12% / 59.14 |

### Deployment proxy

| Patient | R6 MAE | U6 Δ MAE | R6 coverage / width | U7 coverage / width |
| --- | --- | --- | --- | --- |
| adolescent#003 | 14.75 | -0.0003 | 86.62% / 58.43 | 90.50% / 61.19 |
| adolescent#006 | 18.09 | -0.0002 | 80.24% / 58.43 | 85.41% / 65.62 |
| adult#003 | 18.25 | -0.0003 | 80.13% / 58.43 | 85.87% / 66.77 |
| adult#010 | 16.10 | -0.0003 | 82.97% / 58.43 | 90.27% / 67.20 |
| child#003 | 32.73 | -0.0156 | 49.09% / 58.43 | 52.74% / 68.96 |
| child#010 | 22.43 | +0.0075 | 77.95% / 58.43 | 81.90% / 69.80 |

Original acceptance and low-detection recovery guardrails for point forecasts pass all six seed/mode checks. The stricter point-improvement objective does not pass for any variant against R6 or F5+S3. Alert improvements are separately judged on recall, precision, false and missed counts; U7's 60-minute locked decisions preserve R6 performance without improvement. At 120-minute proxy high detection the locked U7 rule improves both counts on all three seeds. The existing point guardrails do not validate the probability policy for clinical use.

## Recommendation

**Keep frozen Phase 24 R6 as the primary point-forecast model.** U6's confidence-based attenuation has negligible effect and slightly decreases high accuracy. The uncertainty study provides evidence that completed forecast-error history combined with historical glucose, therapy and candidate disagreement can identify higher-risk forecasts. U5 is the strongest scale estimator, and U7 improves interval scores at all three horizons compared with fixed R6 residual intervals. U7's 90% coverage is still below nominal at 60 minutes, especially in the repeatedly exposed validation distribution. Further independent-patient calibration is required before presenting these intervals as calibrated reliability estimates.

**Retain U7 as a separate uncertainty/alert research candidate**, particularly for 120-minute deployment high alerts. The locked rule improves both false and missed highs at that horizon, while its 60-minute decisions are identical to R6. The matched-recall ranking suggests only modest 60-minute potential. The probability outputs and intervals are promising research additions with the point forecasts fully preserved. They require genuine independent-patient evaluation with prespecified coverage and detection criteria before adoption. Keep A0 in production.

## Reproduction and saved evidence

Run `python run_phase26.py develop` with the original local assets and Phase 22 cache, commit its lock, and then run `python run_phase26.py validate`. The matched forecast caches and causal feature cache are verified by SHA-256 and split/checkpoint identities. All 285 relevant automated tests passed, including horizon-specific historical response completion, patient chronology, interval probability coherence, exact matched-recall counts, positive bounded correction and testing exclusion. No datasets, model checkpoints or local prediction arrays were committed.

- [Protocol](phase26_plan.json), [configuration and calibration lock](phase26/validation_lock.json), [validation audit](phase26/validation_audit.json)
- [Historical-indicator audit](phase26/development_indicator_audit.csv), [uncertainty screen](phase26/development_uncertainty_screen.csv), [uncertainty ranking](phase26/development_uncertainty_ranking.csv), [gate screen](phase26/development_gate_screen.csv), [gate ranking](phase26/development_gate_ranking.csv), [locked development probability thresholds](phase26/development_alert_thresholds.csv)
- [Point forecasts by seed and patient](phase26/validation_metrics.csv), [mean/SD](phase26/validation_mean_sd.csv), [paired changes](phase26/validation_changes.csv), [paired mean/SD](phase26/validation_change_mean_sd.csv), [equal-patient metrics](phase26/validation_equal_patient.csv), [confidence gate retention](phase26/validation_gate_retention.csv)
- [Prediction interval metrics](phase26/validation_intervals.csv), [confidence groups](phase26/validation_confidence.csv), [scale quality](phase26/validation_uncertainty_quality.csv), [probability calibration](phase26/validation_probability_metrics.csv), [reliability bins](phase26/validation_probability_reliability.csv), [point and locked probability alerts](phase26/validation_alerts.csv), [matched-recall diagnostics](phase26/validation_matched_recall.csv)
- [Original point guardrails](phase26/validation_guardrails.csv), [strict objective](phase26/validation_strict.csv)
