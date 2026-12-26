# Phase 15.5 — frozen model testing and comparison

**Keep A0 in production and P15-G5 research-only.**

Evaluated the four frozen variants on 12,882 identical Padova windows from the six original testing patients. Prior experiments already evaluated these patients. The protocol and configurations were committed before this exploratory retest. A0 and A0+G2 reproduced the archived Phase 11 testing metrics, including per-patient results.

Both forecast modes used the same origin-causal R4 histories and P15-G5 decisions. The complete 120-minute actual trajectory was required before entering a patient's historical ledger. The Padova source hash still fails the production verifier and the exact-pair research override applies. [Protocol](phase15_5_protocol.md) · [Lock](phase15_5_lock.json) · [Testing audit](phase15_5/testing_audit.json)

## 60-minute testing comparison

MAE is in mg/dL. Accuracy is in percent and uses absolute error strictly below 22 mg/dL for actual low/normal and below 30 mg/dL for high.

### Known inputs

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0+G2   | 15.34 | 72.23 |    79.46 |  65.49 |     77.74 |
| A0      | 15.74 | 69.71 |    79.27 |  62.04 |     77.12 |
| R4      | 15.32 | 62.69 |    79.61 |  68.86 |     77.66 |
| P15-G5  | 15.24 | 73.91 |    79.57 |  68.28 |     78.19 |

| P15-G5 compared with   |   MAE reduction |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:-----------------------|----------------:|-----------:|--------------:|------------:|---------------:|
| A0                     |            0.5  |       4.21 |          0.29 |        6.24 |           1.07 |
| A0+G2                  |            0.1  |       1.68 |          0.11 |        2.79 |           0.45 |
| R4                     |            0.08 |      11.22 |         -0.05 |       -0.58 |           0.53 |

**Detection**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0+G2   |            38.71 |         335 |          437 |             59.33 |          322 |           495 |
| A0      |            37.03 |         332 |          449 |             56.45 |          313 |           530 |
| R4      |            29.73 |         233 |          501 |             64.09 |          326 |           437 |
| P15-G5  |            40.81 |         358 |          422 |             63.85 |          327 |           440 |

**Equal-weight testing patients**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 15.74 | 70.21 |    78.51 |  46.63 |     77.12 |
| A0+G2   | 15.34 | 71.15 |    78.71 |  49.84 |     77.74 |
| P15-G5  | 15.24 | 73.77 |    78.73 |  53.05 |     78.19 |
| R4      | 15.32 | 64.93 |    78.78 |  53.63 |     77.66 |

### Deployment proxy

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0+G2   | 17.3  | 73.77 |    76.78 |  55.79 |     74.63 |
| A0      | 17.56 | 71.11 |    76.86 |  53.16 |     74.31 |
| R4      | 17.09 | 64.38 |    77.46 |  58.26 |     74.92 |
| P15-G5  | 17.12 | 75.46 |    77.13 |  58.09 |     75.24 |

| P15-G5 compared with   |   MAE reduction |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:-----------------------|----------------:|-----------:|--------------:|------------:|---------------:|
| A0                     |            0.44 |       4.35 |          0.26 |        4.93 |           0.93 |
| A0+G2                  |            0.18 |       1.68 |          0.35 |        2.3  |           0.61 |
| R4                     |           -0.03 |      11.08 |         -0.33 |       -0.16 |           0.32 |

**Detection**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0+G2   |            39.69 |         394 |          430 |             52.18 |          261 |           582 |
| A0      |            37.73 |         385 |          444 |             49.88 |          243 |           610 |
| R4      |            31.14 |         271 |          491 |             55.71 |          256 |           539 |
| P15-G5  |            42.08 |         424 |          413 |             55.63 |          260 |           540 |

**Equal-weight testing patients**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 17.56 | 71.73 |    76.11 |  39.72 |     74.31 |
| A0+G2   | 17.3  | 72.74 |    76.03 |  42.22 |     74.63 |
| P15-G5  | 17.12 | 75.36 |    76.27 |  44.96 |     75.24 |
| R4      | 17.09 | 67.02 |    76.63 |  45.22 |     74.92 |

## Validation versus testing

Absolute cohort results summarize different patients. Paired gains versus A0+G2 within each cohort measure transfer. Positive MAE reduction and accuracy changes favor the gated model.

### Known inputs

| Model   |   Validation MAE |   Testing MAE |   Validation accuracy (%) |   Testing accuracy (%) |
|:--------|-----------------:|--------------:|--------------------------:|-----------------------:|
| A0+G2   |            16.97 |         15.34 |                     73.95 |                  77.74 |
| A0      |            17.86 |         15.74 |                     72.53 |                  77.12 |
| R4      |            16.4  |         15.32 |                     74.95 |                  77.66 |
| P15-G5  |            16.41 |         15.24 |                     75.03 |                  78.19 |

| P15-G5 vs A0+G2   |   MAE reduction |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:------------------|----------------:|-----------:|--------------:|------------:|---------------:|
| validation        |            0.56 |       3.14 |          0.78 |        3.74 |           1.08 |
| testing           |            0.1  |       1.68 |          0.11 |        2.79 |           0.45 |

### Deployment proxy

| Model   |   Validation MAE |   Testing MAE |   Validation accuracy (%) |   Testing accuracy (%) |
|:--------|-----------------:|--------------:|--------------------------:|-----------------------:|
| A0+G2   |            19.26 |         17.3  |                     70.15 |                  74.63 |
| A0      |            19.97 |         17.56 |                     68.86 |                  74.31 |
| R4      |            18.58 |         17.09 |                     71    |                  74.92 |
| P15-G5  |            18.63 |         17.12 |                     71.12 |                  75.24 |

| P15-G5 vs A0+G2   |   MAE reduction |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:------------------|----------------:|-----------:|--------------:|------------:|---------------:|
| validation        |            0.63 |       3.14 |          0.77 |         2.6 |           0.97 |
| testing           |            0.18 |       1.68 |          0.35 |         2.3 |           0.61 |

P15-G5 improved 60-minute MAE and all four accuracy measures versus A0+G2 in both cohorts. The paired overall accuracy gain fell from 1.08 to 0.45 pp with known inputs and from 0.97 to 0.61 pp in deployment. MAE gains were also smaller on testing. Thus the 60-minute direction of improvement transferred with reduced magnitude.

Compared with A0+G2, P15-G5 missed 15 and 17 fewer lows in the two test modes, with 23 and 30 additional false low calls. The extra alarms failed the strict objective. R4 retained higher high accuracy in both modes and lower deployment MAE. At 120 minutes, P15-G5 had lower overall accuracy than A0+G2 in both modes.

## Original guardrails and stricter objectives

| Split      | Model   |   Original guardrails / 6 | Strict vs A0+G2 / 2   |   Low recovery / 2 |   Joint goal / 2 |
|:-----------|:--------|--------------------------:|:----------------------|-------------------:|-----------------:|
| testing    | A0+G2   |                         6 | —                     |                  2 |                0 |
| testing    | P15-G5  |                         6 | 0.0                   |                  2 |                0 |
| testing    | R4      |                         0 | 0.0                   |                  0 |                0 |
| validation | A0+G2   |                         6 | —                     |                  2 |                0 |
| validation | P15-G5  |                         6 | 0.0                   |                  2 |                0 |
| validation | R4      |                         3 | 0.0                   |                  0 |                0 |

Original guardrails use three frozen A1 comparators at two modes. The strict check requires improving both low and high accuracy while preserving normal accuracy, overall MAE and detection against A0+G2. The separate Phase 15 goal requires recovering A0+G2 low accuracy and recall while retaining R4 high accuracy and MAE.

## 30- and 120-minute test results

### Known inputs

|   Minutes | Model   |   Low MAE |   Normal MAE |   High MAE |   Overall MAE |   Low |   Normal |   High |   Overall |
|----------:|:--------|----------:|-------------:|-----------:|--------------:|------:|---------:|-------:|----------:|
|        30 | A0+G2   |     11.59 |        11.43 |      22.87 |         12.4  | 89.68 |    87.32 |  71.45 |     86.11 |
|        30 | A0      |     11.72 |        11.51 |      24.39 |         12.6  | 89.55 |    87.37 |  69.52 |     85.99 |
|        30 | R4      |     11.7  |        11.07 |      20.48 |         11.9  | 89.27 |    88.42 |  75.51 |     87.38 |
|        30 | P15-G5  |     10.72 |        11.14 |      20.93 |         11.94 | 91.33 |    88.03 |  75.32 |     87.14 |
|       120 | A0+G2   |     22.71 |        17.62 |      27.93 |         18.75 | 52.49 |    68.86 |  61.21 |     67.32 |
|       120 | A0      |     24.54 |        17.33 |      30.85 |         18.85 | 47.65 |    69.84 |  57.05 |     67.54 |
|       120 | R4      |     28.33 |        17.75 |      26.12 |         19.03 | 37.53 |    68.23 |  65.18 |     66.26 |
|       120 | P15-G5  |     23.76 |        18.02 |      27.24 |         19.1  | 50.28 |    67.52 |  63.58 |     66.23 |

### Deployment proxy

|   Minutes | Model   |   Low MAE |   Normal MAE |   High MAE |   Overall MAE |   Low |   Normal |   High |   Overall |
|----------:|:--------|----------:|-------------:|-----------:|--------------:|------:|---------:|-------:|----------:|
|        30 | A0+G2   |     10.95 |        11.25 |      22.87 |         12.21 | 91.2  |    87.85 |  71.45 |     86.66 |
|        30 | A0      |     11.13 |        11.34 |      24.39 |         12.43 | 90.78 |    87.72 |  69.52 |     86.36 |
|        30 | R4      |     11.07 |        10.9  |      20.48 |         11.72 | 90.65 |    89    |  75.51 |     87.95 |
|        30 | P15-G5  |     10.1  |        10.99 |      20.93 |         11.78 | 92.85 |    88.56 |  75.32 |     87.69 |
|       120 | A0+G2   |     22.13 |        20.74 |      77.77 |         25.5  | 54.43 |    63.86 |  22.42 |     59.93 |
|       120 | A0      |     24.08 |        20.28 |      77.82 |         25.22 | 49.03 |    64.98 |  21.67 |     60.53 |
|       120 | R4      |     27.71 |        19.89 |      73.99 |         24.77 | 38.92 |    64.87 |  22.99 |     59.98 |
|       120 | P15-G5  |     23.17 |        20.59 |      75.89 |         25.27 | 52.22 |    63.63 |  22.99 |     59.66 |

All 199 automated tests passed.

[All endpoints](phase15_5/pooled_metrics.csv) · [Per-patient results](phase15_5/per_patient_metrics.csv) · [Equal-weight patients](phase15_5/equal_patient_metrics.csv) · [Paired changes](phase15_5/versus_references.csv) · [Baseline parity](phase15_5/baseline_reproduction.csv) · [Validation versus testing](phase15_5/validation_vs_testing.csv)
