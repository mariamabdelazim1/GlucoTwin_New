# Phase 24 — Rapid-rise and rapid-fall prediction correction

## Research design and remaining error audit

Phases 14 and 15 showed that historical trend-specific residual correction improved pooled forecasts but could harm low accuracy and detection unless gated. Phase 17 identified rapid excursions and unknown future events as major error sources. Phases 19.1–19.5 investigated retrospective physiological headroom, carbohydrate timing, hidden-state filtering, GRU features and insulin dynamics. In particular, C4/S3 retained a known-input median meal peak delay of 15 minutes; insulin timing and sensitivity refinements did not remove that delay. Phase 21's F5+S3 reduced MAE and negative endogenous glucose production while increasing false-high detections. Phase 22 dynamic model selection failed to consistently beat F5+S3 across horizons. Phase 24 therefore tests local, origin-causal output corrections on that frozen research path. These are new velocity, acceleration, persistence/reversal and timing corrections, distinct from the historical completed-forecast residual ledger in Phases 14–15. All variants are prefixed P24 to distinguish the earlier residual arms.

The six reference paths (A0, C4, S3, H2, F4+S3 and F5+S3) are unchanged, including three original F4/F5 seeds (42, 123 and 2026). The other four references are deterministic. The research reuses the exact hashed Phase 22 cached development and validation arrays. The existing GRU, carbohydrate personalization, S3 replay/EKF, physiological parameters, repeated Q1 alignment and prior residual rules remain frozen. Output corrections start at the observed origin and never enter the physiological simulator or dose optimizers.

The 17 original development patients supplied 36,499 windows. The six original validation patients supplied 10,881 windows for both modes. A0/F4/F5 already had development training exposure; existing research also repeatedly used these validation patients, and the fixed H2 anchors reflect earlier exploratory testing. Disjointness applies to the new correction coefficient fits and held-fold comparisons. The pretrained sources retain their prior exposure. No testing patients were opened. The research-only dataset mismatch remains exploratory: expected SHA-256 `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`, available Padova parquet `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`. The production integrity verifier remains unchanged.

Before correction screening, F5+S3 development forecasts were audited using the previous cohort definitions. Rapid future rise is an actual rate >1 mg/dL/min; rapid fall is ≤−1 mg/dL/min. Recent trends use the historical 15-minute rate. Future-defined cohorts are retrospective diagnostics. Positive signed error indicates overprediction.

| Cohort | Known inputs n | Known inputs MAE / bias | Deployment proxy n | Deployment proxy MAE / bias |
| --- | --- | --- | --- | --- |
| all | 36499 | 12.37 / +1.98 | 36499 | 13.74 / -0.93 |
| rapid_recent_rise | 2755 | 14.91 / +2.98 | 2755 | 15.39 / +1.58 |
| rapid_recent_fall | 2866 | 13.66 / +4.08 | 2866 | 14.47 / +1.92 |
| rapid_future_rise | 1669 | 19.79 / -12.96 | 1669 | 36.44 / -31.88 |
| rapid_future_fall | 620 | 28.05 / +27.68 | 620 | 27.86 / +27.49 |
| normal_to_high | 1464 | 19.69 / -12.95 | 1464 | 31.66 / -26.79 |
| normal_to_low | 1481 | 17.20 / +16.75 | 1481 | 16.65 / +16.15 |
| no_future_events | 31580 | 12.08 / +1.76 | 31580 | 12.08 / +1.76 |
| positive_velocity_gap | 8235 | 13.33 / +3.08 | 8235 | 14.37 / +0.61 |
| negative_velocity_gap | 8880 | 12.81 / +1.28 | 8880 | 14.00 / -0.89 |
| small_velocity_gap | 19383 | 11.77 / +1.84 | 19383 | 13.36 / -1.60 |

Development rapid-fall overprediction was large despite the relatively favorable pooled development MAE. Rapid future rise underprediction was materially worse when future inputs were withheld. Historical fast rises did not imply that the next 60 minutes would be underpredicted. In fact, the positive historical-versus-proxy velocity gap had a positive mean existing bias on development. The available indicators therefore support conservative calibration rather than a blanket extrapolation of every rising or falling trend.

The exact earlier early-meal cohort was reconstructed using only the original split's historical meal timestamps and the cached known controls for retrospective outcome definition. It contained 3,442 development windows (known-input median signed peak delay 10 minutes across seed medians, peak magnitude MAE 16.40 mg/dL; proxy median delay −10 and magnitude MAE 52.76). The original 979-window validation early-meal cohort and all six reference peak metrics reproduced Phase 21.

## Causal correction methods and development lock

Forecast-time inputs are restricted to the cached first twelve historical indicators (current glucose range, slopes over 5/15/30 minutes, 15-minute acceleration, recent announced meals and boluses, causal IOB and COB proxies), observed origin glucose and the frozen deployment-proxy F5+S3 trajectory. The observed CGM slopes and proxy slope/acceleration discrepancies are signed; correction activation and timing shifts use only those indicators. Actual future outcomes enter retrospective completed development residual calibration and evaluation only. The peak warp's activation and time advance are mode-independent; interpolation then acts on the corresponding frozen forecast from each mode.

| Variant | Method |
| --- | --- |
| P24-R1 | Velocity disagreement and historical slope with smooth activation on appreciable historical motion |
| P24-R2 | Acceleration disagreement and observed curvature with separate signed directions |
| P24-R3 | Trend persistence when the 5/15/30-minute rates agree; explicit reversal signal when the most recent rate opposes the preceding 15-minute rate |
| P24-R4 | Velocity correction weighted by historical carb/insulin retention and meal/bolus evidence, attenuated when exposures overlap |
| P24-R5 | Bounded forward time warp of an interior predicted peak, activated by historical rise/meal evidence and the causal proxy's predicted shape |
| P24-R6 | Confidence-gated velocity correction attenuated by inconsistent/reversing history, opposing acceleration, predicted stabilization and potential low glucose |
| P24-R7 | Bounded combination of the best complementary development-selected corrections |

IOB/COB are indirect retention proxies for historical exposure. The physiological simulator retains its frozen insulin action. Each non-warp amplitude is a small ridge regression without intercept, calibrated using clipped (±40 mg/dL) completed residuals and weighted endpoints 0.25/0.60/0.15 at 30/60/120 minutes, across both modes and three seeds. Training labels can receive a 1× or 2× low/high range weight. Each coefficient is bounded to [−1,1]. A cubic envelope begins at zero, peaks at 30 or 60 minutes and decays to zero or 15% of its amplitude at 120. Screening compared strengths 0.5 and 1.0. The warp tests maximum advances of 5/10/15 minutes and confidence minima 0.15/0.40; the monotone smooth time map fixes both origin and terminal time. A 20 mg/dL tanh cap bounds adjustment amplitudes; a uniform window scale maintains positive forecasts if required. The combined family adds the component deltas at strength 0.5 or 0.8 and applies the same final cap.

For each configuration all coefficients were fitted on two archived patient folds and evaluated on the third. The held-fold evidence ranks margin misses against F5+S3, stricter objective misses, mean low/high accuracy gain, 60-minute MAE, rapid-rise/fall MAE and trajectory MAE. The out-of-fold comparisons provide configuration-selection evidence; the locked validation results assess transfer. The three highest-ranked standalone families supplied the pair candidates for R7; each pair reused the disjoint fit coefficients for the same fold. All chosen configurations were refitted on all development patients and committed before validation with frozen cache identities at `b713cc8`. No hyperparameter was changed following validation.

| Variant | Selected settings | Margin misses | Strict misses | Mean low/high gain pp | Δ60 MAE | Δ mean rapid MAE |
| --- | --- | --- | --- | --- | --- | --- |
| P24-R7 | {'components': ['P24-R6', 'P24-R5'], 'strength': 0.8} | 0.00 | 1.78 | 0.11 | -0.03 | -0.25 |
| P24-R6 | {'peak': 30, 'tail': 0.0, 'excursion_weight': 1.0, 'strength': 0.5} | 0.00 | 2.06 | 0.09 | -0.02 | -0.23 |
| P24-R5 | {'advance_minutes': 5, 'min_confidence': 0.15} | 0.00 | 2.11 | 0.09 | -0.01 | -0.08 |
| P24-R4 | {'peak': 30, 'tail': 0.0, 'excursion_weight': 2.0, 'strength': 0.5} | 0.00 | 2.28 | 0.10 | -0.02 | -0.30 |
| P24-R2 | {'peak': 30, 'tail': 0.0, 'excursion_weight': 2.0, 'strength': 0.5} | 0.00 | 2.50 | 0.26 | -0.05 | -0.35 |
| P24-R1 | {'peak': 30, 'tail': 0.0, 'excursion_weight': 1.0, 'strength': 0.5} | 0.00 | 2.61 | 0.14 | -0.03 | -0.31 |
| P24-R3 | {'peak': 30, 'tail': 0.0, 'excursion_weight': 1.0, 'strength': 0.5} | 0.00 | 2.61 | 0.13 | -0.03 | -0.09 |

P24-R7 (P24-R6 plus P24-R5, strength 0.8) was the development recommendation. All fitted amplitude variants selected the 30-minute envelope peak, zero terminal correction and strength 0.5. The peak-warp screen selected only a 5-minute maximum advance. These choices favor conservative short-horizon adjustments. All locked coefficients are retained in the selection JSON.

## Matched validation results

MAE is in mg/dL. Accuracy uses strict absolute error <22 mg/dL for actual low (<70) and normal (70–180) glucose and <30 mg/dL for high (>180). Values are means over the three matched seeds; sample standard deviations are shown for variable paths. All range MAE, accuracy, signed bias, balanced metrics and per-patient outcomes are in CSVs.

### Known inputs, 30 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 13.78 | 75.47 | 84.97 | 59.48 | 82.94 |
| C4 | 12.44 | 86.04 | 87.26 | 66.80 | 85.79 |
| S3 | 12.30 | 86.79 | 87.65 | 67.19 | 86.19 |
| H2 | 12.30 | 86.79 | 87.65 | 67.19 | 86.19 |
| F4+S3 | 12.24 ± 0.06 | 86.42 ± 0.38 | 87.50 ± 0.13 | 68.93 ± 0.49 | 86.17 ± 0.11 |
| F5+S3 | 12.25 ± 0.05 | 86.42 ± 0.38 | 87.50 ± 0.07 | 68.89 ± 0.73 | 86.16 ± 0.09 |
| P24-R1 | 12.20 ± 0.04 | 86.54 ± 0.44 | 87.54 ± 0.02 | 68.76 ± 0.47 | 86.20 ± 0.05 |
| P24-R2 | 12.24 ± 0.04 | 86.42 ± 0.38 | 87.48 ± 0.14 | 69.02 ± 0.35 | 86.16 ± 0.14 |
| P24-R3 | 12.15 ± 0.04 | 86.92 ± 0.44 | 87.64 ± 0.05 | 68.71 ± 0.54 | 86.29 ± 0.07 |
| P24-R4 | 12.16 ± 0.04 | 86.42 ± 0.38 | 87.58 ± 0.07 | 69.28 ± 0.26 | 86.26 ± 0.07 |
| P24-R5 | 12.21 ± 0.05 | 86.42 ± 0.38 | 87.49 ± 0.09 | 70.02 ± 0.40 | 86.24 ± 0.09 |
| P24-R6 | 12.15 ± 0.05 | 86.42 ± 0.38 | 87.67 ± 0.05 | 69.50 ± 0.64 | 86.36 ± 0.06 |
| P24-R7 | 12.14 ± 0.05 | 86.42 ± 0.38 | 87.65 ± 0.06 | 69.98 ± 0.33 | 86.38 ± 0.06 |

### Known inputs, 60 minutes

| Model | MAE | Low % | Normal % | High % | Overall % | Full path MAE |
| --- | --- | --- | --- | --- | --- | --- |
| A0 | 17.86 | 62.35 | 75.15 | 46.55 | 72.53 | 16.65 |
| C4 | 16.15 | 73.33 | 77.36 | 54.02 | 75.37 | 15.19 |
| S3 | 16.04 | 74.51 | 77.73 | 54.81 | 75.79 | 15.07 |
| H2 | 16.15 | 73.33 | 77.36 | 54.02 | 75.37 | 15.52 |
| F4+S3 | 15.98 ± 0.12 | 75.16 ± 0.60 | 77.56 ± 0.31 | 56.06 ± 0.49 | 75.76 ± 0.26 | 15.05 ± 0.08 |
| F5+S3 | 15.98 ± 0.10 | 74.90 ± 0.68 | 77.54 ± 0.28 | 56.21 ± 0.35 | 75.74 ± 0.24 | 15.03 ± 0.07 |
| P24-R1 | 15.93 ± 0.09 | 76.21 ± 0.82 | 77.68 ± 0.29 | 55.76 ± 0.35 | 75.87 ± 0.26 | 15.01 ± 0.06 |
| P24-R2 | 15.94 ± 0.09 | 75.69 ± 0.68 | 77.69 ± 0.27 | 56.02 ± 0.29 | 75.88 ± 0.25 | 15.02 ± 0.06 |
| P24-R3 | 15.91 ± 0.09 | 76.34 ± 0.91 | 77.73 ± 0.31 | 56.17 ± 0.30 | 75.95 ± 0.28 | 14.98 ± 0.06 |
| P24-R4 | 15.93 ± 0.09 | 75.29 ± 0.68 | 77.71 ± 0.27 | 56.02 ± 0.29 | 75.90 ± 0.24 | 15.00 ± 0.07 |
| P24-R5 | 15.98 ± 0.10 | 74.90 ± 0.68 | 77.49 ± 0.28 | 56.21 ± 0.17 | 75.70 ± 0.26 | 15.02 ± 0.07 |
| P24-R6 | 15.90 ± 0.10 | 76.08 ± 0.68 | 77.68 ± 0.29 | 56.44 ± 0.46 | 75.92 ± 0.25 | 14.99 ± 0.07 |
| P24-R7 | 15.92 ± 0.10 | 76.08 ± 0.68 | 77.63 ± 0.28 | 56.51 ± 0.34 | 75.88 ± 0.25 | 14.99 ± 0.07 |

### Known inputs, 120 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 22.80 | 44.32 | 60.87 | 40.23 | 59.01 |
| C4 | 21.40 | 60.23 | 63.05 | 53.52 | 62.31 |
| S3 | 21.33 | 60.98 | 63.22 | 53.52 | 62.49 |
| H2 | 22.80 | 44.32 | 60.87 | 40.23 | 59.01 |
| F4+S3 | 21.38 ± 0.07 | 62.25 ± 0.22 | 63.21 ± 0.37 | 56.29 ± 0.27 | 62.70 ± 0.35 |
| F5+S3 | 21.29 ± 0.05 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| P24-R1 | 21.29 ± 0.05 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| P24-R2 | 21.29 ± 0.05 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| P24-R3 | 21.29 ± 0.05 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| P24-R4 | 21.29 ± 0.05 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| P24-R5 | 21.29 ± 0.05 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| P24-R6 | 21.29 ± 0.05 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| P24-R7 | 21.29 ± 0.05 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |

### Deployment proxy, 30 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 13.84 | 76.23 | 84.84 | 59.35 | 82.84 |
| C4 | 12.46 | 86.04 | 87.13 | 66.67 | 85.66 |
| S3 | 12.33 | 87.17 | 87.52 | 67.06 | 86.08 |
| H2 | 12.33 | 87.17 | 87.52 | 67.06 | 86.08 |
| F4+S3 | 12.26 ± 0.04 | 86.79 ± 0.38 | 87.37 ± 0.09 | 68.80 ± 0.49 | 86.05 ± 0.09 |
| F5+S3 | 12.27 ± 0.04 | 86.79 ± 0.38 | 87.39 ± 0.06 | 68.76 ± 0.73 | 86.06 ± 0.09 |
| P24-R1 | 12.22 ± 0.03 | 86.92 ± 0.44 | 87.42 ± 0.03 | 68.63 ± 0.47 | 86.08 ± 0.06 |
| P24-R2 | 12.26 ± 0.03 | 86.79 ± 0.38 | 87.35 ± 0.11 | 68.89 ± 0.35 | 86.04 ± 0.12 |
| P24-R3 | 12.17 ± 0.03 | 87.30 ± 0.44 | 87.51 ± 0.04 | 68.58 ± 0.54 | 86.18 ± 0.07 |
| P24-R4 | 12.18 ± 0.03 | 86.79 ± 0.38 | 87.45 ± 0.04 | 69.15 ± 0.26 | 86.15 ± 0.05 |
| P24-R5 | 12.23 ± 0.04 | 86.79 ± 0.38 | 87.38 ± 0.07 | 69.89 ± 0.40 | 86.14 ± 0.08 |
| P24-R6 | 12.17 ± 0.04 | 86.79 ± 0.38 | 87.55 ± 0.04 | 69.37 ± 0.64 | 86.25 ± 0.07 |
| P24-R7 | 12.15 ± 0.04 | 86.79 ± 0.38 | 87.54 ± 0.04 | 69.85 ± 0.33 | 86.28 ± 0.06 |

### Deployment proxy, 60 minutes

| Model | MAE | Low % | Normal % | High % | Overall % | Full path MAE |
| --- | --- | --- | --- | --- | --- | --- |
| A0 | 19.97 | 63.14 | 71.50 | 41.45 | 68.86 | 19.25 |
| C4 | 18.37 | 74.90 | 73.63 | 46.77 | 71.48 | 17.84 |
| S3 | 18.28 | 76.08 | 74.00 | 47.45 | 71.90 | 17.75 |
| H2 | 18.37 | 74.90 | 73.63 | 46.77 | 71.48 | 18.15 |
| F4+S3 | 18.20 ± 0.08 | 76.73 ± 0.60 | 73.84 ± 0.23 | 48.89 ± 0.13 | 71.88 ± 0.21 | 17.70 ± 0.02 |
| F5+S3 | 18.19 ± 0.06 | 76.47 ± 0.68 | 73.84 ± 0.21 | 49.11 ± 0.35 | 71.90 ± 0.20 | 17.66 ± 0.01 |
| P24-R1 | 18.16 ± 0.06 | 77.78 ± 0.82 | 73.95 ± 0.22 | 48.70 ± 0.30 | 71.99 ± 0.22 | 17.65 ± 0.02 |
| P24-R2 | 18.16 ± 0.06 | 77.25 ± 0.68 | 73.95 ± 0.17 | 48.92 ± 0.30 | 72.00 ± 0.17 | 17.65 ± 0.02 |
| P24-R3 | 18.13 ± 0.06 | 77.91 ± 0.91 | 74.03 ± 0.23 | 49.11 ± 0.17 | 72.10 ± 0.22 | 17.62 ± 0.02 |
| P24-R4 | 18.14 ± 0.06 | 76.86 ± 0.68 | 74.02 ± 0.20 | 48.96 ± 0.26 | 72.05 ± 0.19 | 17.63 ± 0.02 |
| P24-R5 | 18.19 ± 0.07 | 76.47 ± 0.68 | 73.80 ± 0.21 | 49.11 ± 0.24 | 71.86 ± 0.21 | 17.65 ± 0.01 |
| P24-R6 | 18.12 ± 0.06 | 77.65 ± 0.68 | 74.00 ± 0.22 | 49.38 ± 0.41 | 72.09 ± 0.20 | 17.62 ± 0.02 |
| P24-R7 | 18.14 ± 0.07 | 77.65 ± 0.68 | 73.93 ± 0.22 | 49.45 ± 0.33 | 72.03 ± 0.21 | 17.62 ± 0.01 |

### Deployment proxy, 120 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 29.21 | 44.32 | 53.98 | 13.28 | 50.87 |
| C4 | 27.88 | 60.98 | 56.96 | 17.58 | 54.28 |
| S3 | 27.86 | 61.74 | 56.94 | 17.71 | 54.29 |
| H2 | 29.21 | 44.32 | 53.98 | 13.28 | 50.87 |
| F4+S3 | 27.83 ± 0.24 | 63.01 ± 0.22 | 57.05 ± 0.82 | 18.45 ± 0.20 | 54.47 ± 0.72 |
| F5+S3 | 27.71 ± 0.20 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| P24-R1 | 27.71 ± 0.20 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| P24-R2 | 27.71 ± 0.20 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| P24-R3 | 27.71 ± 0.20 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| P24-R4 | 27.71 ± 0.20 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| P24-R5 | 27.71 ± 0.20 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| P24-R6 | 27.71 ± 0.20 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| P24-R7 | 27.71 ± 0.20 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |

All seven locked corrections exactly preserve every F5+S3 120-minute endpoint in all seeds and both scenarios. The equality was checked directly on all matched cached forecast values, in addition to the endpoint metrics. The original known and proxy F5+S3 MAEs at 120 minutes are 21.29 and 27.71 mg/dL.

## Paired 60-minute improvements and detection

Each accuracy change lists low / normal / high / overall percentage points. Negative MAE delta indicates improvement. All other pairings, patient-level and horizon-level comparisons remain in the paired CSVs.

### Known inputs

| Model | Reference | Δ MAE | Δ L / N / H / All (pp) |
| --- | --- | --- | --- |
| P24-R1 | F5+S3 | -0.04 | +1.31 / +0.14 / -0.45 / +0.12 |
| P24-R1 | S3 | -0.10 | +1.70 / -0.05 / +0.94 / +0.07 |
| P24-R1 | H2 | -0.21 | +2.88 / +0.32 / +1.74 / +0.50 |
| P24-R2 | F5+S3 | -0.04 | +0.78 / +0.15 / -0.19 / +0.14 |
| P24-R2 | S3 | -0.10 | +1.18 / -0.04 / +1.21 / +0.09 |
| P24-R2 | H2 | -0.21 | +2.35 / +0.33 / +2.00 / +0.51 |
| P24-R3 | F5+S3 | -0.07 | +1.44 / +0.19 / -0.04 / +0.20 |
| P24-R3 | S3 | -0.12 | +1.83 / +0.00 / +1.36 / +0.15 |
| P24-R3 | H2 | -0.23 | +3.01 / +0.37 / +2.15 / +0.58 |
| P24-R4 | F5+S3 | -0.05 | +0.39 / +0.18 / -0.19 / +0.15 |
| P24-R4 | S3 | -0.11 | +0.78 / -0.01 / +1.21 / +0.10 |
| P24-R4 | H2 | -0.22 | +1.96 / +0.36 / +2.00 / +0.53 |
| P24-R5 | F5+S3 | +0.00 | +0.00 / -0.04 / +0.00 / -0.04 |
| P24-R5 | S3 | -0.06 | +0.39 / -0.24 / +1.40 / -0.09 |
| P24-R5 | H2 | -0.17 | +1.57 / +0.13 / +2.19 / +0.33 |
| P24-R6 | F5+S3 | -0.08 | +1.18 / +0.14 / +0.23 / +0.17 |
| P24-R6 | S3 | -0.13 | +1.57 / -0.05 / +1.62 / +0.13 |
| P24-R6 | H2 | -0.24 | +2.75 / +0.32 / +2.42 / +0.55 |
| P24-R7 | F5+S3 | -0.06 | +1.18 / +0.09 / +0.30 / +0.13 |
| P24-R7 | S3 | -0.12 | +1.57 / -0.10 / +1.70 / +0.09 |
| P24-R7 | H2 | -0.23 | +2.75 / +0.27 / +2.49 / +0.51 |

| Model | Low recall % | High recall % | False low / high | Missed low / high |
| --- | --- | --- | --- | --- |
| A0 | 25.10 | 39.52 | 34.0 / 269.0 | 191.0 / 534.0 |
| C4 | 37.65 | 60.59 | 58.0 / 280.0 | 159.0 / 348.0 |
| S3 | 40.78 | 60.59 | 65.0 / 294.0 | 151.0 / 348.0 |
| H2 | 37.65 | 60.59 | 58.0 / 280.0 | 159.0 / 348.0 |
| F4+S3 | 41.70 ± 1.13 | 64.10 ± 0.91 | 65.7 / 322.3 | 148.7 / 317.0 |
| F5+S3 | 42.35 ± 0.68 | 64.29 ± 0.77 | 64.3 / 328.3 | 147.0 / 315.3 |
| P24-R1 | 42.88 ± 0.60 | 64.06 ± 0.95 | 69.0 / 325.7 | 145.7 / 317.3 |
| P24-R2 | 42.75 ± 1.18 | 63.72 ± 0.96 | 66.0 / 320.0 | 146.0 / 320.3 |
| P24-R3 | 42.75 ± 0.68 | 64.21 ± 0.88 | 67.3 / 325.0 | 146.0 / 316.0 |
| P24-R4 | 42.61 ± 0.45 | 64.36 ± 0.92 | 65.3 / 332.7 | 146.3 / 314.7 |
| P24-R5 | 42.35 ± 0.68 | 64.63 ± 0.77 | 64.3 / 332.3 | 147.0 / 312.3 |
| P24-R6 | 42.61 ± 0.45 | 64.59 ± 0.83 | 67.7 / 329.0 | 146.3 / 312.7 |
| P24-R7 | 42.61 ± 0.45 | 64.63 ± 0.88 | 67.3 / 332.7 | 146.3 / 312.3 |

### Deployment proxy

| Model | Reference | Δ MAE | Δ L / N / H / All (pp) |
| --- | --- | --- | --- |
| P24-R1 | F5+S3 | -0.03 | +1.31 / +0.11 / -0.42 / +0.09 |
| P24-R1 | S3 | -0.12 | +1.70 / -0.05 / +1.25 / +0.10 |
| P24-R1 | H2 | -0.21 | +2.88 / +0.32 / +1.93 / +0.51 |
| P24-R2 | F5+S3 | -0.03 | +0.78 / +0.11 / -0.19 / +0.10 |
| P24-R2 | S3 | -0.12 | +1.18 / -0.05 / +1.47 / +0.10 |
| P24-R2 | H2 | -0.21 | +2.35 / +0.32 / +2.15 / +0.52 |
| P24-R3 | F5+S3 | -0.06 | +1.44 / +0.18 / -0.00 / +0.20 |
| P24-R3 | S3 | -0.14 | +1.83 / +0.02 / +1.66 / +0.20 |
| P24-R3 | H2 | -0.24 | +3.01 / +0.39 / +2.34 / +0.61 |
| P24-R4 | F5+S3 | -0.05 | +0.39 / +0.17 / -0.15 / +0.15 |
| P24-R4 | S3 | -0.13 | +0.78 / +0.01 / +1.51 / +0.15 |
| P24-R4 | H2 | -0.23 | +1.96 / +0.38 / +2.19 / +0.57 |
| P24-R5 | F5+S3 | +0.00 | +0.00 / -0.04 / -0.00 / -0.04 |
| P24-R5 | S3 | -0.08 | +0.39 / -0.20 / +1.66 / -0.04 |
| P24-R5 | H2 | -0.18 | +1.57 / +0.17 / +2.34 / +0.38 |
| P24-R6 | F5+S3 | -0.07 | +1.18 / +0.15 / +0.26 / +0.19 |
| P24-R6 | S3 | -0.16 | +1.57 / -0.00 / +1.93 / +0.19 |
| P24-R6 | H2 | -0.25 | +2.75 / +0.37 / +2.60 / +0.60 |
| P24-R7 | F5+S3 | -0.06 | +1.18 / +0.09 / +0.34 / +0.13 |
| P24-R7 | S3 | -0.14 | +1.57 / -0.07 / +2.00 / +0.13 |
| P24-R7 | H2 | -0.24 | +2.75 / +0.30 / +2.68 / +0.55 |

| Model | Low recall % | High recall % | False low / high | Missed low / high |
| --- | --- | --- | --- | --- |
| A0 | 25.49 | 37.37 | 46.0 / 245.0 | 190.0 / 553.0 |
| C4 | 38.43 | 54.36 | 76.0 / 250.0 | 157.0 / 403.0 |
| S3 | 41.96 | 54.47 | 84.0 / 263.0 | 148.0 / 402.0 |
| H2 | 38.43 | 54.36 | 76.0 / 250.0 | 157.0 / 403.0 |
| F4+S3 | 42.61 ± 0.91 | 57.04 ± 0.80 | 86.0 / 289.3 | 146.3 / 379.3 |
| F5+S3 | 43.27 ± 0.60 | 57.19 ± 0.60 | 84.3 / 295.3 | 144.7 / 378.0 |
| P24-R1 | 43.66 ± 0.60 | 57.08 ± 0.78 | 89.7 / 293.3 | 143.7 / 379.0 |
| P24-R2 | 43.66 ± 0.99 | 56.96 ± 0.71 | 86.0 / 287.7 | 143.7 / 380.0 |
| P24-R3 | 43.53 ± 0.68 | 57.23 ± 0.62 | 87.3 / 292.3 | 144.0 / 377.7 |
| P24-R4 | 43.40 ± 0.45 | 57.34 ± 0.72 | 85.3 / 299.3 | 144.3 / 376.7 |
| P24-R5 | 43.27 ± 0.60 | 57.53 ± 0.60 | 84.3 / 299.3 | 144.7 / 375.0 |
| P24-R6 | 43.40 ± 0.45 | 57.49 ± 0.66 | 87.7 / 296.0 | 144.3 / 375.3 |
| P24-R7 | 43.40 ± 0.45 | 57.53 ± 0.71 | 87.3 / 299.7 | 144.3 / 375.0 |

## Rapid changes, transitions and peak timing

Future-defined rapid rises/falls and observed glucose transitions are evaluation cohorts only. Each cell reports MAE / signed bias / accuracy. Positive bias means overprediction. Transition timing uses first threshold crossing within 120 minutes and retains undetected crossings. The peak analysis uses the exact 979-window early-meal cohort from Phase 21 and additionally calculates common-interior peak timing changes relative to F5+S3. Boundary peaks are excluded from timing estimates but included in peak magnitude MAE.

### Known inputs, 60-minute cohorts

| Model | Rapid rise | Rapid fall | Normal→high | Normal→low |
| --- | --- | --- | --- | --- |
| A0 | 50.28 / -47.46 / 35.02% | 28.69 / +23.50 / 39.76% | 47.69 / -44.56 / 43.77% | 22.25 / +22.15 / 52.70% |
| C4 | 36.92 / -34.47 / 41.49% | 24.05 / +18.18 / 59.51% | 34.73 / -31.92 / 50.87% | 17.38 / +16.89 / 71.62% |
| S3 | 37.15 / -34.86 / 41.63% | 24.50 / +19.41 / 58.29% | 34.81 / -32.10 / 51.16% | 16.68 / +16.12 / 73.65% |
| H2 | 36.92 / -34.47 / 41.49% | 24.05 / +18.18 / 59.51% | 34.73 / -31.92 / 50.87% | 17.38 / +16.89 / 71.62% |
| F4+S3 | 35.76 / -32.90 / 42.43% | 24.60 / +20.01 / 57.89% | 33.30 / -29.94 / 51.84% | 16.46 / +15.90 / 74.77% |
| F5+S3 | 35.64 / -32.81 / 42.24% | 24.80 / +20.43 / 57.48% | 33.20 / -29.82 / 51.74% | 16.49 / +15.95 / 74.32% |
| P24-R1 | 35.56 / -32.71 / 42.29% | 24.22 / +19.42 / 59.11% | 33.12 / -29.71 / 51.79% | 16.06 / +15.44 / 76.58% |
| P24-R2 | 35.60 / -32.78 / 42.15% | 24.38 / +19.59 / 57.56% | 33.18 / -29.79 / 51.74% | 16.32 / +15.76 / 75.68% |
| P24-R3 | 35.75 / -32.95 / 41.96% | 24.40 / +20.04 / 58.62% | 33.28 / -29.95 / 51.69% | 16.01 / +15.40 / 76.80% |
| P24-R4 | 35.40 / -32.53 / 42.33% | 24.36 / +19.59 / 58.70% | 32.97 / -29.47 / 51.79% | 16.35 / +15.75 / 75.00% |
| P24-R5 | 35.58 / -32.46 / 42.15% | 24.80 / +20.43 / 57.48% | 33.09 / -29.45 / 51.88% | 16.49 / +15.95 / 74.32% |
| P24-R6 | 35.41 / -32.56 / 42.52% | 24.16 / +19.56 / 59.35% | 32.98 / -29.52 / 52.03% | 16.12 / +15.52 / 76.35% |
| P24-R7 | 35.41 / -32.33 / 42.52% | 24.29 / +19.74 / 59.19% | 32.93 / -29.28 / 52.03% | 16.20 / +15.60 / 76.35% |

| Model | Interior pairs | Median delay min | Peak magnitude MAE | Peak magnitude bias | Δ absolute delay on common pairs |
| --- | --- | --- | --- | --- | --- |
| A0 | 434.0 | 15.00 | 29.58 | -18.09 | +0.199 |
| C4 | 450.0 | 15.00 | 24.93 | -11.19 | -0.262 |
| S3 | 450.0 | 15.00 | 24.91 | -11.35 | -0.250 |
| H2 | 592.0 | 10.00 | 27.80 | -16.11 | -3.408 |
| F4+S3 | 451.3 | 15.00 | 24.57 | -9.70 | -0.559 |
| F5+S3 | 436.7 | 15.00 | 24.46 | -9.21 | +0.000 |
| P24-R1 | 437.0 | 15.00 | 24.46 | -9.25 | +0.045 |
| P24-R2 | 436.7 | 15.00 | 24.47 | -9.24 | +0.119 |
| P24-R3 | 437.0 | 15.00 | 24.46 | -9.23 | +0.030 |
| P24-R4 | 437.3 | 15.00 | 24.46 | -9.23 | +0.030 |
| P24-R5 | 436.7 | 15.00 | 24.46 | -9.21 | -0.004 |
| P24-R6 | 436.7 | 15.00 | 24.45 | -9.23 | -0.019 |
| P24-R7 | 436.7 | 15.00 | 24.45 | -9.23 | -0.016 |

| Model | Low missed / median delay | High missed / median delay |
| --- | --- | --- |
| A0 | 462.0 / 32.5 | 902.0 / 5.0 |
| C4 | 372.0 / 30.0 | 636.0 / 5.0 |
| S3 | 362.0 / 25.0 | 632.0 / 5.0 |
| H2 | 425.0 / 5.0 | 758.0 / 5.0 |
| F4+S3 | 346.7 / 25.0 | 595.0 / 5.0 |
| F5+S3 | 347.3 / 25.0 | 587.3 / 5.0 |
| P24-R1 | 345.3 / 20.0 | 591.3 / 5.0 |
| P24-R2 | 342.3 / 22.5 | 586.3 / 5.0 |
| P24-R3 | 345.7 / 21.7 | 590.3 / 5.0 |
| P24-R4 | 347.0 / 25.0 | 585.7 / 5.0 |
| P24-R5 | 347.3 / 25.0 | 587.3 / 5.0 |
| P24-R6 | 347.3 / 25.0 | 586.0 / 5.0 |
| P24-R7 | 347.3 / 25.0 | 588.0 / 5.0 |

### Deployment proxy, 60-minute cohorts

| Model | Rapid rise | Rapid fall | Normal→high | Normal→low |
| --- | --- | --- | --- | --- |
| A0 | 63.18 / -60.72 / 29.11% | 28.63 / +23.42 / 40.00% | 57.89 / -54.68 / 37.25% | 22.05 / +21.94 / 53.38% |
| C4 | 52.63 / -50.49 / 32.07% | 23.99 / +18.03 / 59.76% | 46.86 / -44.09 / 41.59% | 17.10 / +16.60 / 72.30% |
| S3 | 52.89 / -50.88 / 32.07% | 24.43 / +19.27 / 58.78% | 46.94 / -44.27 / 41.74% | 16.39 / +15.83 / 74.32% |
| H2 | 52.63 / -50.49 / 32.07% | 23.99 / +18.03 / 59.76% | 46.86 / -44.09 / 41.59% | 17.10 / +16.60 / 72.30% |
| F4+S3 | 51.54 / -49.05 / 32.96% | 24.54 / +19.85 / 58.37% | 45.51 / -42.22 / 42.66% | 16.17 / +15.60 / 75.45% |
| F5+S3 | 51.42 / -48.95 / 33.01% | 24.73 / +20.27 / 57.97% | 45.40 / -42.10 / 42.66% | 16.19 / +15.65 / 75.00% |
| P24-R1 | 51.35 / -48.85 / 33.10% | 24.16 / +19.25 / 59.59% | 45.33 / -41.99 / 42.75% | 15.77 / +15.14 / 77.25% |
| P24-R2 | 51.39 / -48.91 / 33.01% | 24.31 / +19.42 / 58.05% | 45.39 / -42.06 / 42.66% | 16.02 / +15.47 / 76.35% |
| P24-R3 | 51.54 / -49.09 / 32.91% | 24.33 / +19.87 / 59.11% | 45.48 / -42.23 / 42.66% | 15.73 / +15.10 / 77.48% |
| P24-R4 | 51.18 / -48.66 / 33.15% | 24.30 / +19.42 / 59.19% | 45.17 / -41.75 / 42.75% | 16.06 / +15.46 / 75.68% |
| P24-R5 | 51.35 / -48.60 / 32.91% | 24.73 / +20.27 / 57.97% | 45.29 / -41.72 / 42.80% | 16.19 / +15.65 / 75.00% |
| P24-R6 | 51.20 / -48.69 / 33.33% | 24.09 / +19.39 / 60.08% | 45.18 / -41.80 / 43.00% | 15.83 / +15.22 / 77.03% |
| P24-R7 | 51.18 / -48.47 / 33.33% | 24.22 / +19.57 / 59.67% | 45.13 / -41.55 / 43.00% | 15.90 / +15.31 / 77.03% |

| Model | Interior pairs | Median delay min | Peak magnitude MAE | Peak magnitude bias | Δ absolute delay on common pairs |
| --- | --- | --- | --- | --- | --- |
| A0 | 134.0 | 20.00 | 70.63 | -67.10 | +8.785 |
| C4 | 318.0 | -10.00 | 68.25 | -64.54 | +0.106 |
| S3 | 318.0 | -10.00 | 68.37 | -64.69 | +0.293 |
| H2 | 418.0 | -20.00 | 69.16 | -65.65 | +1.142 |
| F4+S3 | 319.3 | -10.00 | 67.93 | -63.98 | -0.140 |
| F5+S3 | 323.7 | -10.00 | 67.87 | -63.89 | +0.000 |
| P24-R1 | 320.7 | -10.00 | 67.95 | -64.00 | +0.026 |
| P24-R2 | 319.0 | -6.67 | 67.97 | -64.00 | -0.354 |
| P24-R3 | 320.3 | -10.00 | 67.92 | -63.96 | +0.068 |
| P24-R4 | 321.3 | -10.83 | 67.90 | -63.94 | +0.047 |
| P24-R5 | 323.7 | -10.00 | 67.87 | -63.89 | -0.057 |
| P24-R6 | 322.0 | -10.00 | 67.88 | -63.93 | +0.000 |
| P24-R7 | 322.3 | -10.00 | 67.88 | -63.92 | -0.052 |

| Model | Low missed / median delay | High missed / median delay |
| --- | --- | --- |
| A0 | 459.0 / 35.0 | 1231.0 / 5.0 |
| C4 | 366.0 / 30.0 | 1094.0 / 5.0 |
| S3 | 356.0 / 25.0 | 1094.0 / 10.0 |
| H2 | 422.0 / 5.0 | 1110.0 / 5.0 |
| F4+S3 | 339.0 / 25.8 | 1074.7 / 5.0 |
| F5+S3 | 339.3 / 27.5 | 1071.0 / 5.0 |
| P24-R1 | 337.3 / 20.8 | 1075.0 / 5.0 |
| P24-R2 | 334.3 / 24.2 | 1070.0 / 5.0 |
| P24-R3 | 337.7 / 25.0 | 1074.0 / 5.0 |
| P24-R4 | 339.0 / 25.0 | 1069.3 / 5.0 |
| P24-R5 | 339.3 / 27.5 | 1071.0 / 5.0 |
| P24-R6 | 339.3 / 25.0 | 1069.7 / 5.0 |
| P24-R7 | 339.3 / 25.0 | 1071.7 / 5.0 |

## Smoothness, activation and physiological validity

The large-step diagnostic threshold is the 99.9th percentile of observed development five-minute increments (25.55 mg/dL). All forecast values remained finite and positive. Physiological validity describes the parent simulation only; all correction variants inherit F5+S3's EGP rates and preserved hidden states. An output correction is counted as activated when its absolute magnitude is greater than 0.1 mg/dL at the indicated endpoint. All-patient and patient-level activation reports are saved.

### Known inputs

| Model | 60m activated % | 60m mean abs Δ | Velocity MAE | Acceleration MAE | Large steps | Max correction step | Max absolute correction | Invalid windows |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| F5+S3 | — | 0.00 | 0.628 | 0.1007 | 4.33 | 0.00 | 0.00 | 0.00 |
| P24-R1 | 40.42 | 0.31 | 0.627 | 0.1007 | 5.00 | 1.65 | 6.71 | 0.00 |
| P24-R2 | 48.92 | 0.36 | 0.628 | 0.1007 | 4.67 | 2.05 | 8.23 | 0.00 |
| P24-R3 | 28.69 | 0.25 | 0.627 | 0.1008 | 4.67 | 2.95 | 11.46 | 0.00 |
| P24-R4 | 32.74 | 0.26 | 0.627 | 0.1007 | 5.00 | 1.80 | 7.29 | 0.00 |
| P24-R5 | 6.80 | 0.08 | 0.627 | 0.1008 | 5.00 | 2.93 | 9.02 | 0.00 |
| P24-R6 | 17.22 | 0.19 | 0.627 | 0.1007 | 5.00 | 2.90 | 11.30 | 0.00 |
| P24-R7 | 19.94 | 0.20 | 0.626 | 0.1007 | 5.00 | 2.34 | 9.71 | 0.00 |

### Deployment proxy

| Model | 60m activated % | 60m mean abs Δ | Velocity MAE | Acceleration MAE | Large steps | Max correction step | Max absolute correction | Invalid windows |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| F5+S3 | — | 0.00 | 0.660 | 0.1008 | 3.33 | 0.00 | 0.00 | 0.00 |
| P24-R1 | 40.42 | 0.31 | 0.660 | 0.1008 | 4.00 | 1.65 | 6.71 | 0.00 |
| P24-R2 | 48.92 | 0.36 | 0.660 | 0.1008 | 3.67 | 2.05 | 8.23 | 0.00 |
| P24-R3 | 28.69 | 0.25 | 0.659 | 0.1008 | 3.67 | 2.95 | 11.46 | 0.00 |
| P24-R4 | 32.74 | 0.26 | 0.659 | 0.1008 | 4.00 | 1.80 | 7.29 | 0.00 |
| P24-R5 | 6.79 | 0.08 | 0.659 | 0.1008 | 4.00 | 2.93 | 9.02 | 0.00 |
| P24-R6 | 17.22 | 0.19 | 0.659 | 0.1008 | 4.00 | 2.90 | 11.30 | 0.00 |
| P24-R7 | 19.93 | 0.20 | 0.659 | 0.1008 | 4.00 | 2.34 | 9.71 | 0.00 |

The correction bound was verified over all arrays and seeds. Known-input R6 mean per-seed maximum absolute correction is 11.30 mg/dL, with a mean maximum added five-minute step of 2.90 mg/dL. Observed activation at 60 minutes was 17.22% of windows; just 5.99% exceeded 1 mg/dL of adjustment. The same activation rates hold in the proxy because R6 uses the same causal indicators. R5 activated approximately 6.8% at 60 minutes. H2 and the other references are unchanged. Cached forecast arrays were reused exactly for both cohorts. Only small historical event slices were reconstructed from the original split for the peak cohort, without new model rollout or checkpoint training.

## Per-patient results and acceptance

Per-patient changes average the matched three seeds. Equal-weight patient metrics are available. All variants satisfy the original A0/A1 acceptance and low-recall recovery checks in all six seed/mode comparisons. No variant meets the full strict no-worsening objective against F5+S3, S3 or H2 in any seed. For R6, every individual strict check versus F5+S3 passes across all seeds and modes except the false-alarm guard.

### Known inputs, 60-minute per-patient MAE

| patient_id | A0 | C4 | S3 | H2 | F4+S3 | F5+S3 | P24-R1 | P24-R2 | P24-R3 | P24-R4 | P24-R5 | P24-R6 | P24-R7 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adolescent#003 | 13.55 | 13.49 | 13.44 | 13.49 | 13.44 | 13.45 | 13.39 | 13.38 | 13.4 | 13.43 | 13.45 | 13.43 | 13.44 |
| adolescent#006 | 16.78 | 16.29 | 16.16 | 16.29 | 16.34 | 16.31 | 16.29 | 16.27 | 16.22 | 16.27 | 16.31 | 16.26 | 16.27 |
| adult#003 | 17.76 | 16.38 | 16.37 | 16.38 | 16.45 | 16.46 | 16.49 | 16.49 | 16.43 | 16.45 | 16.48 | 16.44 | 16.45 |
| adult#010 | 14.01 | 14.07 | 13.69 | 14.07 | 13.53 | 13.59 | 13.54 | 13.56 | 13.52 | 13.54 | 13.61 | 13.56 | 13.58 |
| child#003 | 31.99 | 31.33 | 31.4 | 31.33 | 32.32 | 32.12 | 32.13 | 31.94 | 32.07 | 32.1 | 32.33 | 32.18 | 32.34 |
| child#010 | 26.24 | 19.47 | 19.48 | 19.47 | 19.0 | 18.99 | 18.85 | 18.9 | 18.91 | 18.83 | 18.95 | 18.73 | 18.74 |

### Deployment proxy, 60-minute per-patient MAE

| patient_id | A0 | C4 | S3 | H2 | F4+S3 | F5+S3 | P24-R1 | P24-R2 | P24-R3 | P24-R4 | P24-R5 | P24-R6 | P24-R7 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adolescent#003 | 14.82 | 14.81 | 14.8 | 14.81 | 14.74 | 14.76 | 14.72 | 14.7 | 14.71 | 14.74 | 14.76 | 14.75 | 14.75 |
| adolescent#006 | 18.8 | 18.13 | 18.01 | 18.13 | 18.19 | 18.14 | 18.13 | 18.11 | 18.06 | 18.11 | 18.14 | 18.09 | 18.1 |
| adult#003 | 19.82 | 18.26 | 18.25 | 18.26 | 18.29 | 18.28 | 18.31 | 18.31 | 18.25 | 18.27 | 18.29 | 18.25 | 18.26 |
| adult#010 | 16.53 | 16.6 | 16.24 | 16.6 | 16.11 | 16.13 | 16.1 | 16.11 | 16.07 | 16.09 | 16.15 | 16.1 | 16.12 |
| child#003 | 32.55 | 32.1 | 32.21 | 32.1 | 32.81 | 32.67 | 32.71 | 32.52 | 32.63 | 32.66 | 32.89 | 32.73 | 32.89 |
| child#010 | 29.04 | 23.13 | 23.15 | 23.13 | 22.68 | 22.68 | 22.55 | 22.6 | 22.6 | 22.52 | 22.63 | 22.43 | 22.44 |

## Conclusions and recommendation

**P24-R6 (confidence-gated trend correction) is the strongest new candidate.** On known-input validation it improves 60-minute MAE from 15.98 to 15.90 mg/dL and low/normal/high/overall accuracy by +1.18/+0.14/+0.23/+0.17 pp versus F5+S3. The proxy improves MAE from 18.19 to 18.12 mg/dL with +1.18/+0.15/+0.26/+0.19 pp. At 30 minutes, MAE improves from 12.25 to 12.15 known and 12.27 to 12.17 proxy, and the original 120-minute endpoint is preserved exactly. Known-input rapid-rise MAE falls from 35.64 to 35.41 and rapid-fall MAE from 24.80 to 24.16 mg/dL. The proxy gives similar reductions from 51.42 to 51.20 and 24.73 to 24.09. Both normal-to-high and normal-to-low transition MAEs improve. The largest remaining error is the substantial rapid-rise underprediction, especially when future inputs are unknown.

R6 also improves mean 60-minute MAE in five of six validation patients in both modes. Equal-weight patient MAE improves from 18.49 to 18.43 known and from 20.44 to 20.39 proxy. The small child#003 cohort worsens by approximately 0.06 mg/dL in both modes. R3 achieves the lowest whole-path MAE (14.98 known, 17.62 proxy) and highest low/overall 60-minute accuracy among the new paths, but its known-input high accuracy is slightly lower than F5+S3 and its rapid-rise MAE worsens. R7, the development-selected combination, achieves the highest 60-minute high accuracy (56.51% known, 49.45% proxy), but R6 has better normal/overall accuracy, lower 60-minute MAE and fewer false highs. The combined approach adds little beyond the simpler gate.

The R5 timing correction did not remove the peak delay: known-input median delay stays 15 minutes in every new arm, including R7. R5's common-pair known-input timing gain is only 0.004 minutes on average, and its 60-minute overall MAE worsens slightly. Development selected a 5-minute maximum advance despite testing 10 and 15 minutes. A fixed output warp therefore provides little evidence of resolving the underlying timing limitation.

R6 increases mean low recall by 0.26 pp known / 0.13 pp proxy and high recall by 0.30 pp in both modes. However, average 60-minute false lows increase by 3.33 and false highs by 0.67 in both modes versus F5+S3. All original guardrails pass across each seed, but the stricter false-alarm condition fails in all six matched comparisons. Since the improvements are small and the same development and validation patients were previously exposed, **retain A0 in production and retain P24-R6 as a new research candidate alongside frozen F5+S3**. Independent-patient evaluation should decide whether the incremental accuracy improvements transfer and whether false alerts can be contained. The correction does not address uncertainty from unannounced future inputs or establish better physiological timing.

## Reproduction and saved evidence

From the research directory, run `python run_phase24.py develop` against the verified Phase 22 cache and original local Padova assets. Commit the resulting validation lock before running `python run_phase24.py validate`. All 273 research and production prediction automated tests passed, including historical-feature isolation, held-patient calibration exclusion, reversal gating, peak time-map validity, positivity, correction bounds and testing-cache rejection. No dataset or model binary was committed.

- [Protocol](phase24_plan.json), [locked configurations](phase24/validation_lock.json), [validation audit](phase24/validation_audit.json)
- [Development error audit](phase24/development_error_audit.csv), [peak audit](phase24/development_peak_audit.csv), [patient folds](phase24/development_folds.csv), [screen](phase24/development_screen.csv), [ranking](phase24/development_ranking.csv)
- [Validation endpoints and patient results](phase24/validation_metrics.csv), [mean/SD](phase24/validation_mean_sd.csv), [equal-patient metrics](phase24/validation_equal_patient.csv), [paired changes](phase24/validation_changes.csv), [paired mean/SD](phase24/validation_change_mean_sd.csv)
- [Rapid rise/fall and transition cohorts](phase24/validation_cohorts.csv), [peaks](phase24/validation_peaks.csv), [crossing timing](phase24/validation_crossings.csv), [smoothness](phase24/validation_smoothness.csv), [activation](phase24/validation_activation.csv), [physiological validity](phase24/validation_physiology.csv), [runtime](phase24/validation_runtime.csv)
- [Original guardrails](phase24/validation_guardrails.csv), [strict objective](phase24/validation_strict.csv)
