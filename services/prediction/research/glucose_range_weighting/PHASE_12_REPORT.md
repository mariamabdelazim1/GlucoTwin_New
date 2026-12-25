# Phase 12 — adaptive insulin absorption personalization

**Keep A0 in production. Keep insulin personalization in research.**

The development folds selected **14 days** with a strength cap of **0.50**. The A0 checkpoint and Phase 11 gastric adjustment stayed frozen. I1 changed only tmax_i after parameter estimation, and both I1 arms used the same correction. A0 and A0+G2 reproduced the Phase 11 results.

Validation used 10,881 windows. The exploratory retest used the same 12,882 Padova windows from six patients, after the configuration and validation evidence were committed. Earlier testing exposure limits the confirmation. [Protocol](phase12_protocol.md) · [Test lock](phase12/locked_test_selection.json)

## 60-minute results

MAE is in mg/dL. Accuracy is in percent. Positive MAE reductions and accuracy-point changes favor the candidate. Errors must be strictly below 22 mg/dL in low and normal glucose and below 30 mg/dL in high glucose.

### Known inputs

| Model    |   MAE |   Low |   Normal |   High |   Overall |
|:---------|------:|------:|---------:|-------:|----------:|
| A0       | 15.74 | 69.71 |    79.27 |  62.04 |     77.12 |
| A0+G2    | 15.34 | 72.23 |    79.46 |  65.49 |     77.74 |
| A0+I1    | 15.72 | 70.83 |    79.02 |  62.94 |     77.05 |
| A0+G2+I1 | 15.35 | 72.93 |    79.15 |  66.72 |     77.64 |

| Model    | Compared with   |   MAE reduction |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:---------|:----------------|----------------:|-----------:|--------------:|------------:|---------------:|
| A0+I1    | A0              |            0.03 |       1.12 |         -0.26 |        0.9  |          -0.07 |
| A0+G2+I1 | A0              |            0.39 |       3.23 |         -0.12 |        4.68 |           0.52 |
| A0+I1    | A0+G2           |           -0.37 |      -1.4  |         -0.44 |       -2.55 |          -0.69 |
| A0+G2+I1 | A0+G2           |           -0.01 |       0.7  |         -0.3  |        1.23 |          -0.1  |

**Equal-weight testing patients**

| Model    |   MAE |   Low |   Normal |   High |   Overall |
|:---------|------:|------:|---------:|-------:|----------:|
| A0       | 15.74 | 70.21 |    78.51 |  46.63 |     77.12 |
| A0+G2    | 15.34 | 71.15 |    78.71 |  49.84 |     77.74 |
| A0+G2+I1 | 15.35 | 71.09 |    78.43 |  51.17 |     77.64 |
| A0+I1    | 15.72 | 70.03 |    78.27 |  47.94 |     77.05 |

**Validation**

| Model    |   MAE |   Low |   Normal |   High |   Overall |
|:---------|------:|------:|---------:|-------:|----------:|
| A0       | 17.86 | 62.35 |    75.15 |  46.55 |     72.53 |
| A0+G2    | 16.97 | 70.2  |    76.29 |  49.26 |     73.95 |
| A0+I1    | 17.35 | 64.71 |    76.31 |  46.43 |     73.61 |
| A0+G2+I1 | 16.47 | 72.94 |    77.38 |  50.51 |     75.09 |

### Deployment proxy

| Model    |   MAE |   Low |   Normal |   High |   Overall |
|:---------|------:|------:|---------:|-------:|----------:|
| A0       | 17.56 | 71.11 |    76.86 |  53.16 |     74.31 |
| A0+G2    | 17.3  | 73.77 |    76.78 |  55.79 |     74.63 |
| A0+I1    | 17.58 | 72.23 |    76.54 |  53.49 |     74.13 |
| A0+G2+I1 | 17.34 | 74.47 |    76.53 |  56.7  |     74.55 |

| Model    | Compared with   |   MAE reduction |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:---------|:----------------|----------------:|-----------:|--------------:|------------:|---------------:|
| A0+I1    | A0              |           -0.01 |       1.12 |         -0.32 |        0.33 |          -0.18 |
| A0+G2+I1 | A0              |            0.22 |       3.37 |         -0.33 |        3.53 |           0.24 |
| A0+I1    | A0+G2           |           -0.28 |      -1.54 |         -0.24 |       -2.3  |          -0.5  |
| A0+G2+I1 | A0+G2           |           -0.04 |       0.7  |         -0.25 |        0.9  |          -0.09 |

**Equal-weight testing patients**

| Model    |   MAE |   Low |   Normal |   High |   Overall |
|:---------|------:|------:|---------:|-------:|----------:|
| A0       | 17.56 | 71.73 |    76.11 |  39.72 |     74.31 |
| A0+G2    | 17.3  | 72.74 |    76.03 |  42.22 |     74.63 |
| A0+G2+I1 | 17.34 | 72.68 |    75.8  |  43.29 |     74.55 |
| A0+I1    | 17.58 | 71.55 |    75.8  |  40.51 |     74.13 |

**Validation**

| Model    |   MAE |   Low |   Normal |   High |   Overall |
|:---------|------:|------:|---------:|-------:|----------:|
| A0       | 19.97 | 63.14 |    71.5  |  41.45 |     68.86 |
| A0+G2    | 19.26 | 71.76 |    72.59 |  42.81 |     70.15 |
| A0+I1    | 19.47 | 65.49 |    72.56 |  41.56 |     69.88 |
| A0+G2+I1 | 18.77 | 74.51 |    73.59 |  43.94 |     71.21 |

A0+G2 had the best overall 60-minute test MAE and accuracy in both modes. Adding I1 improved its known-input low accuracy by 0.70 pp and high accuracy by 1.23 pp. Normal accuracy changed by -0.30 pp and overall accuracy by -0.10 pp. The combined model gained 1.14 pp overall on known-input validation.

Against A0+G2, the combined model generated 27 more false low alarms with known inputs and 32 more under the deployment proxy. False high alarms decreased by 31 in each mode. The added low alarms and lower normal accuracy limit the case for I1.

## Development folds and historical response coverage

The frozen A0 model had training exposure to all 17 development patients. Hyperparameter selection held out each fold from the rule ranking and then scored that fold. The final shared rule passed 4/12 development screen comparisons across folds, arms, and modes. Across the three held-fold selections, 3/12 comparisons passed.

|   Held fold | Selection folds   | Chosen rule    |   Held passes / 4 |   Balanced accuracy Δ pp |   MAE Δ |
|------------:|:------------------|:---------------|------------------:|-------------------------:|--------:|
|           1 | 2,3               | I1_14d_cap0.25 |                 3 |                    -0.44 |   -0.07 |
|           2 | 1,3               | I1_14d_cap0.5  |                 0 |                    -0.09 |    0.03 |
|           3 | 1,2               | I1_14d_cap0.5  |                 0 |                    -0.96 |    0.04 |

Development retained 4,820 logged bolus responses, including 4,820 with co-announced meals. Validation retained 1,355 and testing retained 1,692 responses. The isolation rules control recent boluses, residual bolus insulin, and other announced meals. The paired error check under A0 and prequential G2 makes the correction less sensitive to the assumed gastric timing. Co-announced treatment still limits causal separation.

| Split      |   Forecast windows |   I1 changed tmax_i |
|:-----------|-------------------:|--------------------:|
| validation |              10881 |                9781 |
| testing    |              12882 |               10615 |

## Guardrails and physiological validity

| Split      | Model    |   Original guardrails / 6 |   Strict objective / 2 |
|:-----------|:---------|--------------------------:|-----------------------:|
| testing    | A0+G2    |                         6 |                      0 |
| testing    | A0+G2+I1 |                         6 |                      0 |
| testing    | A0+I1    |                         6 |                      0 |
| validation | A0+G2    |                         6 |                      0 |
| validation | A0+G2+I1 |                         6 |                      0 |
| validation | A0+I1    |                         3 |                      0 |

Each guardrail count uses three frozen A1 seed comparators and two modes. The four additional target columns below judge the known-input 60-minute outcome separately.

| Split      | Model    | Low ≥75%   | Normal ≥80%   | High ≥70%   | Overall ≥80%   |
|:-----------|:---------|:-----------|:--------------|:------------|:---------------|
| validation | A0       | False      | False         | False       | False          |
| validation | A0+G2    | False      | False         | False       | False          |
| validation | A0+I1    | False      | False         | False       | False          |
| validation | A0+G2+I1 | False      | False         | False       | False          |
| testing    | A0       | False      | False         | False       | False          |
| testing    | A0+G2    | False      | False         | False       | False          |
| testing    | A0+I1    | False      | False         | False       | False          |
| testing    | A0+G2+I1 | False      | False         | False       | False          |

| Mode             | Model    |   Negative EGP windows (%) |   Negative EGP steps (%) |   Invalid windows |
|:-----------------|:---------|---------------------------:|-------------------------:|------------------:|
| Known inputs     | A0       |                      12.51 |                     6.91 |                 0 |
| Deployment proxy | A0       |                      10.11 |                     6.14 |                 0 |
| Known inputs     | A0+G2    |                      12.51 |                     6.91 |                 0 |
| Deployment proxy | A0+G2    |                      10.11 |                     6.14 |                 0 |
| Known inputs     | A0+I1    |                      12.76 |                     7.14 |                 0 |
| Deployment proxy | A0+I1    |                      10.32 |                     6.39 |                 0 |
| Known inputs     | A0+G2+I1 |                      12.76 |                     7.14 |                 0 |
| Deployment proxy | A0+G2+I1 |                      10.32 |                     6.39 |                 0 |

| Model    | Parameter   |   P05 minutes |   Median minutes |   P95 minutes |
|:---------|:------------|--------------:|-----------------:|--------------:|
| A0       | tmax_i      |         49.62 |           104.36 |        138.34 |
| A0       | tmax_g      |         35.14 |            67.46 |        106.39 |
| A0+G2    | tmax_i      |         49.62 |           104.36 |        138.34 |
| A0+G2    | tmax_g      |         34.23 |            61.02 |        106.76 |
| A0+I1    | tmax_i      |         52.77 |           102.05 |        133.12 |
| A0+I1    | tmax_g      |         35.14 |            67.46 |        106.39 |
| A0+G2+I1 | tmax_i      |         52.77 |           102.05 |        133.12 |
| A0+G2+I1 | tmax_g      |         34.23 |            61.02 |        106.76 |

## 30- and 120-minute testing results

### Known inputs

|   Minutes | Model    |   Low MAE |   Normal MAE |   High MAE |   Overall MAE |   Low |   Normal |   High |   Overall |
|----------:|:---------|----------:|-------------:|-----------:|--------------:|------:|---------:|-------:|----------:|
|        30 | A0       |     11.72 |        11.51 |      24.39 |         12.6  | 89.55 |    87.37 |  69.52 |     85.99 |
|        30 | A0+G2    |     11.59 |        11.43 |      22.87 |         12.4  | 89.68 |    87.32 |  71.45 |     86.11 |
|        30 | A0+I1    |     11.7  |        11.59 |      23.63 |         12.61 | 89.55 |    87.03 |  70.81 |     85.8  |
|        30 | A0+G2+I1 |     11.58 |        11.52 |      22.17 |         12.42 | 90.23 |    87.04 |  72.56 |     86    |
|       120 | A0       |     24.54 |        17.33 |      30.85 |         18.85 | 47.65 |    69.84 |  57.05 |     67.54 |
|       120 | A0+G2    |     22.71 |        17.62 |      27.93 |         18.75 | 52.49 |    68.86 |  61.21 |     67.32 |
|       120 | A0+I1    |     23.89 |        17.46 |      30.41 |         18.89 | 48.89 |    69.31 |  57.9  |     67.23 |
|       120 | A0+G2+I1 |     22.12 |        17.82 |      27.86 |         18.89 | 54.29 |    68.13 |  63.1  |     66.94 |

**Known inputs detection at 60 minutes**

| Model    |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:---------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0       |            37.03 |         332 |          449 |             56.45 |          313 |           530 |
| A0+G2    |            38.71 |         335 |          437 |             59.33 |          322 |           495 |
| A0+I1    |            38.01 |         351 |          442 |             55.88 |          285 |           537 |
| A0+G2+I1 |            39.27 |         362 |          433 |             60.23 |          291 |           484 |

### Deployment proxy

|   Minutes | Model    |   Low MAE |   Normal MAE |   High MAE |   Overall MAE |   Low |   Normal |   High |   Overall |
|----------:|:---------|----------:|-------------:|-----------:|--------------:|------:|---------:|-------:|----------:|
|        30 | A0       |     11.13 |        11.34 |      24.39 |         12.43 | 90.78 |    87.72 |  69.52 |     86.36 |
|        30 | A0+G2    |     10.95 |        11.25 |      22.87 |         12.21 | 91.2  |    87.85 |  71.45 |     86.66 |
|        30 | A0+I1    |     11.12 |        11.42 |      23.63 |         12.43 | 90.78 |    87.38 |  70.81 |     86.17 |
|        30 | A0+G2+I1 |     10.95 |        11.34 |      22.17 |         12.23 | 91.47 |    87.57 |  72.56 |     86.52 |
|       120 | A0       |     24.08 |        20.28 |      77.82 |         25.22 | 49.03 |    64.98 |  21.67 |     60.53 |
|       120 | A0+G2    |     22.13 |        20.74 |      77.77 |         25.5  | 54.43 |    63.86 |  22.42 |     59.93 |
|       120 | A0+I1    |     23.42 |        20.48 |      77.74 |         25.34 | 50.42 |    64.31 |  22.14 |     60.07 |
|       120 | A0+G2+I1 |     21.53 |        20.99 |      77.78 |         25.68 | 56.23 |    62.95 |  23.18 |     59.31 |

**Deployment proxy detection at 60 minutes**

| Model    |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:---------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0       |            37.73 |         385 |          444 |             49.88 |          243 |           610 |
| A0+G2    |            39.69 |         394 |          430 |             52.18 |          261 |           582 |
| A0+I1    |            38.71 |         403 |          437 |             48.81 |          215 |           623 |
| A0+G2+I1 |            40.25 |         426 |          426 |             52.34 |          230 |           580 |

The canonical Padova Parquet was the only dataset. It fails the production hash check, so the locked exact-pair research exception remains in force. All 189 automated tests passed. [Testing audit and hash disclosure](phase12/testing_audit.json)

[All endpoints](phase12/report_pooled_metrics.csv) · [Per-patient results](phase12/report_per_patient_metrics.csv) · [Equal-weight patients](phase12/report_equal_patient_metrics.csv) · [Paired changes](phase12/report_versus_references.csv) · [Parameter distributions](phase12/report_parameter_distributions.csv) · [Fold scores](phase12/fold_screen.csv)
