# Phase 9 — adaptive personalization

**G2** ranked first on validation. Its 60-minute known-input low, normal, high and overall accuracies were 65.36% / 77.28% / 56.81% / 75.34%.

The descriptive ranking prioritizes combined acceptance, low-detection passes, known-input equal-patient balanced accuracy, and then pooled balanced MAE. Both adaptive rules were locked before validation.

| experiment   |   acceptance_passes |   low_detection_passes |   pooled_balanced_mae |   patient_balanced_accuracy_pct |
|:-------------|--------------------:|-----------------------:|----------------------:|--------------------------------:|
| G2           |                   6 |                      6 |                21.462 |                          59.761 |
| G1           |                   1 |                      6 |                22.985 |                          58.683 |
| G0           |                   0 |                      6 |                22.991 |                          58.218 |

## Causal development selection

The screen used 17 development patients and 36,499 out-of-fold windows per seed and mode from Phase 8. It compared 24 rules against G0. Earlier predictions use the meal-origin basal rate, carbohydrate and bolus. An outcome counts only after its 120-minute CGM response is observed and only for a correction in the same direction.

- **G1** used 28 days of gate evidence, at least 4 completed responses and a gain above 0 mg/dL. It passed 5/6 development checks.
- **G2** used 14 days, at least 4 responses, a 0.25 mg/dL gain scale and a 0.5 strength cap. It passed 0/6 development checks.

The screen used fresh out-of-fold R3-recipe models. Validation used the mature frozen R3 checkpoints. The G0-relative development checks and the A0/A1-relative acceptance gates evaluate different comparisons.

## Matched forecasts

Validation used six patients and 10,881 identical windows with the existing exploratory dataset hash override. Testing rows were excluded. G0 reproduces Phase 7. A0 is frozen. All other variants use seeds 42, 123 and 2026. Accuracy and recall are percent. MAE is mg/dL. The strict error cutoffs remain 22 mg/dL for low and normal glucose and 30 mg/dL for high glucose. Delta columns show low / normal / high / overall accuracy, then low / high recall.

### Known future inputs at 30 minutes

| Model   | Low accuracy   | Normal accuracy   | High accuracy   | Overall accuracy   | Low MAE      | Normal MAE   | High MAE     | Overall MAE   | Low recall   | High recall   | Δ rates vs A0 (pp)                            | Δ rates vs G0 (pp)                            |
|:--------|:---------------|:------------------|:----------------|:-------------------|:-------------|:-------------|:-------------|:--------------|:-------------|:--------------|:----------------------------------------------|:----------------------------------------------|
| A0      | 75.47          | 84.97             | 59.48           | 82.94              | 15.24        | 12.19        | 33.76        | 13.78         | 38.87        | 55.56         | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00 | +0.50 / -0.73 / -4.31 / -0.96 / -0.75 / -3.14 |
| R3      | 73.08 ± 0.44   | 85.02 ± 0.25      | 62.09 ± 0.35    | 83.12 ± 0.21       | 16.01 ± 0.11 | 12.15 ± 0.07 | 30.43 ± 0.34 | 13.53 ± 0.04  | 39.12 ± 0.22 | 56.95 ± 1.11  | -2.39 / +0.06 / +2.61 / +0.18 / +0.25 / +1.39 | -1.89 / -0.68 / -1.70 / -0.78 / -0.50 / -1.74 |
| G0      | 74.97 ± 0.58   | 85.70 ± 0.20      | 63.79 ± 0.52    | 83.90 ± 0.15       | 15.31 ± 0.11 | 11.97 ± 0.06 | 28.36 ± 0.34 | 13.20 ± 0.03  | 39.62 ± 0.38 | 58.69 ± 0.52  | -0.50 / +0.73 / +4.31 / +0.96 / +0.75 / +3.14 | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00 |
| G1      | 74.97 ± 0.58   | 85.54 ± 0.21      | 63.92 ± 0.52    | 83.76 ± 0.16       | 15.31 ± 0.11 | 12.01 ± 0.06 | 28.24 ± 0.34 | 13.23 ± 0.03  | 39.62 ± 0.38 | 59.26 ± 0.85  | -0.50 / +0.58 / +4.44 / +0.82 / +0.75 / +3.70 | +0.00 / -0.16 / +0.13 / -0.13 / +0.00 / +0.57 |
| G2      | 76.98 ± 0.38   | 85.94 ± 0.18      | 66.54 ± 0.47    | 84.36 ± 0.14       | 14.82 ± 0.11 | 11.89 ± 0.07 | 26.20 ± 0.36 | 12.97 ± 0.03  | 42.26 ± 0.38 | 61.53 ± 0.85  | +1.51 / +0.98 / +7.06 / +1.42 / +3.40 / +5.97 | +2.01 / +0.24 / +2.75 / +0.46 / +2.64 / +2.83 |

### Known future inputs at 60 minutes

| Model   | Low accuracy   | Normal accuracy   | High accuracy   | Overall accuracy   | Low MAE      | Normal MAE   | High MAE     | Overall MAE   | Low recall   | High recall   | Δ rates vs A0 (pp)                              | Δ rates vs G0 (pp)                             |
|:--------|:---------------|:------------------|:----------------|:-------------------|:-------------|:-------------|:-------------|:--------------|:-------------|:--------------|:------------------------------------------------|:-----------------------------------------------|
| A0      | 62.35          | 75.15             | 46.55           | 72.53              | 19.99        | 15.37        | 44.73        | 17.86         | 25.10        | 39.52         | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00   | +1.57 / -1.76 / -6.38 / -2.06 / -5.36 / -16.42 |
| R3      | 56.73 ± 0.60   | 75.89 ± 0.37      | 51.68 ± 0.43    | 73.48 ± 0.30       | 21.82 ± 0.18 | 15.17 ± 0.14 | 37.70 ± 0.44 | 17.15 ± 0.08  | 24.97 ± 0.60 | 51.91 ± 1.25  | -5.62 / +0.74 / +5.13 / +0.95 / -0.13 / +12.38  | -4.05 / -1.02 / -1.25 / -1.11 / -5.49 / -4.04  |
| G0      | 60.78 ± 0.00   | 76.91 ± 0.36      | 52.93 ± 0.74    | 74.59 ± 0.27       | 20.18 ± 0.18 | 14.83 ± 0.12 | 33.96 ± 0.45 | 16.50 ± 0.07  | 30.46 ± 0.23 | 55.95 ± 1.49  | -1.57 / +1.76 / +6.38 / +2.06 / +5.36 / +16.42  | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00  |
| G1      | 60.92 ± 0.23   | 76.69 ± 0.34      | 53.53 ± 0.62    | 74.44 ± 0.25       | 20.19 ± 0.18 | 14.94 ± 0.13 | 33.82 ± 0.45 | 16.60 ± 0.08  | 30.46 ± 0.23 | 56.47 ± 1.36  | -1.44 / +1.54 / +6.98 / +1.91 / +5.36 / +16.95  | +0.13 / -0.22 / +0.60 / -0.14 / +0.00 / +0.53  |
| G2      | 65.36 ± 0.23   | 77.28 ± 0.38      | 56.81 ± 0.80    | 75.34 ± 0.27       | 19.11 ± 0.18 | 14.73 ± 0.13 | 30.54 ± 0.46 | 16.12 ± 0.08  | 33.59 ± 0.23 | 61.16 ± 1.15  | +3.01 / +2.13 / +10.27 / +2.81 / +8.50 / +21.63 | +4.58 / +0.37 / +3.89 / +0.76 / +3.14 / +5.21  |

### Known future inputs at 120 minutes

| Model   | Low accuracy   | Normal accuracy   | High accuracy   | Overall accuracy   | Low MAE      | Normal MAE   | High MAE     | Overall MAE   | Low recall   | High recall   | Δ rates vs A0 (pp)                               | Δ rates vs G0 (pp)                              |
|:--------|:---------------|:------------------|:----------------|:-------------------|:-------------|:-------------|:-------------|:--------------|:-------------|:--------------|:-------------------------------------------------|:------------------------------------------------|
| A0      | 44.32          | 60.87             | 40.23           | 59.01              | 29.40        | 20.84        | 45.61        | 22.80         | 14.02        | 40.76         | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00    | -3.66 / -3.58 / -16.45 / -4.49 / -6.82 / -26.48 |
| R3      | 39.39 ± 0.38   | 63.48 ± 0.76      | 53.08 ± 0.85    | 62.16 ± 0.65       | 31.78 ± 0.40 | 20.10 ± 0.28 | 35.98 ± 0.32 | 21.50 ± 0.23  | 12.88 ± 0.00 | 63.72 ± 0.85  | -4.92 / +2.61 / +12.85 / +3.15 / -1.14 / +22.96  | -8.59 / -0.97 / -3.60 / -1.34 / -7.95 / -3.52   |
| G0      | 47.98 ± 0.58   | 64.45 ± 0.83      | 56.68 ± 0.46    | 63.50 ± 0.71       | 28.62 ± 0.38 | 19.54 ± 0.26 | 32.49 ± 0.29 | 20.67 ± 0.21  | 20.83 ± 0.38 | 67.23 ± 0.91  | +3.66 / +3.58 / +16.45 / +4.49 / +6.82 / +26.48  | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00   |
| G1      | 47.98 ± 0.58   | 63.87 ± 0.82      | 56.94 ± 0.72    | 63.00 ± 0.68       | 28.64 ± 0.38 | 19.86 ± 0.28 | 32.47 ± 0.32 | 20.96 ± 0.23  | 20.83 ± 0.38 | 67.53 ± 0.80  | +3.66 / +3.01 / +16.71 / +3.99 / +6.82 / +26.78  | +0.00 / -0.57 / +0.26 / -0.50 / +0.00 / +0.30   |
| G2      | 54.29 ± 0.44   | 64.30 ± 0.80      | 58.16 ± 0.20    | 63.62 ± 0.72       | 26.56 ± 0.38 | 19.70 ± 0.27 | 30.66 ± 0.23 | 20.64 ± 0.23  | 31.44 ± 0.00 | 70.14 ± 0.80  | +9.97 / +3.43 / +17.93 / +4.61 / +17.42 / +29.38 | +6.31 / -0.15 / +1.48 / +0.12 / +10.61 / +2.91  |

### Known future inputs with equal patient weights

Each patient's metric has equal weight within its supported range. Balanced metrics give equal weight to the resulting range estimates.

| experiment   |   horizon_min |   mae_mean |   balanced_mae_mean |   low_threshold_accuracy_mean |   normal_threshold_accuracy_mean |   high_threshold_accuracy_mean |   threshold_accuracy_mean |   low_recall_mean |   high_recall_mean |
|:-------------|--------------:|-----------:|--------------------:|------------------------------:|---------------------------------:|-------------------------------:|--------------------------:|------------------:|-------------------:|
| A0           |            30 |      15.36 |               20.79 |                         57.35 |                            82.22 |                          69.22 |                     78.89 |             15.46 |              46.01 |
| A0           |            60 |      20.05 |               25.95 |                         47.23 |                            71.6  |                          57.19 |                     67.43 |             11.33 |              41.32 |
| A0           |           120 |      26.57 |               37.01 |                         19.89 |                            57.76 |                          42.69 |                     54.21 |              4.27 |              34.96 |
| G0           |            30 |      14.77 |               20.47 |                         40.84 |                            82.84 |                          68.1  |                     79.52 |             16.84 |              44.06 |
| G0           |            60 |      18.81 |               24.78 |                         43.07 |                            72.78 |                          58.81 |                     69.63 |             15.66 |              44.33 |
| G0           |           120 |      24.28 |               36.25 |                         18.22 |                            60.35 |                          48.65 |                     58.14 |              5.79 |              44.73 |
| G1           |            30 |      14.79 |               20.35 |                         40.84 |                            82.82 |                          68.4  |                     79.48 |             16.84 |              45.69 |
| G1           |            60 |      18.91 |               24.75 |                         43.59 |                            72.6  |                          59.86 |                     69.4  |             15.66 |              45.52 |
| G1           |           120 |      24.52 |               36.41 |                         18.22 |                            59.79 |                          49.41 |                     57.65 |              5.79 |              45.39 |
| G2           |            30 |      14.56 |               20.03 |                         41.65 |                            83.24 |                          69.25 |                     79.98 |             17.96 |              46.53 |
| G2           |            60 |      18.51 |               24.18 |                         45.09 |                            73.25 |                          60.94 |                     70.16 |             16.72 |              47.45 |
| G2           |           120 |      24.25 |               36    |                         19.89 |                            60.24 |                          49.68 |                     58.17 |              8.3  |              46.36 |
| R3           |            30 |      15.04 |               20.64 |                         40.74 |                            82.27 |                          67.82 |                     78.93 |             17.24 |              45.3  |
| R3           |            60 |      19.38 |               25.37 |                         42.18 |                            71.74 |                          59.44 |                     68.59 |             13.81 |              44.59 |
| R3           |           120 |      24.98 |               37.1  |                         16.37 |                            59.37 |                          47.91 |                     56.94 |              3.91 |              44.38 |

### Deployment proxy at 30 minutes

| Model   | Low accuracy   | Normal accuracy   | High accuracy   | Overall accuracy   | Low MAE      | Normal MAE   | High MAE     | Overall MAE   | Low recall   | High recall   | Δ rates vs A0 (pp)                            | Δ rates vs G0 (pp)                            |
|:--------|:---------------|:------------------|:----------------|:-------------------|:-------------|:-------------|:-------------|:--------------|:-------------|:--------------|:----------------------------------------------|:----------------------------------------------|
| A0      | 76.23          | 84.84             | 59.35           | 82.84              | 14.84        | 12.26        | 33.78        | 13.84         | 40.75        | 55.56         | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00 | +0.88 / -0.79 / -4.31 / -1.00 / -0.25 / -3.14 |
| R3      | 73.46 ± 0.44   | 84.96 ± 0.22      | 61.96 ± 0.35    | 83.07 ± 0.18       | 15.63 ± 0.11 | 12.19 ± 0.06 | 30.45 ± 0.34 | 13.55 ± 0.03  | 40.25 ± 0.22 | 56.95 ± 1.11  | -2.77 / +0.12 / +2.61 / +0.22 / -0.50 / +1.39 | -1.89 / -0.67 / -1.70 / -0.77 / -0.75 / -1.74 |
| G0      | 75.35 ± 0.58   | 85.63 ± 0.17      | 63.66 ± 0.52    | 83.84 ± 0.13       | 14.89 ± 0.11 | 12.00 ± 0.06 | 28.38 ± 0.34 | 13.22 ± 0.03  | 41.01 ± 0.22 | 58.69 ± 0.52  | -0.88 / +0.79 / +4.31 / +1.00 / +0.25 / +3.14 | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00 |
| G1      | 75.35 ± 0.58   | 85.46 ± 0.18      | 63.79 ± 0.52    | 83.69 ± 0.14       | 14.89 ± 0.10 | 12.04 ± 0.06 | 28.27 ± 0.34 | 13.25 ± 0.03  | 41.01 ± 0.22 | 59.26 ± 0.85  | -0.88 / +0.62 / +4.44 / +0.85 / +0.25 / +3.70 | +0.00 / -0.17 / +0.13 / -0.14 / +0.00 / +0.57 |
| G2      | 77.36 ± 0.38   | 85.91 ± 0.17      | 66.41 ± 0.47    | 84.33 ± 0.13       | 14.36 ± 0.10 | 11.91 ± 0.06 | 26.23 ± 0.36 | 12.98 ± 0.03  | 44.15 ± 0.38 | 61.53 ± 0.85  | +1.13 / +1.07 / +7.06 / +1.49 / +3.40 / +5.97 | +2.01 / +0.28 / +2.75 / +0.49 / +3.14 / +2.83 |

### Deployment proxy at 60 minutes

| Model   | Low accuracy   | Normal accuracy   | High accuracy   | Overall accuracy   | Low MAE      | Normal MAE   | High MAE     | Overall MAE   | Low recall   | High recall   | Δ rates vs A0 (pp)                             | Δ rates vs G0 (pp)                             |
|:--------|:---------------|:------------------|:----------------|:-------------------|:-------------|:-------------|:-------------|:--------------|:-------------|:--------------|:-----------------------------------------------|:-----------------------------------------------|
| A0      | 63.14          | 71.50             | 41.45           | 68.86              | 19.50        | 16.97        | 53.23        | 19.97         | 25.49        | 37.37         | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00  | +1.18 / -1.94 / -5.32 / -2.14 / -6.14 / -14.68 |
| R3      | 57.12 ± 0.60   | 72.34 ± 0.40      | 46.02 ± 0.43    | 69.84 ± 0.32       | 21.30 ± 0.19 | 16.64 ± 0.13 | 46.38 ± 0.40 | 19.17 ± 0.09  | 26.27 ± 0.68 | 49.38 ± 1.02  | -6.01 / +0.84 / +4.57 / +0.98 / +0.78 / +12.00 | -4.84 / -1.11 / -0.76 / -1.16 / -5.36 / -2.68  |
| G0      | 61.96 ± 0.00   | 73.44 ± 0.32      | 46.77 ± 0.63    | 71.01 ± 0.23       | 19.61 ± 0.18 | 16.30 ± 0.12 | 43.57 ± 0.41 | 18.59 ± 0.08  | 31.63 ± 0.23 | 52.06 ± 1.43  | -1.18 / +1.94 / +5.32 / +2.14 / +6.14 / +14.68 | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00  |
| G1      | 62.09 ± 0.23   | 73.14 ± 0.33      | 46.96 ± 0.51    | 70.76 ± 0.25       | 19.62 ± 0.18 | 16.44 ± 0.13 | 43.50 ± 0.41 | 18.71 ± 0.09  | 31.63 ± 0.23 | 52.55 ± 1.25  | -1.05 / +1.64 / +5.51 / +1.89 / +6.14 / +15.18 | +0.13 / -0.30 / +0.19 / -0.25 / +0.00 / +0.49  |
| G2      | 66.93 ± 0.23   | 73.76 ± 0.36      | 49.53 ± 0.75    | 71.64 ± 0.26       | 18.48 ± 0.18 | 16.24 ± 0.13 | 41.10 ± 0.42 | 18.31 ± 0.09  | 34.77 ± 0.23 | 55.00 ± 0.98  | +3.79 / +2.26 / +8.08 / +2.77 / +9.28 / +17.63 | +4.97 / +0.32 / +2.76 / +0.63 / +3.14 / +2.94  |

### Deployment proxy at 120 minutes

| Model   | Low accuracy   | Normal accuracy   | High accuracy   | Overall accuracy   | Low MAE      | Normal MAE   | High MAE     | Overall MAE   | Low recall   | High recall   | Δ rates vs A0 (pp)                               | Δ rates vs G0 (pp)                             |
|:--------|:---------------|:------------------|:----------------|:-------------------|:-------------|:-------------|:-------------|:--------------|:-------------|:--------------|:-------------------------------------------------|:-----------------------------------------------|
| A0      | 44.32          | 53.98             | 13.28           | 50.87              | 28.56        | 24.28        | 92.57        | 29.21         | 14.77        | 9.77          | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00    | -4.42 / -4.23 / -4.04 / -4.22 / -6.44 / -10.98 |
| R3      | 40.28 ± 0.44   | 57.34 ± 0.67      | 17.75 ± 0.08    | 54.13 ± 0.62       | 30.98 ± 0.39 | 22.85 ± 0.29 | 88.58 ± 0.43 | 27.69 ± 0.27  | 12.88 ± 0.00 | 19.23 ± 0.27  | -4.04 / +3.36 / +4.47 / +3.26 / -1.89 / +9.46    | -8.46 / -0.86 / +0.43 / -0.96 / -8.33 / -1.52  |
| G0      | 48.74 ± 0.58   | 58.20 ± 0.79      | 17.32 ± 0.23    | 55.09 ± 0.70       | 27.75 ± 0.37 | 22.39 ± 0.26 | 89.22 ± 0.42 | 27.24 ± 0.25  | 21.21 ± 0.38 | 20.75 ± 0.15  | +4.42 / +4.23 / +4.04 / +4.22 / +6.44 / +10.98   | +0.00 / +0.00 / +0.00 / +0.00 / +0.00 / +0.00  |
| G1      | 48.74 ± 0.58   | 57.61 ± 0.74      | 17.36 ± 0.15    | 54.55 ± 0.66       | 27.79 ± 0.37 | 22.70 ± 0.29 | 89.28 ± 0.42 | 27.52 ± 0.27  | 21.21 ± 0.38 | 20.75 ± 0.15  | +4.42 / +3.63 / +4.08 / +3.69 / +6.44 / +10.98   | +0.00 / -0.59 / +0.04 / -0.53 / +0.00 / +0.00  |
| G2      | 55.05 ± 0.44   | 57.85 ± 0.72      | 16.02 ± 0.13    | 54.83 ± 0.65       | 25.66 ± 0.37 | 22.62 ± 0.28 | 90.27 ± 0.41 | 27.47 ± 0.27  | 32.07 ± 0.22 | 20.96 ± 0.13  | +10.73 / +3.88 / +2.73 / +3.96 / +17.30 / +11.20 | +6.31 / -0.35 / -1.30 / -0.26 / +10.86 / +0.22 |

### Deployment proxy with equal patient weights

Each patient's metric has equal weight within its supported range. Balanced metrics give equal weight to the resulting range estimates.

| experiment   |   horizon_min |   mae_mean |   balanced_mae_mean |   low_threshold_accuracy_mean |   normal_threshold_accuracy_mean |   high_threshold_accuracy_mean |   threshold_accuracy_mean |   low_recall_mean |   high_recall_mean |
|:-------------|--------------:|-----------:|--------------------:|------------------------------:|---------------------------------:|-------------------------------:|--------------------------:|------------------:|-------------------:|
| A0           |            30 |      15.17 |               20.6  |                         58.04 |                            82.88 |                          69.1  |                     79.34 |             16.9  |              46.01 |
| A0           |            60 |      21.93 |               29.97 |                         48.5  |                            69.25 |                          46.32 |                     64.55 |             11.46 |              34.79 |
| A0           |           120 |      32.11 |               51.63 |                         19.89 |                            52.05 |                           8.93 |                     47.01 |              4.45 |               6.45 |
| G0           |            30 |      14.62 |               20.31 |                         40.93 |                            83.18 |                          67.98 |                     79.75 |             17.67 |              44.06 |
| G0           |            60 |      20.81 |               28.77 |                         44.47 |                            70.23 |                          47.38 |                     66.57 |             16.06 |              37.64 |
| G0           |           120 |      30.23 |               51.85 |                         18.4  |                            55.52 |                          10.27 |                     51    |              5.88 |              10.49 |
| G1           |            30 |      14.64 |               20.19 |                         40.93 |                            83.15 |                          68.27 |                     79.7  |             17.67 |              45.69 |
| G1           |            60 |      20.93 |               28.8  |                         44.99 |                            69.99 |                          47.32 |                     66.26 |             16.06 |              38.74 |
| G1           |           120 |      30.46 |               52.13 |                         18.4  |                            55.06 |                          10.31 |                     50.55 |              5.88 |              10.49 |
| G2           |            30 |      14.4  |               19.86 |                         41.73 |                            83.62 |                          69.13 |                     80.24 |             18.91 |              46.53 |
| G2           |            60 |      20.59 |               28.32 |                         46.62 |                            70.67 |                          48.22 |                     67    |             17.11 |              39.7  |
| G2           |           120 |      30.41 |               52.03 |                         20.07 |                            55.32 |                           9.85 |                     50.78 |              8.45 |              10.56 |
| R3           |            30 |      14.89 |               20.48 |                         40.83 |                            82.62 |                          67.69 |                     79.17 |             18.01 |              45.3  |
| R3           |            60 |      21.32 |               29.31 |                         43.32 |                            69.13 |                          47.27 |                     65.48 |             14.58 |              38    |
| R3           |           120 |      30.6  |               52.32 |                         16.58 |                            54.77 |                          10.39 |                     50.19 |              3.91 |               9.99 |

## Patient sensitivity

The leave-one-patient-out sensitivity holds forecasts fixed and omits one patient from aggregation at a time. The separate Phase 8 analysis retrains by fold.

### Known future inputs at 60 minutes versus G0

Patient-specific MAE deltas and accuracy deltas in percentage points.

| experiment   | patient_id     |   mae_mean | low_threshold_accuracy_mean   |   normal_threshold_accuracy_mean |   high_threshold_accuracy_mean |   threshold_accuracy_mean |
|:-------------|:---------------|-----------:|:------------------------------|---------------------------------:|-------------------------------:|--------------------------:|
| G1           | adolescent#003 |      -0.03 | 0.0                           |                            -0.05 |                          -0.21 |                     -0.06 |
| G1           | adolescent#006 |       0.25 | —                             |                            -0.67 |                           7.69 |                     -0.42 |
| G1           | adult#003      |       0.21 | —                             |                            -0.16 |                           5.13 |                     -0.06 |
| G1           | adult#010      |       0.02 | 2.08                          |                            -0.15 |                           0    |                     -0.12 |
| G1           | child#003      |       0.12 | 0.0                           |                             0    |                          -6.25 |                     -0.68 |
| G1           | child#010      |       0.01 | 0.0                           |                             0    |                          -0.07 |                     -0.02 |
| G2           | adolescent#003 |      -0.09 | 0.0                           |                            -0.15 |                           0    |                     -0.14 |
| G2           | adolescent#006 |       0.25 | —                             |                            -0.67 |                           7.69 |                     -0.42 |
| G2           | adult#003      |       0.21 | —                             |                            -0.16 |                           5.13 |                     -0.06 |
| G2           | adult#010      |       0.02 | 2.08                          |                            -0.17 |                           0    |                     -0.14 |
| G2           | child#003      |       0.12 | 0.0                           |                             0    |                          -6.25 |                     -0.68 |
| G2           | child#010      |      -2.36 | 6.0                           |                             3.99 |                           6.24 |                      4.64 |

Range of pooled accuracy deltas after omitting one patient (percentage points).

| experiment   |   low_min |   low_max |   high_min |   high_max |
|:-------------|----------:|----------:|-----------:|-----------:|
| G1           |      0    |      0.51 |       0.04 |       1.32 |
| G2           |      0.51 |      5.14 |       1.4  |       4.74 |

### Deployment proxy at 60 minutes versus G0

Patient-specific MAE deltas and accuracy deltas in percentage points.

| experiment   | patient_id     |   mae_mean | low_threshold_accuracy_mean   |   normal_threshold_accuracy_mean |   high_threshold_accuracy_mean |   threshold_accuracy_mean |
|:-------------|:---------------|-----------:|:------------------------------|---------------------------------:|-------------------------------:|--------------------------:|
| G1           | adolescent#003 |      -0.03 | 0.0                           |                            -0.03 |                          -0.21 |                     -0.05 |
| G1           | adolescent#006 |       0.34 | —                             |                            -0.75 |                           3.59 |                     -0.62 |
| G1           | adult#003      |       0.28 | —                             |                            -0.57 |                           2.56 |                     -0.51 |
| G1           | adult#010      |       0.02 | 2.08                          |                            -0.05 |                           0    |                     -0.03 |
| G1           | child#003      |       0.1  | 0.0                           |                             0    |                          -6.25 |                     -0.68 |
| G1           | child#010      |       0.01 | 0.0                           |                             0    |                          -0.07 |                     -0.02 |
| G2           | adolescent#003 |      -0.11 | 0.0                           |                            -0.05 |                           0.42 |                     -0.02 |
| G2           | adolescent#006 |       0.34 | —                             |                            -0.75 |                           3.59 |                     -0.62 |
| G2           | adult#003      |       0.29 | —                             |                            -0.57 |                           2.56 |                     -0.51 |
| G2           | adult#010      |       0.02 | 2.08                          |                            -0.08 |                           0    |                     -0.06 |
| G2           | child#003      |       0.1  | 0.0                           |                             0    |                          -6.25 |                     -0.68 |
| G2           | child#010      |      -1.95 | 6.53                          |                             4.1  |                           4.7  |                      4.44 |

Range of pooled accuracy deltas after omitting one patient (percentage points).

| experiment   |   low_min |   low_max |   high_min |   high_max |
|:-------------|----------:|----------:|-----------:|-----------:|
| G1           |      0    |      0.51 |      -0.08 |       0.47 |
| G2           |      0.51 |      5.58 |       0.7  |       3.32 |

## Targets, acceptance and physiological validity

Known-input 60-minute research targets are at least 65% low, 77% normal, 55% high and 75% overall. Target counts refer to the three seeds.

| experiment   |   low_met |   normal_met |   high_met |   overall_met |   all_met |
|:-------------|----------:|-------------:|-----------:|--------------:|----------:|
| G0           |         0 |            1 |          0 |             0 |         0 |
| G1           |         0 |            1 |          0 |             0 |         0 |
| G2           |         3 |            2 |          3 |             3 |         2 |

| Model   | Known original   | Known low detection   | Known both   | Deployment original   | Deployment low detection   | Deployment both   |
|:--------|:-----------------|:----------------------|:-------------|:----------------------|:---------------------------|:------------------|
| G0      | 0/3              | 3/3                   | 0/3          | 0/3                   | 3/3                        | 0/3               |
| G1      | 0/3              | 3/3                   | 0/3          | 1/3                   | 3/3                        | 1/3               |
| G2      | 3/3              | 3/3                   | 3/3          | 3/3                   | 3/3                        | 3/3               |
| R3      | 0/3              | 2/3                   | 0/3          | 0/3                   | 3/3                        | 0/3               |

Original A0/A1 acceptance and the separate A0-relative low-detection check are retained. The per-seed acceptance file includes false alarms, misses and individual failed gates.

Sixty-minute event recall in percent and mean false-alarm counts per seed.

| scenario            | experiment   |   low_recall_mean |   high_recall_mean |   false_low_count_mean |   false_high_count_mean |
|:--------------------|:-------------|------------------:|-------------------:|-----------------------:|------------------------:|
| Known future inputs | A0           |             25.1  |              39.52 |                  34    |                  269    |
| Deployment proxy    | A0           |             25.49 |              37.37 |                  46    |                  245    |
| Known future inputs | R3           |             24.97 |              51.91 |                  42.67 |                  356    |
| Known future inputs | G0           |             30.46 |              55.95 |                  51    |                  302.33 |
| Known future inputs | G1           |             30.46 |              56.47 |                  50    |                  332    |
| Known future inputs | G2           |             33.59 |              61.16 |                  53.33 |                  325.67 |
| Deployment proxy    | R3           |             26.27 |              49.38 |                  55.67 |                  335    |
| Deployment proxy    | G0           |             31.63 |              52.06 |                  65    |                  285.67 |
| Deployment proxy    | G1           |             31.63 |              52.55 |                  64    |                  312.67 |
| Deployment proxy    | G2           |             34.77 |              55    |                  68.33 |                  304.67 |

Mean correction use and mean strength conditional on applying a correction.

| experiment   |   applied_pct |   mean_strength_when_applied |
|:-------------|--------------:|-----------------------------:|
| G0           |       85.081  |                        0.25  |
| G1           |       39.16   |                        0.25  |
| G2           |       35.9128 |                        0.312 |

| scenario            | experiment   |   Windows with negative EGP (%) |   Boundaries with negative EGP (%) |   Invalid paths (seed mean) |
|:--------------------|:-------------|--------------------------------:|-----------------------------------:|----------------------------:|
| Deployment proxy    | A0           |                           9.558 |                              6.026 |                           0 |
| Deployment proxy    | G0           |                           2.524 |                              1.448 |                           0 |
| Deployment proxy    | G1           |                           2.524 |                              1.448 |                           0 |
| Deployment proxy    | G2           |                           2.524 |                              1.448 |                           0 |
| Deployment proxy    | R3           |                           2.524 |                              1.448 |                           0 |
| Known future inputs | A0           |                          11.231 |                              6.453 |                           0 |
| Known future inputs | G0           |                           2.745 |                              1.515 |                           0 |
| Known future inputs | G1           |                           2.745 |                              1.515 |                           0 |
| Known future inputs | G2           |                           2.745 |                              1.515 |                           0 |
| Known future inputs | R3           |                           2.745 |                              1.515 |                           0 |

Negative endogenous glucose production counts matched R3 in every window, seed and mode. Gastric timing changes keep the insulin-response states that control endogenous production fixed.

## Recommendation

G2 changed pooled 60-minute MAE versus G0 by -0.39 mg/dL with known inputs and -0.28 mg/dL in deployment. It applied a correction at 35.9% of origins, versus 85.1% for G0.

Retain G2 as a research candidate and replicate the locked rule on independent patients with the same guards.

[Phase 8 retraining](PHASE_8_REPORT.md) · [Phase 9 protocol](phase9_protocol.md) · [Locked rules](phase9/locked_selection.json) · [Development screen](phase9/development_screen.csv) · [Forecast metrics](phase9/forecast_mean_sd.csv) · [Patient metrics](phase9/patient_mean_sd.csv) · [Equal-weight patient results](phase9/equal_patient_mean_sd.csv) · [Patient omission sensitivity](phase9/leave_one_patient_out_changes.csv) · [Guardrails](phase9/acceptance_by_seed.csv) · [Physiological validity](phase9/physiological_validity_by_seed.csv)
