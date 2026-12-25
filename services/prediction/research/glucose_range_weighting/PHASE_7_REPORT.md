# Phase 7 — personalized carbohydrate absorption timing

Development locked **14 days** of history with correction strength **0.25**. Against R3, known-input 60-minute accuracy changed by **+4.05 pp low, +1.02 pp normal, +1.25 pp high and +1.11 pp overall**. Absolute P7 accuracy was 60.78% / 76.91% / 52.93% / 74.59% in that order.

Retain frozen A0 in production and R3 as the research comparator.

## Development selection and causal calibration

The screen covered 17 development patients, 36,499 windows per seed and mode, and 10,710 eligible meals. The selected configuration passed 6/6 R3-relative screen checks.

Screen deltas are seed and mode means versus matched R3. Balanced accuracy changes are in percentage points.

|   lookback_days |   strength |   screen_pass_count |   normal_preserved_count |   balanced_accuracy_pp |   balanced_mae_delta_mean |
|----------------:|-----------:|--------------------:|-------------------------:|-----------------------:|--------------------------:|
|              14 |       0.25 |                   6 |                        6 |                  0.09  |                    -0.021 |
|              14 |       0.5  |                   6 |                        6 |                  0.019 |                    -0.028 |
|               3 |       0.25 |                   3 |                        6 |                  0.076 |                    -0.006 |
|               7 |       0.25 |                   2 |                        6 |                  0.082 |                    -0.017 |
|               3 |       0.5  |                   2 |                        6 |                  0.012 |                     0.012 |
|              14 |       1    |                   2 |                        5 |                 -0.108 |                     0.005 |
|               7 |       0.5  |                   1 |                        6 |                  0.062 |                    -0.015 |
|               7 |       1    |                   0 |                        6 |                 -0.043 |                     0.032 |
|               3 |       1    |                   0 |                        0 |                 -0.189 |                     0.114 |

Validation reused six patients and 10,881 windows. The 3,226 eligible meals were only available after their 120-minute responses ended. Past-meal coverage was 99.41% across seeds and 85.08% of origins received nonidentity corrections. The latest eligible response can end at the forecast origin once its CGM observation is available. The minimum observed gap was 0 minutes. Repeated Q1 alignment and original bounds were preserved. A0 and R3 reproduced archived benchmarks. The existing research-only dataset hash override was retained and testing patients were excluded.

## Matched validation forecasts

MAE is in mg/dL. Accuracy and recall are percentages. R3 and P7 show means ± sample SD across seeds 42, 123 and 2026. A0 is frozen. Delta columns list low / normal / high / overall accuracy, then low / high recall. Accuracy uses strict absolute errors below 22 mg/dL in low and normal glucose and below 30 mg/dL in high glucose.

### Known future inputs at 30 minutes

| Model   | Low accuracy   | Normal accuracy   | High accuracy   | Overall accuracy   | Low MAE      | Normal MAE   | High MAE     | Overall MAE   | Low recall   | High recall   | Δ rates vs A0 (pp)                            | Δ rates vs R3 (pp)                            |
|:--------|:---------------|:------------------|:----------------|:-------------------|:-------------|:-------------|:-------------|:--------------|:-------------|:--------------|:----------------------------------------------|:----------------------------------------------|
| A0      | 75.47          | 84.97             | 59.48           | 82.94              | 15.24        | 12.19        | 33.76        | 13.78         | 38.87        | 55.56         | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00 | +2.39 / -0.06 / -2.61 / -0.18 / -0.25 / -1.39 |
| R3      | 73.08 ± 0.44   | 85.02 ± 0.25      | 62.09 ± 0.35    | 83.12 ± 0.21       | 16.01 ± 0.11 | 12.15 ± 0.07 | 30.43 ± 0.34 | 13.53 ± 0.04  | 39.12 ± 0.22 | 56.95 ± 1.11  | -2.39 / +0.06 / +2.61 / +0.18 / +0.25 / +1.39 | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00 |
| P7      | 74.97 ± 0.58   | 85.70 ± 0.20      | 63.79 ± 0.52    | 83.90 ± 0.15       | 15.31 ± 0.11 | 11.97 ± 0.06 | 28.36 ± 0.34 | 13.20 ± 0.03  | 39.62 ± 0.38 | 58.69 ± 0.52  | -0.50 / +0.73 / +4.31 / +0.96 / +0.75 / +3.14 | +1.89 / +0.68 / +1.70 / +0.78 / +0.50 / +1.74 |

### Known future inputs at 60 minutes

| Model   | Low accuracy   | Normal accuracy   | High accuracy   | Overall accuracy   | Low MAE      | Normal MAE   | High MAE     | Overall MAE   | Low recall   | High recall   | Δ rates vs A0 (pp)                             | Δ rates vs R3 (pp)                             |
|:--------|:---------------|:------------------|:----------------|:-------------------|:-------------|:-------------|:-------------|:--------------|:-------------|:--------------|:-----------------------------------------------|:-----------------------------------------------|
| A0      | 62.35          | 75.15             | 46.55           | 72.53              | 19.99        | 15.37        | 44.73        | 17.86         | 25.10        | 39.52         | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00  | +5.62 / -0.74 / -5.13 / -0.95 / +0.13 / -12.38 |
| R3      | 56.73 ± 0.60   | 75.89 ± 0.37      | 51.68 ± 0.43    | 73.48 ± 0.30       | 21.82 ± 0.18 | 15.17 ± 0.14 | 37.70 ± 0.44 | 17.15 ± 0.08  | 24.97 ± 0.60 | 51.91 ± 1.25  | -5.62 / +0.74 / +5.13 / +0.95 / -0.13 / +12.38 | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00  |
| P7      | 60.78 ± 0.00   | 76.91 ± 0.36      | 52.93 ± 0.74    | 74.59 ± 0.27       | 20.18 ± 0.18 | 14.83 ± 0.12 | 33.96 ± 0.45 | 16.50 ± 0.07  | 30.46 ± 0.23 | 55.95 ± 1.49  | -1.57 / +1.76 / +6.38 / +2.06 / +5.36 / +16.42 | +4.05 / +1.02 / +1.25 / +1.11 / +5.49 / +4.04  |

### Known future inputs at 120 minutes

| Model   | Low accuracy   | Normal accuracy   | High accuracy   | Overall accuracy   | Low MAE      | Normal MAE   | High MAE     | Overall MAE   | Low recall   | High recall   | Δ rates vs A0 (pp)                              | Δ rates vs R3 (pp)                              |
|:--------|:---------------|:------------------|:----------------|:-------------------|:-------------|:-------------|:-------------|:--------------|:-------------|:--------------|:------------------------------------------------|:------------------------------------------------|
| A0      | 44.32          | 60.87             | 40.23           | 59.01              | 29.40        | 20.84        | 45.61        | 22.80         | 14.02        | 40.76         | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00   | +4.92 / -2.61 / -12.85 / -3.15 / +1.14 / -22.96 |
| R3      | 39.39 ± 0.38   | 63.48 ± 0.76      | 53.08 ± 0.85    | 62.16 ± 0.65       | 31.78 ± 0.40 | 20.10 ± 0.28 | 35.98 ± 0.32 | 21.50 ± 0.23  | 12.88 ± 0.00 | 63.72 ± 0.85  | -4.92 / +2.61 / +12.85 / +3.15 / -1.14 / +22.96 | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00   |
| P7      | 47.98 ± 0.58   | 64.45 ± 0.83      | 56.68 ± 0.46    | 63.50 ± 0.71       | 28.62 ± 0.38 | 19.54 ± 0.26 | 32.49 ± 0.29 | 20.67 ± 0.21  | 20.83 ± 0.38 | 67.23 ± 0.91  | +3.66 / +3.58 / +16.45 / +4.49 / +6.82 / +26.48 | +8.59 / +0.97 / +3.60 / +1.34 / +7.95 / +3.52   |

### Known future inputs per patient at 60 minutes

Paired accuracy changes use each patient's three seeds. A dash marks an unavailable range.

| patient_id     |   A0 MAE |   P7 MAE |   R3 MAE |   MAE Δ vs R3 | Low accuracy Δ (pp)   |   Normal accuracy Δ (pp) |   High accuracy Δ (pp) |   Overall accuracy Δ (pp) |
|:---------------|---------:|---------:|---------:|--------------:|:----------------------|-------------------------:|-----------------------:|--------------------------:|
| adolescent#003 |    13.55 |    13.68 |    13.51 |          0.17 | 0.0                   |                     0.07 |                  -1.47 |                     -0.05 |
| adolescent#006 |    16.78 |    15.2  |    15.45 |         -0.25 | —                     |                     0.67 |                  -7.69 |                      0.42 |
| adult#003      |    17.76 |    17.37 |    17.58 |         -0.21 | —                     |                     0.14 |                  -5.13 |                      0.05 |
| adult#010      |    14.01 |    12.13 |    12.16 |         -0.03 | -2.08                 |                     0.15 |                   0    |                      0.12 |
| child#003      |    31.99 |    31.37 |    31.49 |         -0.12 | 0.0                   |                     0    |                   6.25 |                      0.68 |
| child#010      |    26.24 |    23.12 |    26.1  |         -2.97 | 5.64                  |                     5.16 |                   4.26 |                      5.01 |

### Deployment proxy at 30 minutes

| Model   | Low accuracy   | Normal accuracy   | High accuracy   | Overall accuracy   | Low MAE      | Normal MAE   | High MAE     | Overall MAE   | Low recall   | High recall   | Δ rates vs A0 (pp)                            | Δ rates vs R3 (pp)                            |
|:--------|:---------------|:------------------|:----------------|:-------------------|:-------------|:-------------|:-------------|:--------------|:-------------|:--------------|:----------------------------------------------|:----------------------------------------------|
| A0      | 76.23          | 84.84             | 59.35           | 82.84              | 14.84        | 12.26        | 33.78        | 13.84         | 40.75        | 55.56         | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00 | +2.77 / -0.12 / -2.61 / -0.22 / +0.50 / -1.39 |
| R3      | 73.46 ± 0.44   | 84.96 ± 0.22      | 61.96 ± 0.35    | 83.07 ± 0.18       | 15.63 ± 0.11 | 12.19 ± 0.06 | 30.45 ± 0.34 | 13.55 ± 0.03  | 40.25 ± 0.22 | 56.95 ± 1.11  | -2.77 / +0.12 / +2.61 / +0.22 / -0.50 / +1.39 | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00 |
| P7      | 75.35 ± 0.58   | 85.63 ± 0.17      | 63.66 ± 0.52    | 83.84 ± 0.13       | 14.89 ± 0.11 | 12.00 ± 0.06 | 28.38 ± 0.34 | 13.22 ± 0.03  | 41.01 ± 0.22 | 58.69 ± 0.52  | -0.88 / +0.79 / +4.31 / +1.00 / +0.25 / +3.14 | +1.89 / +0.67 / +1.70 / +0.77 / +0.75 / +1.74 |

### Deployment proxy at 60 minutes

| Model   | Low accuracy   | Normal accuracy   | High accuracy   | Overall accuracy   | Low MAE      | Normal MAE   | High MAE     | Overall MAE   | Low recall   | High recall   | Δ rates vs A0 (pp)                             | Δ rates vs R3 (pp)                             |
|:--------|:---------------|:------------------|:----------------|:-------------------|:-------------|:-------------|:-------------|:--------------|:-------------|:--------------|:-----------------------------------------------|:-----------------------------------------------|
| A0      | 63.14          | 71.50             | 41.45           | 68.86              | 19.50        | 16.97        | 53.23        | 19.97         | 25.49        | 37.37         | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00  | +6.01 / -0.84 / -4.57 / -0.98 / -0.78 / -12.00 |
| R3      | 57.12 ± 0.60   | 72.34 ± 0.40      | 46.02 ± 0.43    | 69.84 ± 0.32       | 21.30 ± 0.19 | 16.64 ± 0.13 | 46.38 ± 0.40 | 19.17 ± 0.09  | 26.27 ± 0.68 | 49.38 ± 1.02  | -6.01 / +0.84 / +4.57 / +0.98 / +0.78 / +12.00 | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00  |
| P7      | 61.96 ± 0.00   | 73.44 ± 0.32      | 46.77 ± 0.63    | 71.01 ± 0.23       | 19.61 ± 0.18 | 16.30 ± 0.12 | 43.57 ± 0.41 | 18.59 ± 0.08  | 31.63 ± 0.23 | 52.06 ± 1.43  | -1.18 / +1.94 / +5.32 / +2.14 / +6.14 / +14.68 | +4.84 / +1.11 / +0.76 / +1.16 / +5.36 / +2.68  |

### Deployment proxy at 120 minutes

| Model   | Low accuracy   | Normal accuracy   | High accuracy   | Overall accuracy   | Low MAE      | Normal MAE   | High MAE     | Overall MAE   | Low recall   | High recall   | Δ rates vs A0 (pp)                             | Δ rates vs R3 (pp)                            |
|:--------|:---------------|:------------------|:----------------|:-------------------|:-------------|:-------------|:-------------|:--------------|:-------------|:--------------|:-----------------------------------------------|:----------------------------------------------|
| A0      | 44.32          | 53.98             | 13.28           | 50.87              | 28.56        | 24.28        | 92.57        | 29.21         | 14.77        | 9.77          | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00  | +4.04 / -3.36 / -4.47 / -3.26 / +1.89 / -9.46 |
| R3      | 40.28 ± 0.44   | 57.34 ± 0.67      | 17.75 ± 0.08    | 54.13 ± 0.62       | 30.98 ± 0.39 | 22.85 ± 0.29 | 88.58 ± 0.43 | 27.69 ± 0.27  | 12.88 ± 0.00 | 19.23 ± 0.27  | -4.04 / +3.36 / +4.47 / +3.26 / -1.89 / +9.46  | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00 |
| P7      | 48.74 ± 0.58   | 58.20 ± 0.79      | 17.32 ± 0.23    | 55.09 ± 0.70       | 27.75 ± 0.37 | 22.39 ± 0.26 | 89.22 ± 0.42 | 27.24 ± 0.25  | 21.21 ± 0.38 | 20.75 ± 0.15  | +4.42 / +4.23 / +4.04 / +4.22 / +6.44 / +10.98 | +8.46 / +0.86 / -0.43 / +0.96 / +8.33 / +1.52 |

### Deployment proxy per patient at 60 minutes

Paired accuracy changes use each patient's three seeds. A dash marks an unavailable range.

| patient_id     |   A0 MAE |   P7 MAE |   R3 MAE |   MAE Δ vs R3 | Low accuracy Δ (pp)   |   Normal accuracy Δ (pp) |   High accuracy Δ (pp) |   Overall accuracy Δ (pp) |
|:---------------|---------:|---------:|---------:|--------------:|:----------------------|-------------------------:|-----------------------:|--------------------------:|
| adolescent#003 |    14.82 |    14.94 |    14.73 |          0.21 | 0.0                   |                    -0.07 |                  -2.1  |                     -0.22 |
| adolescent#006 |    18.8  |    16.94 |    17.28 |         -0.34 | —                     |                     0.75 |                  -3.59 |                      0.62 |
| adult#003      |    19.82 |    19.24 |    19.53 |         -0.29 | —                     |                     0.6  |                  -2.56 |                      0.54 |
| adult#010      |    16.53 |    14.37 |    14.39 |         -0.02 | -2.08                 |                     0.1  |                   0    |                      0.08 |
| child#003      |    32.55 |    32.92 |    33.02 |         -0.1  | 0.0                   |                     0    |                   6.25 |                      0.68 |
| child#010      |    29.04 |    26.47 |    28.96 |         -2.48 | 6.7                   |                     5.23 |                   2.72 |                      4.83 |

Without child#010, the matched known-input 60-minute changes versus R3 were -0.51 pp for low accuracy and -1.94 pp for high accuracy. This sensitivity check kept the development lock fixed.

## Acceptance

Original guardrails use A0 and A1. Low detection additionally requires 60-minute recall at least as high as A0 and a false-low rate within one percentage point. P7 met all three Phase 5.5 known-input accuracy targets on 0/3 seeds. The original low-accuracy guard failed in 6/6 seed and mode checks.

| Model   | Known original   | Known low detection   | Known both   | Deployment original   | Deployment low detection   | Deployment both   |
|:--------|:-----------------|:----------------------|:-------------|:----------------------|:---------------------------|:------------------|
| P7      | 0/3              | 3/3                   | 0/3          | 0/3                   | 3/3                        | 0/3               |
| R3      | 0/3              | 2/3                   | 0/3          | 0/3                   | 3/3                        | 0/3               |

## Physiological validity

The native endogenous glucose production term becomes negative when the insulin-response state x3 exceeds one. The correction changes gastric timing. Before and after negative-production boundary counts matched in every window, seed and mode.

| scenario            | experiment   |   Windows with negative EGP (%) |   Boundaries with negative EGP (%) |   Invalid paths (seed mean) |
|:--------------------|:-------------|--------------------------------:|-----------------------------------:|----------------------------:|
| Deployment proxy    | A0           |                           9.558 |                              6.026 |                           0 |
| Deployment proxy    | P7           |                           2.524 |                              1.448 |                           0 |
| Deployment proxy    | R3           |                           2.524 |                              1.448 |                           0 |
| Known future inputs | A0           |                          11.231 |                              6.453 |                           0 |
| Known future inputs | P7           |                           2.745 |                              1.515 |                           0 |
| Known future inputs | R3           |                           2.745 |                              1.515 |                           0 |

## Next experiment

Replicate the locked correction on independent patients, with patient-level low-accuracy checks and a prespecified leave-one-patient-out analysis. Use the results to decide whether to fit a range-aware meal objective. Evaluate endogenous production independently of gastric timing.

See [protocol](phase7_protocol.md), [development screen](phase7/development_screen_by_seed.csv), [selection lock](phase7/locked_selection.json), [validation metrics](phase7/forecast_mean_sd.csv), [matched changes](phase7/paired_mean_sd.csv), [per-patient changes](phase7/paired_patient_mean_sd.csv), [acceptance by seed](phase7/acceptance_by_seed.csv), and [physiological validity by patient and seed](phase7/physiological_validity_by_seed.csv).
