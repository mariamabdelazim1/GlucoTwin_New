# Phase 21 — Pretrained GRU fine-tuning with physiological features

## Design and original training audit

The frozen production checkpoint A0 is F0 in this experiment. The SHA-256 is `0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac`. Its exact parent checkpoint was verified by SHA-256 against the archived attempt. The parent used a 60-epoch ceiling, 32 actual epochs, selected epoch 22, rate 0.001, batch 2,048 and patience 10. A0 records a 15-epoch fine-tune ceiling, selected epoch 15, minimum 5, patience 5, rate 0.00025, batch 2,048, seed 42, 70 kg and five RK4 substeps. The archived parent implementation verifies AdamW with weight decay 0.00001 and gradient clipping 2. The exact A0 fine-tuning source is unavailable. The existing A1 reconstruction uses equal parts squared and Smooth L1 error normalized by 50 mg/dL, 2× high-target weight, 1× low/normal targets, equal horizon weighting and a 0.0001 log-parameter prior. All arms use this reconstruction, AdamW and natural batches, with a fresh optimizer, constant rate 0.00025, the final scheduled checkpoint and five fixed epochs chosen to conserve computation within A0's verified 15-epoch maximum.

The original mean and scale are copied verbatim from A0 (see the audit JSON). The encoder retains its original four channels (glucose, basal, bolus and carbohydrates), 96 15-minute bins and current origin token, two 64-unit GRU layers and the existing bounded seven-parameter head. New inputs use causal six-hour two-stage retention kernels. IOB separates bolus and completed basal delivery, with a 55-minute kernel; COB uses announced carbohydrate grams with 40- and 80-minute kernels. These are retention proxies. The new channels are standardized using only fit-patient data. The original input connections and all other weights are preserved, with new connections initialized to zero. Initial parameter prediction parity was verified before each fit. All new trains begin independently at frozen A0. Original repeated Q1 alignment, physiology and dose optimizers are preserved.

| Arm | Independent fine-tuning variant |
|---|---|
| F0 | Frozen A0 |
| F1 | Matched four-feature control |
| F2 | IOB |
| F3 | COB |
| F4 | IOB and COB |
| F5 | F4 features with a coefficient of 0.5 on mean squared negative EGP fraction, including replay and forecast boundaries |

One fixed archived patient-disjoint development fold was used for economical configuration selection. Eleven fit patients supplied 23,617 windows and six held-out development patients supplied 12,882 windows. The holdout did not contribute to additional updates or feature normalization. A0 was previously trained using development patients, including the held-out patients. This is a development selection comparison with prior training exposure. The full-development runs use 17 patients and 36,499 windows, and all three seeds (42, 123 and 2026). Each fit used 60 updates in the selection fold or 90 on full development. The original six validation patients contributed 10,881 matched windows, with the existing known-input and deployment-proxy definitions. Testing rows remained unopened.

The research-only dataset hash override remains exploratory. A0 expects `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`; the available original Padova parquet is `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`. The original production verification rejects this mismatch.

## Development selection and training

Selection ranks averaged risk-margin misses across three seeds and both forecast modes before mean low/high accuracy gain, 60- and 120-minute MAE, and negative EGP. F5's feature parent (F4) was locked before its training. The two highest-ranked arms (F4, F5) were locked for pipeline evaluation with the full-development checkpoint hashes at commit `2be14d9` before loading the validation windows. The raw results are included for every arm.

| Arm | Mean margin misses | Low/high gain vs A0 (pp) | Δ60 MAE | Δ120 MAE | Negative EGP Δ (pp) |
| --- | --- | --- | --- | --- | --- |
| F4 | 7.00 | -5.53 | 1.73 | 2.17 | -2.52 |
| F5 | 7.00 | -5.71 | 1.78 | 2.18 | -6.73 |
| F3 | 7.00 | -5.76 | 1.73 | 2.16 | -2.53 |
| F2 | 7.33 | -5.42 | 1.68 | 2.09 | -2.35 |
| F1 | 7.33 | -5.67 | 1.69 | 2.10 | -2.35 |

All 30 fits completed. The local checkpoints are in `outputs/phase21/checkpoints`. Initial parameter maximum absolute difference over the parity samples was 0.
Training times are elapsed per run under concurrent CPU scheduling and therefore include resource contention. Loss values include the physiology penalty for F5.

| Arm | Scope | Updates/seed | Seconds/seed (mean) | Epoch 1 loss | Epoch 5 loss |
| --- | --- | --- | --- | --- | --- |
| F1 | fold1 | 60 | 114.20 | 0.081769 | 0.077718 |
| F1 | full | 90 | 139.88 | 0.079820 | 0.077194 |
| F2 | fold1 | 60 | 106.81 | 0.081977 | 0.077681 |
| F2 | full | 90 | 94.70 | 0.079928 | 0.077137 |
| F3 | fold1 | 60 | 92.96 | 0.081900 | 0.077446 |
| F3 | full | 90 | 100.39 | 0.079812 | 0.076839 |
| F4 | fold1 | 60 | 88.86 | 0.082122 | 0.077439 |
| F4 | full | 90 | 140.77 | 0.079921 | 0.076808 |
| F5 | fold1 | 60 | 137.07 | 0.082640 | 0.077978 |
| F5 | full | 90 | 156.31 | 0.080513 | 0.077355 |

## Frozen pipeline transfer

All raw forecasts use the fitted GRU followed by the unchanged physiological replay. Each selected fitted encoder receives the frozen origin-specific C4/A0 gastric factor bounded at the original tmax_g limits and the frozen P15-G5 residual increments computed from the original completed-forecast ledger. These are transferred corrections with no recalibration. S3 uses the same fitted C4 parameters with frozen EKF settings and counts any invalid-filter fallback. H2 uses the original linear blend with the fitted S3 at 30 minutes and fitted C4 at 60 minutes. Between 60 and 120 minutes the fitted C4 trajectory is progressively blended with the original, frozen A0 trajectory. Every 120-minute predicted value and all endpoint metrics exactly equal A0 for each candidate and seed. The frozen A0, P15-G5, C4, S3 and H2 validation metrics reproduce Phase 20. H2 is a convex blend of output predictions; its physiology summary describes active component simulations.

## Matched validation results

Accuracy uses strict absolute error below 22 mg/dL for actual low (<70) and normal (70–180) glucose and below 30 mg/dL for actual high (>180) glucose. MAE is in mg/dL. The trained models have three seeds. Frozen references have one checkpoint; sample SD is shown for trained models. All range-specific MAE, accuracy, recall, false and missed detections, bias, per-patient metrics and mean/SD are in the CSVs.

### Known future inputs, 30 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 13.78 | 75.47 | 84.97 | 59.48 | 82.94 |
| P15-G5 | 12.61 | 86.04 | 87.25 | 65.23 | 85.67 |
| C4 | 12.44 | 86.04 | 87.26 | 66.80 | 85.79 |
| S3 | 12.30 | 86.79 | 87.65 | 67.19 | 86.19 |
| H2 | 12.30 | 86.79 | 87.65 | 67.19 | 86.19 |
| F1 | 13.75 ± 0.06 | 75.22 ± 0.58 | 84.81 ± 0.32 | 61.18 ± 0.47 | 82.92 ± 0.27 |
| F2 | 13.75 ± 0.06 | 75.47 ± 0.75 | 84.87 ± 0.26 | 61.22 ± 0.27 | 82.98 ± 0.24 |
| F3 | 13.73 ± 0.06 | 75.60 ± 0.95 | 84.94 ± 0.23 | 60.83 ± 0.27 | 83.02 ± 0.22 |
| F4 | 13.73 ± 0.06 | 75.72 ± 0.79 | 84.97 ± 0.25 | 60.74 ± 0.30 | 83.04 ± 0.23 |
| F5 | 13.75 ± 0.05 | 75.09 ± 0.65 | 84.83 ± 0.21 | 60.70 ± 0.40 | 82.90 ± 0.19 |
| F4+C4 | 12.38 ± 0.07 | 86.16 ± 0.44 | 87.24 ± 0.20 | 68.28 ± 0.33 | 85.88 ± 0.17 |
| F4+S3 | 12.24 ± 0.06 | 86.42 ± 0.38 | 87.50 ± 0.13 | 68.93 ± 0.49 | 86.17 ± 0.11 |
| F4+H2 | 12.24 ± 0.06 | 86.42 ± 0.38 | 87.50 ± 0.13 | 68.93 ± 0.49 | 86.17 ± 0.11 |
| F5+C4 | 12.39 ± 0.05 | 86.04 ± 0.38 | 87.19 ± 0.14 | 68.41 ± 0.38 | 85.84 ± 0.11 |
| F5+S3 | 12.25 ± 0.05 | 86.42 ± 0.38 | 87.50 ± 0.07 | 68.89 ± 0.73 | 86.16 ± 0.09 |
| F5+H2 | 12.25 ± 0.05 | 86.42 ± 0.38 | 87.50 ± 0.07 | 68.89 ± 0.73 | 86.16 ± 0.09 |

### Known future inputs, 60 minutes

| Model | MAE | Low % | Normal % | High % | Overall % | Trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- |
| A0 | 17.86 | 62.35 | 75.15 | 46.55 | 72.53 | 16.65 |
| P15-G5 | 16.41 | 73.33 | 77.07 | 53.00 | 75.03 | 15.38 |
| C4 | 16.15 | 73.33 | 77.36 | 54.02 | 75.37 | 15.19 |
| S3 | 16.04 | 74.51 | 77.73 | 54.81 | 75.79 | 15.07 |
| H2 | 16.15 | 73.33 | 77.36 | 54.02 | 75.37 | 15.52 |
| F1 | 17.85 ± 0.06 | 61.83 ± 0.60 | 74.68 ± 0.16 | 47.00 ± 0.30 | 72.13 ± 0.13 | 16.66 ± 0.03 |
| F2 | 17.83 ± 0.07 | 62.09 ± 0.23 | 74.74 ± 0.15 | 46.89 ± 0.23 | 72.18 ± 0.13 | 16.65 ± 0.04 |
| F3 | 17.80 ± 0.07 | 62.22 ± 0.82 | 74.90 ± 0.20 | 47.00 ± 0.30 | 72.34 ± 0.18 | 16.61 ± 0.04 |
| F4 | 17.79 ± 0.07 | 62.22 ± 0.82 | 74.95 ± 0.22 | 46.89 ± 0.23 | 72.37 ± 0.20 | 16.60 ± 0.04 |
| F5 | 17.79 ± 0.05 | 62.09 ± 0.91 | 74.88 ± 0.16 | 47.07 ± 0.40 | 72.33 ± 0.14 | 16.58 ± 0.03 |
| F4+C4 | 16.10 ± 0.13 | 73.46 ± 0.82 | 77.10 ± 0.36 | 55.38 ± 0.00 | 75.26 ± 0.35 | 15.18 ± 0.09 |
| F4+S3 | 15.98 ± 0.12 | 75.16 ± 0.60 | 77.56 ± 0.31 | 56.06 ± 0.49 | 75.76 ± 0.26 | 15.05 ± 0.08 |
| F4+H2 | 16.10 ± 0.13 | 73.46 ± 0.82 | 77.10 ± 0.36 | 55.38 ± 0.00 | 75.26 ± 0.35 | 15.48 ± 0.05 |
| F5+C4 | 16.10 ± 0.11 | 73.33 ± 0.68 | 77.05 ± 0.28 | 55.57 ± 0.35 | 75.22 ± 0.26 | 15.16 ± 0.08 |
| F5+S3 | 15.98 ± 0.10 | 74.90 ± 0.68 | 77.54 ± 0.28 | 56.21 ± 0.35 | 75.74 ± 0.24 | 15.03 ± 0.07 |
| F5+H2 | 16.10 ± 0.11 | 73.33 ± 0.68 | 77.05 ± 0.28 | 55.57 ± 0.35 | 75.22 ± 0.26 | 15.48 ± 0.04 |

### Known future inputs, 120 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 22.80 | 44.32 | 60.87 | 40.23 | 59.01 |
| P15-G5 | 21.57 | 60.23 | 62.74 | 52.47 | 61.95 |
| C4 | 21.40 | 60.23 | 63.05 | 53.52 | 62.31 |
| S3 | 21.33 | 60.98 | 63.22 | 53.52 | 62.49 |
| H2 | 22.80 | 44.32 | 60.87 | 40.23 | 59.01 |
| F1 | 22.84 ± 0.08 | 46.97 ± 2.37 | 60.68 ± 0.56 | 42.75 ± 0.27 | 59.08 ± 0.49 |
| F2 | 22.84 ± 0.09 | 47.22 ± 1.53 | 60.65 ± 0.66 | 42.62 ± 0.38 | 59.05 ± 0.60 |
| F3 | 22.77 ± 0.08 | 47.22 ± 2.52 | 60.93 ± 0.67 | 43.06 ± 0.30 | 59.34 ± 0.58 |
| F4 | 22.75 ± 0.09 | 47.10 ± 2.44 | 60.96 ± 0.69 | 42.97 ± 0.23 | 59.36 ± 0.60 |
| F5 | 22.63 ± 0.07 | 47.35 ± 0.66 | 61.32 ± 0.46 | 43.14 ± 0.54 | 59.69 ± 0.40 |
| F4+C4 | 21.47 ± 0.08 | 61.24 ± 0.79 | 63.07 ± 0.41 | 56.34 ± 0.08 | 62.55 ± 0.36 |
| F4+S3 | 21.38 ± 0.07 | 62.25 ± 0.22 | 63.21 ± 0.37 | 56.29 ± 0.27 | 62.70 ± 0.35 |
| F4+H2 | 22.80 ± 0.00 | 44.32 ± 0.00 | 60.87 ± 0.00 | 40.23 ± 0.00 | 59.01 ± 0.00 |
| F5+C4 | 21.38 ± 0.05 | 61.11 ± 0.22 | 63.29 ± 0.27 | 56.51 ± 0.72 | 62.76 ± 0.27 |
| F5+S3 | 21.29 ± 0.05 | 62.12 ± 0.00 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| F5+H2 | 22.80 ± 0.00 | 44.32 ± 0.00 | 60.87 ± 0.00 | 40.23 ± 0.00 | 59.01 ± 0.00 |

### Deployment proxy, 30 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 13.84 | 76.23 | 84.84 | 59.35 | 82.84 |
| P15-G5 | 12.63 | 86.04 | 87.13 | 65.10 | 85.55 |
| C4 | 12.46 | 86.04 | 87.13 | 66.67 | 85.66 |
| S3 | 12.33 | 87.17 | 87.52 | 67.06 | 86.08 |
| H2 | 12.33 | 87.17 | 87.52 | 67.06 | 86.08 |
| F1 | 13.79 ± 0.04 | 75.85 ± 0.38 | 84.70 ± 0.30 | 61.05 ± 0.47 | 82.82 ± 0.25 |
| F2 | 13.79 ± 0.05 | 75.97 ± 0.58 | 84.76 ± 0.25 | 61.09 ± 0.27 | 82.88 ± 0.23 |
| F3 | 13.77 ± 0.05 | 76.10 ± 0.79 | 84.83 ± 0.20 | 60.70 ± 0.27 | 82.92 ± 0.19 |
| F4 | 13.77 ± 0.05 | 76.10 ± 0.79 | 84.85 ± 0.22 | 60.61 ± 0.30 | 82.94 ± 0.20 |
| F5 | 13.79 ± 0.04 | 75.72 ± 0.44 | 84.73 ± 0.20 | 60.57 ± 0.40 | 82.81 ± 0.18 |
| F4+C4 | 12.39 ± 0.05 | 86.16 ± 0.44 | 87.11 ± 0.17 | 68.15 ± 0.33 | 85.75 ± 0.14 |
| F4+S3 | 12.26 ± 0.04 | 86.79 ± 0.38 | 87.37 ± 0.09 | 68.80 ± 0.49 | 86.05 ± 0.09 |
| F4+H2 | 12.26 ± 0.04 | 86.79 ± 0.38 | 87.37 ± 0.09 | 68.80 ± 0.49 | 86.05 ± 0.09 |
| F5+C4 | 12.40 ± 0.04 | 86.04 ± 0.38 | 87.09 ± 0.12 | 68.28 ± 0.38 | 85.74 ± 0.10 |
| F5+S3 | 12.27 ± 0.04 | 86.79 ± 0.38 | 87.39 ± 0.06 | 68.76 ± 0.73 | 86.06 ± 0.09 |
| F5+H2 | 12.27 ± 0.04 | 86.79 ± 0.38 | 87.39 ± 0.06 | 68.76 ± 0.73 | 86.06 ± 0.09 |

### Deployment proxy, 60 minutes

| Model | MAE | Low % | Normal % | High % | Overall % | Trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- |
| A0 | 19.97 | 63.14 | 71.50 | 41.45 | 68.86 | 19.25 |
| P15-G5 | 18.63 | 74.90 | 73.36 | 45.41 | 71.12 | 18.03 |
| C4 | 18.37 | 74.90 | 73.63 | 46.77 | 71.48 | 17.84 |
| S3 | 18.28 | 76.08 | 74.00 | 47.45 | 71.90 | 17.75 |
| H2 | 18.37 | 74.90 | 73.63 | 46.77 | 71.48 | 18.15 |
| F1 | 19.94 ± 0.03 | 62.61 ± 0.60 | 71.05 ± 0.10 | 41.75 ± 0.17 | 68.48 ± 0.09 | 19.22 ± 0.06 |
| F2 | 19.94 ± 0.04 | 62.88 ± 0.23 | 71.10 ± 0.13 | 41.71 ± 0.17 | 68.52 ± 0.12 | 19.22 ± 0.06 |
| F3 | 19.90 ± 0.04 | 63.01 ± 0.82 | 71.20 ± 0.18 | 41.86 ± 0.17 | 68.63 ± 0.16 | 19.17 ± 0.06 |
| F4 | 19.89 ± 0.04 | 63.01 ± 0.82 | 71.24 ± 0.20 | 41.79 ± 0.11 | 68.66 ± 0.18 | 19.16 ± 0.06 |
| F5 | 19.88 ± 0.03 | 62.88 ± 0.91 | 71.20 ± 0.13 | 41.94 ± 0.29 | 68.63 ± 0.12 | 19.13 ± 0.05 |
| F4+C4 | 18.31 ± 0.08 | 75.03 ± 0.82 | 73.40 ± 0.30 | 48.24 ± 0.11 | 71.40 ± 0.29 | 17.80 ± 0.02 |
| F4+S3 | 18.20 ± 0.08 | 76.73 ± 0.60 | 73.84 ± 0.23 | 48.89 ± 0.13 | 71.88 ± 0.21 | 17.70 ± 0.02 |
| F4+H2 | 18.31 ± 0.08 | 75.03 ± 0.82 | 73.40 ± 0.30 | 48.24 ± 0.11 | 71.40 ± 0.29 | 18.10 ± 0.02 |
| F5+C4 | 18.30 ± 0.07 | 74.90 ± 0.68 | 73.38 ± 0.22 | 48.43 ± 0.33 | 71.39 ± 0.22 | 17.76 ± 0.02 |
| F5+S3 | 18.19 ± 0.06 | 76.47 ± 0.68 | 73.84 ± 0.21 | 49.11 ± 0.35 | 71.90 ± 0.20 | 17.66 ± 0.01 |
| F5+H2 | 18.30 ± 0.07 | 74.90 ± 0.68 | 73.38 ± 0.22 | 48.43 ± 0.33 | 71.39 ± 0.22 | 18.09 ± 0.02 |

### Deployment proxy, 120 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 29.21 | 44.32 | 53.98 | 13.28 | 50.87 |
| P15-G5 | 28.03 | 60.98 | 56.56 | 16.93 | 53.87 |
| C4 | 27.88 | 60.98 | 56.96 | 17.58 | 54.28 |
| S3 | 27.86 | 61.74 | 56.94 | 17.71 | 54.29 |
| H2 | 29.21 | 44.32 | 53.98 | 13.28 | 50.87 |
| F1 | 29.17 ± 0.32 | 47.22 ± 2.58 | 53.97 ± 0.89 | 14.97 ± 0.00 | 51.06 ± 0.75 |
| F2 | 29.20 ± 0.34 | 47.47 ± 1.75 | 53.89 ± 0.98 | 14.89 ± 0.08 | 50.98 ± 0.86 |
| F3 | 29.08 ± 0.34 | 47.35 ± 2.65 | 54.25 ± 0.98 | 15.10 ± 0.13 | 51.32 ± 0.84 |
| F4 | 29.09 ± 0.35 | 47.35 ± 2.65 | 54.24 ± 0.97 | 15.02 ± 0.27 | 51.30 ± 0.82 |
| F5 | 28.94 ± 0.30 | 47.35 ± 0.66 | 54.68 ± 0.71 | 15.15 ± 0.15 | 51.71 ± 0.62 |
| F4+C4 | 27.86 ± 0.24 | 61.99 ± 0.79 | 57.16 ± 0.79 | 18.27 ± 0.08 | 54.53 ± 0.69 |
| F4+S3 | 27.83 ± 0.24 | 63.01 ± 0.22 | 57.05 ± 0.82 | 18.45 ± 0.20 | 54.47 ± 0.72 |
| F4+H2 | 29.21 ± 0.00 | 44.32 ± 0.00 | 53.98 ± 0.00 | 13.28 ± 0.00 | 50.87 ± 0.00 |
| F5+C4 | 27.73 ± 0.20 | 61.87 ± 0.22 | 57.50 ± 0.62 | 18.36 ± 0.26 | 54.85 ± 0.55 |
| F5+S3 | 27.71 ± 0.20 | 62.88 ± 0.00 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| F5+H2 | 29.21 ± 0.00 | 44.32 ± 0.00 | 53.98 ± 0.00 | 13.28 ± 0.00 | 50.87 ± 0.00 |

## Paired 60-minute changes

Accuracy changes are low / normal / high / overall percentage points. Each fitted raw arm is compared with its matched F1 or frozen A0. Each fitted pipeline is compared with its same frozen pipeline and A0. The CSV contains all pairings and all three horizons.

### Known future inputs

| Model | Matched reference | Δ MAE | Δ accuracy vs matched (pp) | Δ accuracy vs A0 (pp) |
| --- | --- | --- | --- | --- |
| F1 | A0 | -0.01 | -0.52 / -0.47 / +0.45 / -0.40 | -0.52 / -0.47 / +0.45 / -0.40 |
| F2 | F1 | -0.01 | +0.26 / +0.06 / -0.11 / +0.05 | -0.26 / -0.41 / +0.34 / -0.35 |
| F3 | F1 | -0.05 | +0.39 / +0.22 / +0.00 / +0.20 | -0.13 / -0.25 / +0.45 / -0.19 |
| F4 | F1 | -0.06 | +0.39 / +0.26 / -0.11 / +0.24 | -0.13 / -0.21 / +0.34 / -0.16 |
| F5 | F1 | -0.06 | +0.26 / +0.20 / +0.08 / +0.19 | -0.26 / -0.27 / +0.53 / -0.20 |
| F4+C4 | C4 | -0.05 | +0.13 / -0.25 / +1.36 / -0.11 | +11.11 / +1.95 / +8.83 / +2.73 |
| F4+S3 | S3 | -0.06 | +0.65 / -0.17 / +1.25 / -0.04 | +12.81 / +2.41 / +9.51 / +3.23 |
| F4+H2 | H2 | -0.05 | +0.13 / -0.25 / +1.36 / -0.11 | +11.11 / +1.95 / +8.83 / +2.73 |
| F5+C4 | C4 | -0.04 | +0.00 / -0.31 / +1.55 / -0.15 | +10.98 / +1.90 / +9.02 / +2.69 |
| F5+S3 | S3 | -0.06 | +0.39 / -0.19 / +1.40 / -0.05 | +12.55 / +2.38 / +9.66 / +3.21 |
| F5+H2 | H2 | -0.04 | +0.00 / -0.31 / +1.55 / -0.15 | +10.98 / +1.90 / +9.02 / +2.69 |

### Deployment proxy

| Model | Matched reference | Δ MAE | Δ accuracy vs matched (pp) | Δ accuracy vs A0 (pp) |
| --- | --- | --- | --- | --- |
| F1 | A0 | -0.03 | -0.52 / -0.44 / +0.30 / -0.39 | -0.52 / -0.44 / +0.30 / -0.39 |
| F2 | F1 | -0.01 | +0.26 / +0.05 / -0.04 / +0.05 | -0.26 / -0.40 / +0.26 / -0.34 |
| F3 | F1 | -0.05 | +0.39 / +0.15 / +0.11 / +0.15 | -0.13 / -0.29 / +0.42 / -0.23 |
| F4 | F1 | -0.06 | +0.39 / +0.19 / +0.04 / +0.18 | -0.13 / -0.25 / +0.34 / -0.20 |
| F5 | F1 | -0.07 | +0.26 / +0.14 / +0.19 / +0.15 | -0.26 / -0.30 / +0.49 / -0.24 |
| F4+C4 | C4 | -0.06 | +0.13 / -0.23 / +1.47 / -0.08 | +11.90 / +1.91 / +6.80 / +2.54 |
| F4+S3 | S3 | -0.07 | +0.65 / -0.16 / +1.43 / -0.01 | +13.59 / +2.34 / +7.44 / +3.02 |
| F4+H2 | H2 | -0.06 | +0.13 / -0.23 / +1.47 / -0.08 | +11.90 / +1.91 / +6.80 / +2.54 |
| F5+C4 | C4 | -0.07 | +0.00 / -0.26 / +1.66 / -0.09 | +11.76 / +1.88 / +6.98 / +2.52 |
| F5+S3 | S3 | -0.09 | +0.39 / -0.16 / +1.66 / +0.00 | +13.33 / +2.35 / +7.66 / +3.04 |
| F5+H2 | H2 | -0.07 | +0.00 / -0.26 / +1.66 / -0.09 | +11.76 / +1.88 / +6.98 / +2.52 |

## Detection, rapid change and physiological validity

Peak timing uses the existing clean early-meal subset and excludes boundary peaks for timing. Counts and magnitude errors are available in the peak CSV. Negative endogenous glucose production (EGP) corresponds to X3 > 1. Each rate is the mean across trained seeds; H2 counts boundaries where a source has positive blend weight.

### Known future inputs

| Model | Low recall % | High recall % | False low / high | Rapid rise / fall MAE | Peak delay min / MAE | Negative EGP % | Invalid glucose / negative state windows |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 25.10 | 39.52 | 34.0 / 269.0 | 50.28 / 28.69 | 15.0 / 29.58 | 11.23 | 0.0 / 0.0 |
| P15-G5 | 37.65 | 58.10 | 58.0 / 305.0 | 39.51 / 24.89 | 15.0 / 25.28 | 11.23 | 0.0 / 0.0 |
| C4 | 37.65 | 60.59 | 58.0 / 280.0 | 36.92 / 24.05 | 15.0 / 24.93 | 11.23 | 0.0 / 0.0 |
| S3 | 40.78 | 60.59 | 65.0 / 294.0 | 37.15 / 24.50 | 15.0 / 24.91 | 11.23 | 0.0 / 0.0 |
| H2 | 37.65 | 60.59 | 58.0 / 280.0 | 36.92 / 24.05 | 10.0 / 27.80 | 11.23 | 0.0 / 0.0 |
| F1 | 25.75 ± 0.82 | 45.30 ± 1.01 | 35.0 / 316.7 | 48.98 / 29.64 | 18.3 / 29.10 | 12.72 | 0.0 / 0.0 |
| F2 | 25.75 ± 0.82 | 44.88 ± 0.62 | 35.3 / 308.0 | 49.01 / 29.51 | 18.3 / 29.15 | 12.74 | 0.0 / 0.0 |
| F3 | 26.01 ± 0.60 | 44.77 ± 0.83 | 35.3 / 301.3 | 49.11 / 29.34 | 16.7 / 29.06 | 12.89 | 0.0 / 0.0 |
| F4 | 26.01 ± 0.60 | 44.47 ± 0.86 | 35.7 / 296.7 | 49.15 / 29.23 | 16.7 / 29.08 | 12.91 | 0.0 / 0.0 |
| F5 | 26.14 ± 0.45 | 45.30 ± 0.90 | 35.0 / 301.7 | 49.03 / 29.56 | 20.0 / 28.90 | 6.30 | 0.0 / 0.0 |
| F4+C4 | 38.82 ± 0.68 | 63.95 ± 0.96 | 61.7 / 316.3 | 35.53 / 24.17 | 15.0 / 24.61 | 12.91 | 0.0 / 0.0 |
| F4+S3 | 41.70 ± 1.13 | 64.10 ± 0.91 | 65.7 / 322.3 | 35.76 / 24.60 | 15.0 / 24.57 | 12.91 | 0.0 / 0.0 |
| F4+H2 | 38.82 ± 0.68 | 63.95 ± 0.96 | 61.7 / 316.3 | 35.53 / 24.17 | 10.0 / 27.51 | 12.75 | 0.0 / 0.0 |
| F5+C4 | 38.56 ± 0.60 | 64.36 ± 0.92 | 59.3 / 319.7 | 35.43 / 24.36 | 15.0 / 24.50 | 6.30 | 0.0 / 0.0 |
| F5+S3 | 42.35 ± 0.68 | 64.29 ± 0.77 | 64.3 / 328.3 | 35.64 / 24.80 | 15.0 / 24.46 | 6.30 | 0.0 / 0.0 |
| F5+H2 | 38.56 ± 0.60 | 64.36 ± 0.92 | 59.3 / 319.7 | 35.43 / 24.36 | 10.0 / 27.45 | 10.57 | 0.0 / 0.0 |

### Deployment proxy

| Model | Low recall % | High recall % | False low / high | Rapid rise / fall MAE | Peak delay min / MAE | Negative EGP % | Invalid glucose / negative state windows |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 25.49 | 37.37 | 46.0 / 245.0 | 63.18 / 28.63 | 20.0 / 70.63 | 9.56 | 0.0 / 0.0 |
| P15-G5 | 38.43 | 51.87 | 76.0 / 277.0 | 55.23 / 24.83 | -10.0 / 68.62 | 9.56 | 0.0 / 0.0 |
| C4 | 38.43 | 54.36 | 76.0 / 250.0 | 52.63 / 23.99 | -10.0 / 68.25 | 9.56 | 0.0 / 0.0 |
| S3 | 41.96 | 54.47 | 84.0 / 263.0 | 52.89 / 24.43 | -10.0 / 68.37 | 9.56 | 0.0 / 0.0 |
| H2 | 38.43 | 54.36 | 76.0 / 250.0 | 52.63 / 23.99 | -20.0 / 69.16 | 9.56 | 0.0 / 0.0 |
| F1 | 26.14 ± 0.82 | 42.66 ± 0.86 | 46.7 / 284.7 | 61.97 / 29.58 | 19.2 / 70.20 | 10.71 | 0.0 / 0.0 |
| F2 | 26.14 ± 0.82 | 42.36 ± 0.49 | 47.0 / 277.0 | 61.99 / 29.45 | 19.2 / 70.24 | 10.73 | 0.0 / 0.0 |
| F3 | 26.41 ± 0.60 | 42.02 ± 0.59 | 48.0 / 270.3 | 62.07 / 29.27 | 16.7 / 70.19 | 10.88 | 0.0 / 0.0 |
| F4 | 26.41 ± 0.60 | 41.79 ± 0.63 | 48.0 / 265.7 | 62.10 / 29.17 | 16.7 / 70.22 | 10.89 | 0.0 / 0.0 |
| F5 | 26.54 ± 0.45 | 42.54 ± 0.69 | 48.0 / 270.7 | 61.97 / 29.49 | 20.0 / 70.18 | 5.22 | 0.0 / 0.0 |
| F4+C4 | 39.61 ± 0.68 | 56.93 ± 0.85 | 80.3 / 281.0 | 51.31 / 24.11 | -10.0 / 67.81 | 10.89 | 0.0 / 0.0 |
| F4+S3 | 42.61 ± 0.91 | 57.04 ± 0.80 | 86.0 / 289.3 | 51.54 / 24.54 | -10.0 / 67.93 | 10.89 | 0.0 / 0.0 |
| F4+H2 | 39.61 ± 0.68 | 56.93 ± 0.85 | 80.3 / 281.0 | 51.31 / 24.11 | -20.0 / 68.87 | 10.89 | 0.0 / 0.0 |
| F5+C4 | 39.35 ± 0.60 | 57.23 ± 0.83 | 77.7 / 285.3 | 51.19 / 24.30 | -11.7 / 67.74 | 5.22 | 0.0 / 0.0 |
| F5+S3 | 43.27 ± 0.60 | 57.19 ± 0.60 | 84.3 / 295.3 | 51.42 / 24.73 | -10.0 / 67.87 | 5.22 | 0.0 / 0.0 |
| F5+H2 | 39.35 ± 0.60 | 57.23 ± 0.83 | 77.7 / 285.3 | 51.19 / 24.30 | -20.0 / 68.80 | 8.90 | 0.0 / 0.0 |

## Guardrails and per-patient evidence

The original Phase 1 guardrails use matched A1 and A0, and the original recovery checks additionally require low-detection recovery. The separate strict objective requires improvement in low and high accuracy at 60 minutes with preservation of normal accuracy, overall MAE, recall, false alarms, 120-minute accuracy/MAE and physiological validity. All data are per-seed in the saved tables.

| Model | Known original/recovery | Known strict | Proxy original/recovery | Proxy strict |
| --- | --- | --- | --- | --- |
| P15-G5 | 3/3; 3/3 | — | 3/3; 3/3 | — |
| C4 | 3/3; 3/3 | — | 3/3; 3/3 | — |
| S3 | 3/3; 3/3 | — | 3/3; 3/3 | — |
| H2 | 3/3; 3/3 | — | 3/3; 3/3 | — |
| F1 | 1/3; 1/3 | 0/3 | 0/3; 0/3 | 0/3 |
| F2 | 1/3; 1/3 | 0/3 | 1/3; 1/3 | 0/3 |
| F3 | 1/3; 1/3 | 0/3 | 0/3; 0/3 | 0/3 |
| F4 | 0/3; 0/3 | 0/3 | 0/3; 0/3 | 0/3 |
| F5 | 1/3; 1/3 | 0/3 | 1/3; 1/3 | 0/3 |
| F4+C4 | 3/3; 3/3 | 0/3 | 3/3; 3/3 | 0/3 |
| F4+S3 | 3/3; 3/3 | 0/3 | 3/3; 3/3 | 0/3 |
| F4+H2 | 3/3; 3/3 | 0/3 | 3/3; 3/3 | 0/3 |
| F5+C4 | 3/3; 3/3 | 0/3 | 3/3; 3/3 | 0/3 |
| F5+S3 | 3/3; 3/3 | 0/3 | 3/3; 3/3 | 0/3 |
| F5+H2 | 3/3; 3/3 | 0/3 | 3/3; 3/3 | 0/3 |

### Known future inputs, per-patient 60-minute MAE

| patient_id | A0 | P15-G5 | C4 | S3 | H2 | F1 | F2 | F3 | F4 | F5 | F4+C4 | F4+S3 | F4+H2 | F5+C4 | F5+S3 | F5+H2 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adolescent#003 | 13.55 | 13.43 | 13.49 | 13.44 | 13.49 | 13.79 | 13.74 | 13.68 | 13.61 | 13.63 | 13.51 | 13.44 | 13.51 | 13.53 | 13.45 | 13.53 |
| adolescent#006 | 16.78 | 16.5 | 16.29 | 16.16 | 16.29 | 16.91 | 16.91 | 16.93 | 16.94 | 16.88 | 16.52 | 16.34 | 16.52 | 16.48 | 16.31 | 16.48 |
| adult#003 | 17.76 | 16.32 | 16.38 | 16.37 | 16.38 | 17.7 | 17.74 | 17.62 | 17.66 | 17.62 | 16.46 | 16.45 | 16.46 | 16.47 | 16.46 | 16.47 |
| adult#010 | 14.01 | 14.07 | 14.07 | 13.69 | 14.07 | 13.92 | 13.89 | 13.87 | 13.86 | 13.91 | 13.92 | 13.53 | 13.92 | 13.98 | 13.59 | 13.98 |
| child#003 | 31.99 | 31.39 | 31.33 | 31.4 | 31.33 | 32.7 | 32.45 | 33.15 | 32.94 | 32.74 | 32.25 | 32.32 | 32.25 | 32.04 | 32.12 | 32.04 |
| child#010 | 26.24 | 20.7 | 19.47 | 19.48 | 19.47 | 25.9 | 25.88 | 25.84 | 25.83 | 25.87 | 18.99 | 19.0 | 18.99 | 18.98 | 18.99 | 18.98 |

### Deployment proxy, per-patient 60-minute MAE

| patient_id | A0 | P15-G5 | C4 | S3 | H2 | F1 | F2 | F3 | F4 | F5 | F4+C4 | F4+S3 | F4+H2 | F5+C4 | F5+S3 | F5+H2 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adolescent#003 | 14.82 | 14.75 | 14.81 | 14.8 | 14.81 | 14.96 | 14.92 | 14.88 | 14.82 | 14.85 | 14.77 | 14.74 | 14.77 | 14.79 | 14.76 | 14.79 |
| adolescent#006 | 18.8 | 18.34 | 18.13 | 18.01 | 18.13 | 18.93 | 18.95 | 18.96 | 18.97 | 18.9 | 18.36 | 18.19 | 18.36 | 18.3 | 18.14 | 18.3 |
| adult#003 | 19.82 | 18.2 | 18.26 | 18.25 | 18.26 | 19.78 | 19.81 | 19.67 | 19.71 | 19.64 | 18.31 | 18.29 | 18.31 | 18.29 | 18.28 | 18.29 |
| adult#010 | 16.53 | 16.6 | 16.6 | 16.24 | 16.6 | 16.45 | 16.44 | 16.41 | 16.4 | 16.42 | 16.48 | 16.11 | 16.48 | 16.49 | 16.13 | 16.49 |
| child#003 | 32.55 | 32.17 | 32.1 | 32.21 | 32.1 | 33.04 | 32.82 | 33.34 | 33.16 | 33.03 | 32.7 | 32.81 | 32.7 | 32.56 | 32.67 | 32.56 |
| child#010 | 29.04 | 24.35 | 23.13 | 23.15 | 23.13 | 28.7 | 28.69 | 28.65 | 28.64 | 28.68 | 22.66 | 22.68 | 22.66 | 22.65 | 22.68 | 22.65 |

## Conclusions and recommendation

**F5+S3 is the strongest new research candidate.** At 60 minutes with known inputs it achieves 15.98 mg/dL MAE, 74.90% low, 77.54% normal, 56.21% high and 75.74% overall accuracy. Against frozen S3, high accuracy improves by 1.40 pp and low by 0.39 pp, with normal accuracy down 0.19 pp. The deployment proxy shows a similar trade-off (+1.66 pp high, +0.39 pp low, −0.16 pp normal, essentially unchanged overall). F5+S3 reduces 120-minute MAE to 21.29 and 27.71 mg/dL in the known and proxy modes and gives the lowest full-trajectory MAE (15.03 and 17.66). F4+S3 has slightly higher low-glucose accuracy and effectively tied 60-minute MAE.

The raw feature arms have small gains over matched F1. F4 reduces known-input 60-minute MAE by 0.06 mg/dL and adds 0.24 pp overall accuracy compared with F1, but remains 0.16 pp below frozen A0 overall accuracy. IOB alone produces practically the same results as F1. COB contributes the larger incremental raw improvement. The F5 penalty approximately halves negative-EGP windows relative to F4 (12.91% to 6.30% known, 10.89% to 5.22% proxy), with no observed nonpositive glucose or negative hidden-state windows. F5+S3 preserves these EGP gains and improves 60-minute rapid-rise MAE, while rapid-fall errors increase slightly. Known-input meal peak delay remains 15 minutes with S3 and F5+S3. Relative to S3, high recall rises from 60.59% to 64.29% known and from 54.47% to 57.19% proxy; mean false highs rise from 294 to 328.3 and from 263 to 295.3, respectively.

Both F4 and F5 pipeline arms pass the existing acceptance and low-detection recovery gates in all three seeds and both modes. None meets every strict safeguard against its matched reference in any seed. In particular, F5+S3 has more false high alerts in all comparisons. Its equal-weight patient known-input 60-minute MAE increases from 18.42 to 18.49 mg/dL versus S3, and the deployment proxy remains 20.44. The pooled improvement is uneven across patients, including increased errors for the small child#003 cohort. In development holdout selection every fine-tuning arm worsened MAE versus pretrained A0. The validation gains are correspondingly modest and should be interpreted in the context of prior A0 patient exposure, reused validation data and the missing exact training objective and dataset.

H2 with F5 increases 60-minute high accuracy versus frozen H2 by 1.55 pp known and 1.66 pp proxy, with small normal/overall accuracy losses. Every 120-minute metric matches frozen A0 exactly. Its full-trajectory MAE is 15.48 and 18.09 mg/dL, higher than F5+S3 on this cohort. The original A0 endpoint is explicitly retained by both fine-tuned H2 variants.

**Recommendation:** retain A0 in production and frozen S3/H2 as research references. Carry F5+S3 forward as a candidate for a strictly locked, genuinely unseen-patient evaluation, with priority given to the false-high alert trade-off, equal-patient benefit and normal accuracy. The observed improvements do not establish a generalization advantage or justify altering dosing.

## Reproduction and saved evidence

Run `python train_phase21.py fit --scope fold1` and `python train_phase21.py fit --scope full` from the research directory using the exact local assets and locked protocol. The staged penalty selection command is `python train_phase21.py penalty` (commit its evidence before fitting F5); the additional arms use `--models F5`. Commit the validation selection lock generated by `python train_phase21.py lock` before `python evaluate_phase21.py`. The original frozen evaluations, checkpoint identities, and H2 anchor tests are verified in the evaluator. The full research and production prediction test suite passed 256 tests. Checkpoints remain local and ignored.

- [A0 audit](phase21/a0_training_audit.json), [protocol](phase21_plan.json), [F5 lock](phase21/penalty_lock.json), [validation lock](phase21/validation_lock.json), [validation audit](phase21/validation_audit.json)
- [Development metrics](phase21/development_metrics.csv), [development ranking](phase21/development_ranking.csv), [training runs](phase21/training_runs.csv), [learning curves](phase21/training_curves.csv)
- [All per-seed and patient metrics](phase21/validation_metrics.csv), [mean/SD](phase21/validation_mean_sd.csv), [equal-patient mean/SD](phase21/validation_equal_patient_mean_sd.csv), [paired mean/SD changes](phase21/validation_change_mean_sd.csv), [per-seed paired changes](phase21/validation_changes.csv)
- [Rapid change and transition cohorts](phase21/validation_cohorts.csv), [meal peaks](phase21/validation_peaks.csv), [physiology](phase21/validation_physiology.csv), [parameter distributions](phase21/validation_parameters.csv), [inference runtime](phase21/validation_runtime.csv)
- [Original guardrails](phase21/validation_guardrails.csv), [strict objective](phase21/validation_strict.csv)
