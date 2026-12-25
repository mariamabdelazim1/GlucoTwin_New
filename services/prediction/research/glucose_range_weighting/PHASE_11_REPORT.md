# Phase 11 — adaptive personalization on A0

**Keep frozen A0 in production.**

The exact Phase 7 G0 and Phase 9 G2 procedures were transferred to frozen A0. The GRU and the seven output bounds stayed fixed. Only gastric timing changed, using same-patient completed historical meal responses. A0 and the transferred variants are deterministic. The three A1 seeds provide guardrail comparators.

The development screen selected **A0** and validation evaluated that choice and the original transfers before the test lock. The 12,882 test windows match Phase 10.5 exactly across the six Padova patients. This is exploratory retesting because the outcomes had been exposed in previous phases. [Protocol and exposure](phase11_protocol.md) · [Committed test lock](phase11/locked_test_selection.json)

## 60-minute before and after

MAE is in mg/dL. Accuracy is in percent using strict <22 mg/dL for actual low and normal glucose and <30 mg/dL for actual high glucose.

### Known inputs

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 15.74 | 69.71 |    79.27 |  62.04 |     77.12 |
| A0+G0   | 15.51 | 70.83 |    79.25 |  63.85 |     77.32 |
| A0+G2   | 15.34 | 72.23 |    79.46 |  65.49 |     77.74 |

| Model   |   MAE reduction vs A0 |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:--------|----------------------:|-----------:|--------------:|------------:|---------------:|
| A0+G0   |                  0.23 |       1.12 |         -0.03 |        1.81 |           0.21 |
| A0+G2   |                  0.4  |       2.52 |          0.18 |        3.45 |           0.62 |

**Equal-weight testing patients**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 15.74 | 70.21 |    78.51 |  46.63 |     77.12 |
| A0+G0   | 15.51 | 70.42 |    78.49 |  48.56 |     77.32 |
| A0+G2   | 15.34 | 71.15 |    78.71 |  49.84 |     77.74 |

**Validation**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 17.86 | 62.35 |    75.15 |  46.55 |     72.53 |
| A0+G0   | 17.32 | 65.88 |    76    |  46.77 |     73.39 |
| A0+G2   | 16.97 | 70.2  |    76.29 |  49.26 |     73.95 |

### Deployment proxy

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 17.56 | 71.11 |    76.86 |  53.16 |     74.31 |
| A0+G0   | 17.43 | 72.37 |    76.67 |  54.72 |     74.36 |
| A0+G2   | 17.3  | 73.77 |    76.78 |  55.79 |     74.63 |

| Model   |   MAE reduction vs A0 |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:--------|----------------------:|-----------:|--------------:|------------:|---------------:|
| A0+G0   |                  0.13 |       1.26 |         -0.19 |        1.56 |           0.05 |
| A0+G2   |                  0.26 |       2.66 |         -0.08 |        2.63 |           0.33 |

**Equal-weight testing patients**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 17.56 | 71.73 |    76.11 |  39.72 |     74.31 |
| A0+G0   | 17.43 | 72.01 |    75.92 |  41.4  |     74.36 |
| A0+G2   | 17.3  | 72.74 |    76.03 |  42.22 |     74.63 |

**Validation**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 19.97 | 63.14 |    71.5  |  41.45 |     68.86 |
| A0+G0   | 19.51 | 67.45 |    72.27 |  41.45 |     69.65 |
| A0+G2   | 19.26 | 71.76 |    72.59 |  42.81 |     70.15 |

A0+G2 had the lowest 60-minute test MAE in both modes. Under the deployment proxy it changed normal accuracy by -0.08 pp and added 9 false lows and 18 false highs. With known inputs it added 3 false lows and 9 false highs. These changes passed the original guardrail tolerances and failed the stricter no-worsening objective.

## Development decision and acceptance

| Variant                |   Objective passes / 2 |   Guardrail passes / 6 | Qualified   |
|:-----------------------|-----------------------:|-----------------------:|:------------|
| A0+G2 gain scale 0.75  |                      0 |                      0 | False       |
| A0+G2                  |                      0 |                      0 | False       |
| A0+G2 gain scale 0.125 |                      0 |                      0 | False       |
| A0+G0 strength 0.125   |                      0 |                      0 | False       |
| A0+G0                  |                      0 |                      0 | False       |
| A0+G0 strength 0.5     |                      0 |                      0 | False       |

| Split      | Model   |   Joint objective passes / 2 |   Guardrail passes / 6 |
|:-----------|:--------|-----------------------------:|-----------------------:|
| testing    | A0+G0   |                            0 |                      6 |
| testing    | A0+G2   |                            0 |                      6 |
| validation | A0+G0   |                            0 |                      3 |
| validation | A0+G2   |                            0 |                      6 |

The joint objective requires improvement in both low and high accuracy with normal accuracy, overall MAE, recall and false-positive rates preserved. The six original guardrail comparisons use both forecast modes and three A1 seeds. These are six comparator checks on one A0 model per variant. Development patients were used in the original A0 training, so development scores support setting selection only.

## Previous G2 comparison

Changes compare A0+G2 to archived R3+G2 on the same Padova validation and testing windows. Positive MAE reduction or accuracy change favors A0+G2.

| Split      | Mode             |   MAE reduction |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:-----------|:-----------------|----------------:|-----------:|--------------:|------------:|---------------:|
| validation | Known inputs     |           -0.85 |       4.84 |         -0.99 |       -7.55 |          -1.39 |
| validation | Deployment proxy |           -0.96 |       4.84 |         -1.18 |       -6.72 |          -1.49 |
| testing    | Known inputs     |            0.28 |       0.23 |          0.44 |        5.89 |           0.95 |
| testing    | Deployment proxy |            0.32 |       0.79 |          0.6  |        3.7  |           0.9  |

## 30- and 120-minute testing accuracy

### Known inputs

|   Minutes | Model   |   Low MAE |   Normal MAE |   High MAE |   Overall MAE |   Low |   Normal |   High |   Overall |
|----------:|:--------|----------:|-------------:|-----------:|--------------:|------:|---------:|-------:|----------:|
|        30 | A0      |     11.72 |        11.51 |      24.39 |         12.6  | 89.55 |    87.37 |  69.52 |     85.99 |
|        30 | A0+G0   |     11.64 |        11.46 |      23.45 |         12.48 | 89.68 |    87.24 |  70.99 |     86.01 |
|        30 | A0+G2   |     11.59 |        11.43 |      22.87 |         12.4  | 89.68 |    87.32 |  71.45 |     86.11 |
|       120 | A0      |     24.54 |        17.33 |      30.85 |         18.85 | 47.65 |    69.84 |  57.05 |     67.54 |
|       120 | A0+G0   |     23.38 |        17.53 |      28.91 |         18.79 | 50.42 |    69.12 |  59.98 |     67.32 |
|       120 | A0+G2   |     22.71 |        17.62 |      27.93 |         18.75 | 52.49 |    68.86 |  61.21 |     67.32 |

### Deployment proxy

|   Minutes | Model   |   Low MAE |   Normal MAE |   High MAE |   Overall MAE |   Low |   Normal |   High |   Overall |
|----------:|:--------|----------:|-------------:|-----------:|--------------:|------:|---------:|-------:|----------:|
|        30 | A0      |     11.13 |        11.34 |      24.39 |         12.43 | 90.78 |    87.72 |  69.52 |     86.36 |
|        30 | A0+G0   |     11.02 |        11.29 |      23.45 |         12.3  | 91.2  |    87.74 |  70.99 |     86.52 |
|        30 | A0+G2   |     10.95 |        11.25 |      22.87 |         12.21 | 91.2  |    87.85 |  71.45 |     86.66 |
|       120 | A0      |     24.08 |        20.28 |      77.82 |         25.22 | 49.03 |    64.98 |  21.67 |     60.53 |
|       120 | A0+G0   |     22.85 |        20.6  |      77.64 |         25.4  | 52.08 |    64.17 |  22.42 |     60.07 |
|       120 | A0+G2   |     22.13 |        20.74 |      77.77 |         25.5  | 54.43 |    63.86 |  22.42 |     59.93 |

## 60-minute detection and physiological validity

**Known inputs**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0      |            37.03 |         332 |          449 |             56.45 |          313 |           530 |
| A0+G0   |            38.01 |         334 |          442 |             57.35 |          314 |           519 |
| A0+G2   |            38.71 |         335 |          437 |             59.33 |          322 |           495 |

**Deployment proxy**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0      |            37.73 |         385 |          444 |             49.88 |          243 |           610 |
| A0+G0   |            38.99 |         391 |          435 |             50.53 |          255 |           602 |
| A0+G2   |            39.69 |         394 |          430 |             52.18 |          261 |           582 |

| Mode             | Model   |   Negative EGP windows (%) |   Negative EGP timesteps (%) |   Invalid windows |
|:-----------------|:--------|---------------------------:|-----------------------------:|------------------:|
| Known inputs     | A0      |                      12.51 |                         6.91 |                 0 |
| Deployment proxy | A0      |                      10.11 |                         6.14 |                 0 |
| Known inputs     | A0+G0   |                      12.51 |                         6.91 |                 0 |
| Deployment proxy | A0+G0   |                      10.11 |                         6.14 |                 0 |
| Known inputs     | A0+G2   |                      12.51 |                         6.91 |                 0 |
| Deployment proxy | A0+G2   |                      10.11 |                         6.14 |                 0 |

Every variant preserved A0's negative endogenous glucose production count on each matched window. The correction affects gastric timing and leaves insulin-driven EGP unchanged.

| Model   |   Proposed corrections |   Changed gastric timing |
|:--------|-----------------------:|-------------------------:|
| A0+G0   |                  11920 |                    11920 |
| A0+G2   |                  10775 |                    10775 |

The Padova Parquet still fails the production hash check. The exact-pair research exception remains in force. A0 reproduced the archived Phase 9 validation and Phase 10.5 testing benchmarks. Neither external patient data nor new model weights were used. All 186 automated tests passed. [Testing audit](phase11/testing_audit.json)

[All MAE, accuracy and detection](phase11/pooled_metrics.csv) · [Per-patient results](phase11/per_patient_metrics.csv) · [Equal-weight results](phase11/equal_patient_metrics.csv) · [Changes vs A0](phase11/vs_a0.csv) · [Original guardrails](phase11/all_acceptance.csv) · [Joint objective checks](phase11/all_objective_checks.csv)
