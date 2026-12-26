# Phase 14 — patient-specific residual correction

**Keep A0 in production.**

Development settings were selected on the 17 development patients and committed before reading the six validation patients. All candidates share the same 10,881 validation windows per mode. Testing patients were excluded. The development fold comparisons do not erase A0's prior training exposure.
A0+G2 remained frozen. Corrections are bounded output postprocessing based on completed causal baseline forecasts. Neither the physiological simulator nor dose optimizers receive a residual correction.

## Remaining A0+G2 errors

Negative signed bias means underprediction. The patient table uses known-input 60-minute validation forecasts. The error directions compare each forecast with observed glucose. Diagnostic CSVs include both modes and all horizons.

| Patient        |   Windows |   Under |   Over |   Bias mg/dL | Low bias   |   Normal bias |   High bias |
|:---------------|----------:|--------:|-------:|-------------:|:-----------|--------------:|------------:|
| adolescent#003 |      2147 |     809 |   1338 |         5.17 | 24.08      |          6.12 |       -9.22 |
| adolescent#006 |      2147 |    1230 |    917 |        -0.51 | —          |          0.03 |      -17.6  |
| adult#003      |      2147 |    1455 |    692 |        -9.11 | —          |         -8.66 |      -33.89 |
| adult#010      |      2147 |     932 |   1215 |         3.46 | 17.08      |          4.28 |       -8.82 |
| child#003      |       146 |      63 |     83 |         6.86 | 44.59      |          6.32 |      -55.71 |
| child#010      |      2147 |    1125 |   1022 |        -8.85 | 11.52      |          2.05 |      -53.43 |

| Mode             | Condition         |   Windows |   MAE |   Bias mg/dL |   Accuracy (%) |
|:-----------------|:------------------|----------:|------:|-------------:|---------------:|
| Known inputs     | normal_to_high    |       690 | 40.27 |       -37.15 |          46.09 |
| Known inputs     | normal_to_low     |       148 | 18.61 |        18.31 |          66.22 |
| Known inputs     | rapid_recent_rise |      1026 | 24.82 |        -5.73 |          59.26 |
| Known inputs     | rapid_recent_fall |      1157 | 15.87 |         7.95 |          75.11 |
| Known inputs     | rapid_future_rise |       711 | 42.13 |       -39.34 |          37.55 |
| Known inputs     | rapid_future_fall |       410 | 25.14 |        19.6  |          54.15 |
| Deployment proxy | normal_to_high    |       690 | 52.5  |       -49.33 |          37.83 |
| Deployment proxy | normal_to_low     |       148 | 18.32 |        18.02 |          66.89 |
| Deployment proxy | rapid_recent_rise |      1026 | 25.53 |        -6.92 |          57.99 |
| Deployment proxy | rapid_recent_fall |      1157 | 16.71 |         6.29 |          73.9  |
| Deployment proxy | rapid_future_rise |       711 | 57.79 |       -55.37 |          29.4  |
| Deployment proxy | rapid_future_fall |       410 | 25.1  |        19.47 |          54.88 |

At 60 minutes with known inputs, every validation patient with high outcomes showed mean underprediction in the high range. Every patient with low outcomes showed mean overprediction in the low range. The pooled transition results show the same pattern, particularly for rapid realized rises and falls.

## Development settings locked for validation

| Variant   | Methods   |   Lookback days |   Max correction mg/dL |   All-fold passes / 6 |   Held-fold passes / 6 |
|:----------|:----------|----------------:|-----------------------:|----------------------:|-----------------------:|
| R1        | R1        |              14 |                     12 |                     0 |                      0 |
| R2        | R2        |              14 |                     12 |                     0 |                      0 |
| R3        | R3        |              14 |                     12 |                     1 |                      1 |
| R4        | R4        |               7 |                      8 |                     0 |                      0 |
| R5        | R1 + R3   |              14 |                     12 |                     2 |                      2 |

## 60-minute validation results

MAE is in mg/dL. Accuracy uses absolute error strictly below 22 mg/dL for actual low and normal glucose and below 30 mg/dL for actual high glucose.

### Known inputs

Lowest overall MAE was **R4**. Highest overall accuracy was **R4**.

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0+G2   | 16.97 | 70.2  |    76.29 |  49.26 |     73.95 |
| A0      | 17.86 | 62.35 |    75.15 |  46.55 |     72.53 |
| R1      | 16.98 | 46.67 |    75.07 |  55.38 |     72.81 |
| R2      | 17.02 | 46.27 |    75.2  |  55.49 |     72.93 |
| R3      | 16.74 | 47.45 |    76.21 |  53.57 |     73.7  |
| R4      | 16.4  | 65.88 |    77.15 |  53.23 |     74.95 |
| R5      | 16.62 | 65.1  |    77.41 |  50.06 |     74.9  |

| Model vs A0+G2   |   MAE reduction |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:-----------------|----------------:|-----------:|--------------:|------------:|---------------:|
| R1               |           -0.01 |     -23.53 |         -1.22 |        6.12 |          -1.15 |
| R2               |           -0.05 |     -23.92 |         -1.09 |        6.23 |          -1.03 |
| R3               |            0.23 |     -22.75 |         -0.08 |        4.3  |          -0.26 |
| R4               |            0.57 |      -4.31 |          0.86 |        3.96 |           0.99 |
| R5               |            0.35 |      -5.1  |          1.12 |        0.79 |           0.95 |

**Equal-weight validation patients**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 20.05 | 47.23 |    71.6  |  57.19 |     67.43 |
| A0+G2   | 19.3  | 47.44 |    72.85 |  58.07 |     68.64 |
| R1      | 19.34 | 44.53 |    70.79 |  61.84 |     67.35 |
| R2      | 19.41 | 44.39 |    70.76 |  62.03 |     67.34 |
| R3      | 18.97 | 43.79 |    70.99 |  62.34 |     67.57 |
| R4      | 18.67 | 48    |    73.72 |  58.92 |     69.48 |
| R5      | 18.93 | 48.74 |    72.36 |  61.19 |     68.59 |

**Detection**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0+G2   |            34.9  |          47 |          166 |             51.42 |          260 |           429 |
| A0      |            25.1  |          34 |          191 |             39.52 |          269 |           534 |
| R1      |             9.41 |          13 |          231 |             62.29 |          353 |           333 |
| R2      |             9.02 |          13 |          232 |             62.63 |          358 |           330 |
| R3      |            12.94 |          17 |          222 |             60.02 |          299 |           353 |
| R4      |            24.71 |          32 |          192 |             58.44 |          296 |           367 |
| R5      |            32.16 |          40 |          173 |             53.91 |          308 |           407 |

### Deployment proxy

Lowest overall MAE was **R4**. Highest overall accuracy was **R5**.

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0+G2   | 19.26 | 71.76 |    72.59 |  42.81 |     70.15 |
| A0      | 19.97 | 63.14 |    71.5  |  41.45 |     68.86 |
| R1      | 19.07 | 49.02 |    71.36 |  46.21 |     68.8  |
| R2      | 19.12 | 48.63 |    71.39 |  46.32 |     68.83 |
| R3      | 18.81 | 49.8  |    72.56 |  44.51 |     69.75 |
| R4      | 18.58 | 67.45 |    73.46 |  44.96 |     71    |
| R5      | 18.78 | 67.06 |    73.7  |  42.7  |     71.03 |

| Model vs A0+G2   |   MAE reduction |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:-----------------|----------------:|-----------:|--------------:|------------:|---------------:|
| R1               |            0.19 |     -22.75 |         -1.22 |        3.4  |          -1.35 |
| R2               |            0.14 |     -23.14 |         -1.19 |        3.51 |          -1.32 |
| R3               |            0.46 |     -21.96 |         -0.02 |        1.7  |          -0.4  |
| R4               |            0.69 |      -4.31 |          0.87 |        2.15 |           0.85 |
| R5               |            0.48 |      -4.71 |          1.12 |       -0.11 |           0.88 |

**Equal-weight validation patients**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 21.93 | 48.5  |    69.25 |  46.32 |     64.55 |
| A0+G2   | 21.33 | 48.98 |    70.45 |  46.76 |     65.64 |
| R1      | 21.21 | 46.32 |    68.43 |  47.48 |     64.18 |
| R2      | 21.27 | 46.19 |    68.15 |  47.66 |     63.99 |
| R3      | 20.78 | 45.58 |    68.68 |  48.01 |     64.45 |
| R4      | 20.63 | 49.53 |    71.34 |  46.07 |     66.36 |
| R5      | 20.82 | 50.4  |    69.83 |  47.41 |     65.42 |

**Detection**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0+G2   |            35.29 |          61 |          165 |             46.89 |          236 |           469 |
| A0      |            25.49 |          46 |          190 |             37.37 |          245 |           553 |
| R1      |            10.2  |          19 |          229 |             54.47 |          323 |           402 |
| R2      |             9.8  |          18 |          230 |             55.04 |          328 |           397 |
| R3      |            13.33 |          23 |          221 |             52.43 |          271 |           420 |
| R4      |            25.49 |          42 |          190 |             51.87 |          267 |           425 |
| R5      |            32.55 |          53 |          172 |             48.24 |          280 |           457 |

## Acceptance, targets and trade-offs

R4 reduced 60-minute MAE versus A0+G2 by 0.57 mg/dL with known inputs and 0.69 mg/dL under the deployment proxy. Low recall fell by 10.20 and 9.80 points, respectively. R5 gained 0.88 points of overall proxy accuracy with 7 additional missed lows in each mode and 48 more known-input false high alarms. Residual correction remains research-only.

| Model   |   Original guardrails / 6 |   Strict vs A0 / 2 | Strict vs A0+G2 / 2   |
|:--------|--------------------------:|-------------------:|:----------------------|
| A0+G2   |                         6 |                  0 | —                     |
| R1      |                         0 |                  0 | 0.0                   |
| R2      |                         0 |                  0 | 0.0                   |
| R3      |                         0 |                  0 | 0.0                   |
| R4      |                         3 |                  0 | 0.0                   |
| R5      |                         6 |                  0 | 0.0                   |

The original guardrail count uses three frozen A1 controls and both forecast modes. The strict objective separately requires both low and high accuracy to improve with normal accuracy, overall MAE, recall and false-positive rates preserved.

| Model   | Low ≥75%   | Normal ≥80%   | High ≥70%   | Overall ≥80%   |
|:--------|:-----------|:--------------|:------------|:---------------|
| A0+G2   | False      | False         | False       | False          |
| A0      | False      | False         | False       | False          |
| R1      | False      | False         | False       | False          |
| R2      | False      | False         | False       | False          |
| R3      | False      | False         | False       | False          |
| R4      | False      | False         | False       | False          |
| R5      | False      | False         | False       | False          |

| Model   |   Adjusted windows |   Mean absolute 60m adjustment |   Max absolute adjustment |
|:--------|-------------------:|-------------------------------:|--------------------------:|
| R1      |              10845 |                           5.61 |                     12    |
| R2      |              10845 |                           5.64 |                     12    |
| R3      |              10672 |                           5.53 |                     12    |
| R4      |              10773 |                           4.59 |                      8    |
| R5      |               8931 |                           3.32 |                     11.65 |

## Other horizons and reproducibility

**Known inputs**

| Model   |   30m MAE |   30m accuracy (%) |   120m MAE |   120m accuracy (%) |
|:--------|----------:|-------------------:|-----------:|--------------------:|
| A0+G2   |     13.3  |              83.99 |      21.8  |               60.85 |
| A0      |     13.78 |              82.94 |      22.8  |               59.01 |
| R1      |     13.25 |              83.79 |      21.3  |               62.98 |
| R2      |     13.29 |              83.7  |      21.35 |               62.83 |
| R3      |     13.2  |              83.93 |      20.95 |               63.79 |
| R4      |     12.64 |              85.49 |      21.11 |               63.18 |
| R5      |     13.11 |              84.28 |      20.82 |               64.6  |

**Deployment proxy**

| Model   |   30m MAE |   30m accuracy (%) |   120m MAE |   120m accuracy (%) |
|:--------|----------:|-------------------:|-----------:|--------------------:|
| A0+G2   |     13.33 |              83.9  |      28.89 |               52.07 |
| A0      |     13.84 |              82.84 |      29.21 |               50.87 |
| R1      |     13.25 |              83.88 |      26.76 |               56.26 |
| R2      |     13.29 |              83.74 |      26.82 |               56.13 |
| R3      |     13.18 |              84.06 |      26.43 |               57.1  |
| R4      |     12.65 |              85.42 |      27.16 |               55.71 |
| R5      |     13.13 |              84.28 |      26.83 |               57.21 |

The canonical Padova Parquet was the only dataset. Its hash still fails the production verifier. This evaluation used the existing exact-pair research override. Baseline metrics reproduce Phase 11 validation. The causal history controls matched the Padova deployment proxy exactly. All 194 automated tests passed. [Protocol](phase14_protocol.md) · [Pre-validation lock](phase14/locked_validation_selection.json) · [Validation audit](phase14/validation_audit.json)

[Full endpoints and detection](phase14/pooled_metrics.csv) · [Per-patient results](phase14/per_patient_metrics.csv) · [Equal-weight metrics](phase14/equal_patient_metrics.csv) · [Changes versus both references](phase14/versus_references.csv) · [Patient transition and rapid-change diagnostics](phase14/validation_error_diagnostics.csv)
