# Phase 13 — meal-specific carbohydrate absorption

**Keep A0 in production. Treat the contextual variants as research candidates.**

M0 reproduces frozen A0+G2. M1 uses announced meal size, M2 meal time, M3 pre-meal CGM trend and M4 prior-bolus active-insulin context. M5 uses the selected pair of features. Only tmax_g changes after the original G2 estimate. The GRU, insulin timing, Q1 alignment and original bounds remain frozen.

Validation used 10,881 matched windows. The exploratory retest used the same 12,882 windows from six historically exposed Padova test patients after the configuration lock. A qualifying already-known recent meal was present in 3,981 test windows. Unmatched context falls back to M0. [Protocol](phase13_protocol.md) · [Test lock](phase13/locked_test_selection.json)

## Development selection

A0 previously trained on the development patients. Settings were ranked without each held development fold, and the held fold then scored the choices. The final shared settings come from all 17 development patients. Validation and testing did not choose settings.

| Variant   | Features               |   Lookback days |   Development checks / 6 |   Held-fold checks / 6 |
|:----------|:-----------------------|----------------:|-------------------------:|-----------------------:|
| M1        | size                   |              28 |                        2 |                      2 |
| M2        | time                   |              14 |                        2 |                      2 |
| M3        | trend                  |              14 |                        2 |                      2 |
| M4        | active_insulin         |              14 |                        2 |                      2 |
| M5        | trend + active_insulin |              28 |                        2 |                      2 |

## 60-minute before and after

MAE is in mg/dL. Accuracy is in percent and uses strict absolute error below 22 mg/dL for low and normal glucose and below 30 mg/dL for high glucose.

### Known inputs

Lowest recorded overall MAE was **M0**. Highest recorded overall accuracy was **M0**.

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 15.74 | 69.71 |    79.27 |  62.04 |     77.12 |
| M0      | 15.34 | 72.23 |    79.46 |  65.49 |     77.74 |
| M1      | 15.39 | 72.23 |    79.42 |  65.08 |     77.67 |
| M2      | 15.38 | 72.23 |    79.43 |  65.16 |     77.68 |
| M3      | 15.38 | 72.23 |    79.4  |  65.24 |     77.67 |
| M4      | 15.39 | 72.51 |    79.39 |  65.08 |     77.66 |
| M5      | 15.39 | 72.23 |    79.41 |  65.16 |     77.67 |

| Model vs M0   |   MAE reduction |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:--------------|----------------:|-----------:|--------------:|------------:|---------------:|
| M1            |           -0.05 |       0    |         -0.04 |       -0.41 |          -0.07 |
| M2            |           -0.04 |       0    |         -0.03 |       -0.33 |          -0.05 |
| M3            |           -0.04 |       0    |         -0.05 |       -0.25 |          -0.07 |
| M4            |           -0.05 |       0.28 |         -0.06 |       -0.41 |          -0.08 |
| M5            |           -0.05 |       0    |         -0.05 |       -0.33 |          -0.07 |

**Validation**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 17.86 | 62.35 |    75.15 |  46.55 |     72.53 |
| M0      | 16.97 | 70.2  |    76.29 |  49.26 |     73.95 |
| M1      | 17.03 | 70.2  |    76.28 |  49.04 |     73.93 |
| M2      | 17.02 | 70.2  |    76.27 |  49.04 |     73.92 |
| M3      | 17.03 | 70.2  |    76.25 |  49.04 |     73.9  |
| M4      | 17.03 | 70.2  |    76.28 |  49.15 |     73.94 |
| M5      | 17.04 | 70.2  |    76.29 |  49.15 |     73.95 |

**Equal-weight testing patients**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 15.74 | 70.21 |    78.51 |  46.63 |     77.12 |
| M0      | 15.34 | 71.15 |    78.71 |  49.84 |     77.74 |
| M1      | 15.39 | 71.15 |    78.67 |  49.46 |     77.67 |
| M2      | 15.38 | 71.15 |    78.68 |  49.56 |     77.68 |
| M3      | 15.38 | 71.15 |    78.65 |  49.59 |     77.67 |
| M4      | 15.39 | 71.26 |    78.65 |  49.52 |     77.66 |
| M5      | 15.39 | 71.15 |    78.66 |  49.55 |     77.67 |

### Deployment proxy

Lowest recorded overall MAE was **M0**. Highest recorded overall accuracy was **M0**.

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 17.56 | 71.11 |    76.86 |  53.16 |     74.31 |
| M0      | 17.3  | 73.77 |    76.78 |  55.79 |     74.63 |
| M1      | 17.34 | 73.77 |    76.75 |  55.46 |     74.58 |
| M2      | 17.33 | 73.77 |    76.75 |  55.55 |     74.58 |
| M3      | 17.34 | 73.77 |    76.73 |  55.63 |     74.57 |
| M4      | 17.34 | 74.05 |    76.73 |  55.46 |     74.58 |
| M5      | 17.35 | 73.77 |    76.73 |  55.55 |     74.57 |

| Model vs M0   |   MAE reduction |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:--------------|----------------:|-----------:|--------------:|------------:|---------------:|
| M1            |           -0.05 |       0    |         -0.03 |       -0.33 |          -0.05 |
| M2            |           -0.04 |       0    |         -0.03 |       -0.25 |          -0.05 |
| M3            |           -0.04 |       0    |         -0.05 |       -0.16 |          -0.06 |
| M4            |           -0.05 |       0.28 |         -0.05 |       -0.33 |          -0.05 |
| M5            |           -0.05 |       0    |         -0.05 |       -0.25 |          -0.06 |

**Validation**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 19.97 | 63.14 |    71.5  |  41.45 |     68.86 |
| M0      | 19.26 | 71.76 |    72.59 |  42.81 |     70.15 |
| M1      | 19.33 | 71.76 |    72.54 |  42.36 |     70.08 |
| M2      | 19.31 | 71.76 |    72.55 |  42.36 |     70.09 |
| M3      | 19.33 | 71.76 |    72.52 |  42.36 |     70.06 |
| M4      | 19.33 | 71.76 |    72.56 |  42.58 |     70.11 |
| M5      | 19.34 | 71.76 |    72.56 |  42.58 |     70.11 |

**Equal-weight testing patients**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 17.56 | 71.73 |    76.11 |  39.72 |     74.31 |
| M0      | 17.3  | 72.74 |    76.03 |  42.22 |     74.63 |
| M1      | 17.34 | 72.74 |    75.99 |  41.91 |     74.58 |
| M2      | 17.33 | 72.74 |    76    |  42.01 |     74.58 |
| M3      | 17.34 | 72.74 |    75.97 |  42.04 |     74.57 |
| M4      | 17.34 | 72.85 |    75.98 |  41.97 |     74.58 |
| M5      | 17.35 | 72.74 |    75.98 |  42    |     74.57 |

M2 was the closest contextual variant to M0 on 60-minute known-input MAE. Its MAE increased 0.04 mg/dL and overall accuracy changed -0.05 pp versus M0. Versus A0, the same variant reduced MAE by 0.36 mg/dL and improved overall accuracy by 0.57 pp. M0 had the best overall MAE in both validation and testing modes.

## Performance by available meal context

The tables show M0 and M2, the contextual candidate with the lowest pooled known-input MAE in this retest. Strata describe the latest eligible known meal. A forecast origin with no qualifying recent meal uses the M0 correction. The accompanying CSVs include every variant, all four context features and all three horizons.

**Known inputs**

| Context        | Group               |   Windows |   M0 MAE |   M2 MAE |   Overall Δ pp |
|:---------------|:--------------------|----------:|---------:|---------:|---------------:|
| size           | 45 to <75 g         |      1768 |    18.67 |    18.81 |           0    |
| size           | <45 g               |      1405 |    14.43 |    14.49 |          -0.28 |
| size           | ≥75 g               |       808 |    21.78 |    21.95 |          -0.37 |
| time           | 06–11               |      1383 |    14.58 |    14.69 |          -0.07 |
| time           | 12–17               |      1463 |    18.55 |    18.66 |          -0.34 |
| time           | 18–23               |      1135 |    20.79 |    20.92 |          -0.09 |
| trend          | Falling             |       872 |    19.4  |    19.55 |          -0.23 |
| trend          | Rising              |       631 |    16.56 |    16.7  |          -0.16 |
| trend          | Steady              |      2478 |    17.56 |    17.67 |          -0.16 |
| active_insulin | 0.5 to <1.5 U proxy |      1117 |    18.69 |    18.77 |          -0.36 |
| active_insulin | <0.5 U proxy        |      2259 |    17.43 |    17.6  |          -0.18 |
| active_insulin | ≥1.5 U proxy        |       605 |    17.59 |    17.59 |           0.17 |

**Deployment proxy**

| Context        | Group               |   Windows |   M0 MAE |   M2 MAE |   Overall Δ pp |
|:---------------|:--------------------|----------:|---------:|---------:|---------------:|
| size           | 45 to <75 g         |      1768 |    18.69 |    18.84 |           0.06 |
| size           | <45 g               |      1405 |    14.43 |    14.49 |          -0.28 |
| size           | ≥75 g               |       808 |    22.02 |    22.2  |          -0.37 |
| time           | 06–11               |      1383 |    14.53 |    14.64 |           0    |
| time           | 12–17               |      1463 |    18.61 |    18.73 |          -0.34 |
| time           | 18–23               |      1135 |    20.97 |    21.11 |          -0.09 |
| trend          | Falling             |       872 |    19.38 |    19.53 |          -0.23 |
| trend          | Rising              |       631 |    16.62 |    16.77 |          -0.16 |
| trend          | Steady              |      2478 |    17.65 |    17.75 |          -0.12 |
| active_insulin | 0.5 to <1.5 U proxy |      1117 |    18.72 |    18.81 |          -0.36 |
| active_insulin | <0.5 U proxy        |      2259 |    17.51 |    17.68 |          -0.13 |
| active_insulin | ≥1.5 U proxy        |       605 |    17.6  |    17.61 |           0.17 |

## Guardrails, detection and physiology

| Split      | Model   |   Original guardrails / 6 |   Strict vs A0 / 2 | Strict vs M0 / 2   |
|:-----------|:--------|--------------------------:|-------------------:|:-------------------|
| testing    | M0      |                         6 |                  0 | —                  |
| testing    | M1      |                         6 |                  0 | 0.0                |
| testing    | M2      |                         6 |                  0 | 0.0                |
| testing    | M3      |                         6 |                  0 | 0.0                |
| testing    | M4      |                         6 |                  0 | 0.0                |
| testing    | M5      |                         6 |                  0 | 0.0                |
| validation | M0      |                         6 |                  0 | —                  |
| validation | M1      |                         6 |                  0 | 0.0                |
| validation | M2      |                         6 |                  0 | 0.0                |
| validation | M3      |                         6 |                  0 | 0.0                |
| validation | M4      |                         6 |                  0 | 0.0                |
| validation | M5      |                         6 |                  0 | 0.0                |

The original guardrail count combines both forecast modes and three frozen A1 seed comparators. The no-worsening objective and known-input aspiration targets are tracked separately.

| Split      | Model   | Low ≥75%   | Normal ≥80%   | High ≥70%   | Overall ≥80%   |
|:-----------|:--------|:-----------|:--------------|:------------|:---------------|
| validation | A0      | False      | False         | False       | False          |
| validation | M0      | False      | False         | False       | False          |
| validation | M1      | False      | False         | False       | False          |
| validation | M2      | False      | False         | False       | False          |
| validation | M3      | False      | False         | False       | False          |
| validation | M4      | False      | False         | False       | False          |
| validation | M5      | False      | False         | False       | False          |
| testing    | A0      | False      | False         | False       | False          |
| testing    | M0      | False      | False         | False       | False          |
| testing    | M1      | False      | False         | False       | False          |
| testing    | M2      | False      | False         | False       | False          |
| testing    | M3      | False      | False         | False       | False          |
| testing    | M4      | False      | False         | False       | False          |
| testing    | M5      | False      | False         | False       | False          |

**Known inputs at 60 minutes**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0      |            37.03 |         332 |          449 |             56.45 |          313 |           530 |
| M0      |            38.71 |         335 |          437 |             59.33 |          322 |           495 |
| M1      |            38.71 |         334 |          437 |             59.08 |          320 |           498 |
| M2      |            38.71 |         335 |          437 |             59.16 |          322 |           497 |
| M3      |            38.71 |         334 |          437 |             59.16 |          322 |           497 |
| M4      |            38.71 |         335 |          437 |             59.08 |          319 |           498 |
| M5      |            38.71 |         335 |          437 |             59    |          320 |           499 |

**Deployment proxy at 60 minutes**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0      |            37.73 |         385 |          444 |             49.88 |          243 |           610 |
| M0      |            39.69 |         394 |          430 |             52.18 |          261 |           582 |
| M1      |            39.69 |         392 |          430 |             51.68 |          258 |           588 |
| M2      |            39.69 |         393 |          430 |             51.77 |          261 |           587 |
| M3      |            39.69 |         392 |          430 |             51.77 |          260 |           587 |
| M4      |            39.69 |         393 |          430 |             51.68 |          259 |           588 |
| M5      |            39.69 |         393 |          430 |             51.6  |          258 |           589 |

| Mode             | Model   |   Negative EGP windows (%) |   Negative EGP steps (%) |   Invalid windows |
|:-----------------|:--------|---------------------------:|-------------------------:|------------------:|
| Known inputs     | A0      |                      12.51 |                     6.91 |                 0 |
| Deployment proxy | A0      |                      10.11 |                     6.14 |                 0 |
| Known inputs     | M0      |                      12.51 |                     6.91 |                 0 |
| Deployment proxy | M0      |                      10.11 |                     6.14 |                 0 |
| Known inputs     | M1      |                      12.51 |                     6.91 |                 0 |
| Deployment proxy | M1      |                      10.11 |                     6.14 |                 0 |
| Known inputs     | M2      |                      12.51 |                     6.91 |                 0 |
| Deployment proxy | M2      |                      10.11 |                     6.14 |                 0 |
| Known inputs     | M3      |                      12.51 |                     6.91 |                 0 |
| Deployment proxy | M3      |                      10.11 |                     6.14 |                 0 |
| Known inputs     | M4      |                      12.51 |                     6.91 |                 0 |
| Deployment proxy | M4      |                      10.11 |                     6.14 |                 0 |
| Known inputs     | M5      |                      12.51 |                     6.91 |                 0 |
| Deployment proxy | M5      |                      10.11 |                     6.14 |                 0 |

Negative EGP counts matched M0 window by window. A gastric correction does not change the EGP term.

| Split      | Model   |   Context windows |   Supported |   Changed tmax_g |
|:-----------|:--------|------------------:|------------:|-----------------:|
| validation | M1      |              3383 |        3308 |             2778 |
| validation | M2      |              3383 |        3307 |             2707 |
| validation | M3      |              3383 |        3294 |             2709 |
| validation | M4      |              3383 |        3286 |             2717 |
| validation | M5      |              3383 |        3340 |             3089 |
| testing    | M1      |              3981 |        3906 |             3674 |
| testing    | M2      |              3981 |        3906 |             3646 |
| testing    | M3      |              3981 |        3879 |             3583 |
| testing    | M4      |              3981 |        3872 |             3604 |
| testing    | M5      |              3981 |        3937 |             3761 |

## Other horizons and reproducibility

The 30- and 120-minute MAE, accuracy, recall and false/missed readings are included in the metrics CSVs. The only input dataset was the frozen Padova Parquet accepted under the exact research-only hash exception. The production verifier still rejected its hash. All 191 automated tests passed. [Testing audit](phase13/testing_audit.json)

[All endpoints](phase13/pooled_metrics.csv) · [Per-patient](phase13/per_patient_metrics.csv) · [Equal-weight patients](phase13/equal_patient_metrics.csv) · [Both reference comparisons](phase13/versus_references.csv) · [Meal strata](phase13/meal_strata.csv) · [Meal-stratum changes](phase13/meal_strata_versus_references.csv) · [Held-fold results](phase13/held_fold_scores.csv)
