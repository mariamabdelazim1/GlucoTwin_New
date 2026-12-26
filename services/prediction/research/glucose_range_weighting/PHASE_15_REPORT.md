# Phase 15 — gated patient-specific residual correction

**Keep A0 in production. P15-G5 is the strongest research trade-off from this phase.**

Selected gate settings on three patient-disjoint development folds and committed them before opening the six validation patients. The comparison used 10,881 matched Padova windows per mode. Testing patients stayed excluded. A0, A0+G2 and Phase 14 R4/R5 reproduced their archived validation outcomes.

The gates attenuate frozen R4 as output postprocessing. Both modes use the same origin-causal gate, including a trajectory generated without future therapy. Historical feedback releases only after a full forecast is complete. [Protocol](phase15_protocol.md) · [Pre-validation lock](phase15/locked_validation_selection.json)

## Selected development settings

The fold holds separate gate selection from held-fold scoring. A0 had prior training exposure to the 17 development patients.

| Gate   | Setting         |   Joint goal / 6 |   Low recovery / 6 |   Held-fold joint goal / 6 |
|:-------|:----------------|-----------------:|-------------------:|---------------------------:|
| P15-G1 | P15-G1.v2       |                3 |                  6 |                          1 |
| P15-G2 | P15-G2.v1       |                0 |                  0 |                          0 |
| P15-G3 | P15-G3.v1       |                3 |                  6 |                          3 |
| P15-G4 | P15-G4.v2       |                0 |                  2 |                          0 |
| P15-G5 | P15-G5.G1+G2.v2 |                3 |                  6 |                          1 |

## 60-minute validation comparison

MAE is in mg/dL. Accuracy uses strict absolute error below 22 mg/dL for actual low and normal glucose and below 30 mg/dL for high glucose.

### Known inputs

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0+G2   | 16.97 | 70.2  |    76.29 |  49.26 |     73.95 |
| A0      | 17.86 | 62.35 |    75.15 |  46.55 |     72.53 |
| R4      | 16.4  | 65.88 |    77.15 |  53.23 |     74.95 |
| R5      | 16.62 | 65.1  |    77.41 |  50.06 |     74.9  |
| P15-G1  | 16.45 | 73.33 |    77.02 |  53    |     74.98 |
| P15-G2  | 16.34 | 68.24 |    77.16 |  53.57 |     75.04 |
| P15-G3  | 16.52 | 72.94 |    77.08 |  52.32 |     74.97 |
| P15-G4  | 16.4  | 68.63 |    77.44 |  52.43 |     75.2  |
| P15-G5  | 16.41 | 73.33 |    77.07 |  53    |     75.03 |

| Gate   | Reference   |   MAE reduction |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:-------|:------------|----------------:|-----------:|--------------:|------------:|---------------:|
| P15-G1 | A0+G2       |            0.52 |       3.14 |          0.73 |        3.74 |           1.03 |
| P15-G2 | A0+G2       |            0.63 |      -1.96 |          0.87 |        4.3  |           1.08 |
| P15-G3 | A0+G2       |            0.45 |       2.75 |          0.79 |        3.06 |           1.02 |
| P15-G4 | A0+G2       |            0.57 |      -1.57 |          1.15 |        3.17 |           1.25 |
| P15-G5 | A0+G2       |            0.56 |       3.14 |          0.78 |        3.74 |           1.08 |
| P15-G1 | R4          |           -0.04 |       7.45 |         -0.13 |       -0.23 |           0.04 |
| P15-G2 | R4          |            0.06 |       2.35 |          0.01 |        0.34 |           0.09 |
| P15-G3 | R4          |           -0.11 |       7.06 |         -0.07 |       -0.91 |           0.03 |
| P15-G4 | R4          |            0.01 |       2.75 |          0.29 |       -0.79 |           0.26 |
| P15-G5 | R4          |           -0.01 |       7.45 |         -0.08 |       -0.23 |           0.08 |

**Detection**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0+G2   |            34.9  |          47 |          166 |             51.42 |          260 |           429 |
| A0      |            25.1  |          34 |          191 |             39.52 |          269 |           534 |
| R4      |            24.71 |          32 |          192 |             58.44 |          296 |           367 |
| R5      |            32.16 |          40 |          173 |             53.91 |          308 |           407 |
| P15-G1  |            37.65 |          59 |          159 |             58.32 |          296 |           368 |
| P15-G2  |            25.88 |          34 |          189 |             58.32 |          304 |           368 |
| P15-G3  |            37.25 |          58 |          160 |             57.76 |          289 |           373 |
| P15-G4  |            25.88 |          37 |          189 |             57.3  |          289 |           377 |
| P15-G5  |            37.65 |          58 |          159 |             58.1  |          305 |           370 |

### Deployment proxy

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0+G2   | 19.26 | 71.76 |    72.59 |  42.81 |     70.15 |
| A0      | 19.97 | 63.14 |    71.5  |  41.45 |     68.86 |
| R4      | 18.58 | 67.45 |    73.46 |  44.96 |     71    |
| R5      | 18.78 | 67.06 |    73.7  |  42.7  |     71.03 |
| P15-G1  | 18.66 | 74.9  |    73.26 |  44.96 |     71    |
| P15-G2  | 18.53 | 69.8  |    73.51 |  45.41 |     71.14 |
| P15-G3  | 18.76 | 74.51 |    73.25 |  44.39 |     70.94 |
| P15-G4  | 18.6  | 70.2  |    73.69 |  44.73 |     71.26 |
| P15-G5  | 18.63 | 74.9  |    73.36 |  45.41 |     71.12 |

| Gate   | Reference   |   MAE reduction |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:-------|:------------|----------------:|-----------:|--------------:|------------:|---------------:|
| P15-G1 | A0+G2       |            0.61 |       3.14 |          0.68 |        2.15 |           0.85 |
| P15-G2 | A0+G2       |            0.74 |      -1.96 |          0.92 |        2.6  |           0.99 |
| P15-G3 | A0+G2       |            0.5  |       2.75 |          0.67 |        1.59 |           0.79 |
| P15-G4 | A0+G2       |            0.67 |      -1.57 |          1.11 |        1.93 |           1.11 |
| P15-G5 | A0+G2       |            0.63 |       3.14 |          0.77 |        2.6  |           0.97 |
| P15-G1 | R4          |           -0.08 |       7.45 |         -0.2  |        0    |           0    |
| P15-G2 | R4          |            0.05 |       2.35 |          0.05 |        0.45 |           0.14 |
| P15-G3 | R4          |           -0.19 |       7.06 |         -0.21 |       -0.57 |          -0.06 |
| P15-G4 | R4          |           -0.02 |       2.75 |          0.24 |       -0.23 |           0.26 |
| P15-G5 | R4          |           -0.06 |       7.45 |         -0.1  |        0.45 |           0.12 |

**Detection**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0+G2   |            35.29 |          61 |          165 |             46.89 |          236 |           469 |
| A0      |            25.49 |          46 |          190 |             37.37 |          245 |           553 |
| R4      |            25.49 |          42 |          190 |             51.87 |          267 |           425 |
| R5      |            32.55 |          53 |          172 |             48.24 |          280 |           457 |
| P15-G1  |            38.43 |          77 |          157 |             51.87 |          267 |           425 |
| P15-G2  |            26.27 |          44 |          188 |             51.87 |          275 |           425 |
| P15-G3  |            38.04 |          75 |          158 |             51.64 |          265 |           427 |
| P15-G4  |            25.88 |          46 |          189 |             50.96 |          262 |           433 |
| P15-G5  |            38.43 |          76 |          157 |             51.87 |          277 |           425 |

P15-G2 had the lowest MAE in both modes and P15-G4 had the highest overall accuracy. P15-G5 offered the strongest low-protecting trade-off. It improved low accuracy by 3.14 pp in both modes versus A0+G2 and reduced MAE by 0.56 mg/dL with known inputs and 0.63 mg/dL in deployment. Low recall rose by 2.75 and 3.14 pp, with 11 and 15 additional false low calls.

Compared with R4, P15-G5 missed 33 fewer lows in each mode. MAE was 0.006 mg/dL higher with known inputs and 0.055 mg/dL higher in deployment. High accuracy changed by -0.23 pp and +0.45 pp, respectively. No gate satisfied the full joint goal on validation.

## Original guardrails and stricter objectives

| Model   |   Original / 6 |   Low accuracy and recall / 2 |   R4 high accuracy and MAE / 2 |   Joint goal / 2 | Strict vs A0+G2 / 2   |
|:--------|---------------:|------------------------------:|-------------------------------:|-----------------:|:----------------------|
| A0+G2   |              6 |                             2 |                              0 |                0 | —                     |
| P15-G1  |              6 |                             2 |                              0 |                0 | 0.0                   |
| P15-G2  |              6 |                             0 |                              2 |                0 | 0.0                   |
| P15-G3  |              6 |                             2 |                              0 |                0 | 0.0                   |
| P15-G4  |              6 |                             0 |                              0 |                0 | 0.0                   |
| P15-G5  |              6 |                             2 |                              0 |                0 | 0.0                   |
| R4      |              3 |                             0 |                              2 |                0 | 0.0                   |
| R5      |              6 |                             0 |                              0 |                0 | 0.0                   |

Low recovery requires matching A0+G2 on low accuracy and recall. Retention requires high accuracy at least R4's and above A0+G2's with MAE at most R4's. The original guardrails count three frozen A1 seed comparisons in each mode. The strict objective independently checks both range gains, normal accuracy, MAE and detection versus A0+G2.

## Transitions at 60 minutes

**Known inputs**

| Model   |   To low MAE |   To low bias |   To low accuracy (%) |   To high MAE |   To high bias |   To high accuracy (%) |
|:--------|-------------:|--------------:|----------------------:|--------------:|---------------:|-----------------------:|
| A0      |        22.25 |         22.15 |                 52.7  |         47.69 |         -44.56 |                  43.77 |
| A0+G2   |        18.61 |         18.31 |                 66.22 |         40.27 |         -37.15 |                  46.09 |
| P15-G1  |        17.33 |         16.91 |                 71.62 |         37.23 |         -33.9  |                  50.14 |
| P15-G2  |        19.38 |         19.04 |                 64.86 |         36.96 |         -33.55 |                  50.72 |
| P15-G3  |        17.63 |         17.21 |                 70.95 |         37.23 |         -33.74 |                  50.29 |
| P15-G4  |        19.61 |         19.29 |                 64.86 |         37.64 |         -34.33 |                  49.57 |
| P15-G5  |        17.35 |         16.93 |                 71.62 |         37.32 |         -33.9  |                  50    |
| R4      |        19.89 |         19.54 |                 61.49 |         36.98 |         -33.65 |                  50.43 |
| R5      |        20.26 |         20.01 |                 58.11 |         38.92 |         -35.47 |                  47.54 |

**Deployment proxy**

| Model   |   To low MAE |   To low bias |   To low accuracy (%) |   To high MAE |   To high bias |   To high accuracy (%) |
|:--------|-------------:|--------------:|----------------------:|--------------:|---------------:|-----------------------:|
| A0      |        22.05 |         21.94 |                 53.38 |         57.89 |         -54.68 |                  37.25 |
| A0+G2   |        18.32 |         18.02 |                 66.89 |         52.5  |         -49.33 |                  37.83 |
| P15-G1  |        17.04 |         16.62 |                 72.3  |         49.39 |         -46.08 |                  39.86 |
| P15-G2  |        19.09 |         18.75 |                 65.54 |         49.12 |         -45.72 |                  40.29 |
| P15-G3  |        17.34 |         16.92 |                 71.62 |         49.41 |         -45.92 |                  40.14 |
| P15-G4  |        19.32 |         19    |                 65.54 |         49.8  |         -46.51 |                  39.71 |
| P15-G5  |        17.06 |         16.64 |                 72.3  |         49.47 |         -46.08 |                  40.29 |
| R4      |        19.6  |         19.26 |                 62.16 |         49.14 |         -45.83 |                  39.86 |
| R5      |        19.97 |         19.72 |                 59.46 |         51.06 |         -47.64 |                  38.12 |

## Other horizons

**Known inputs**

| Model   |   30m MAE |   30m accuracy (%) |   120m MAE |   120m accuracy (%) |
|:--------|----------:|-------------------:|-----------:|--------------------:|
| A0+G2   |     13.3  |              83.99 |      21.8  |               60.85 |
| A0      |     13.78 |              82.94 |      22.8  |               59.01 |
| R4      |     12.64 |              85.49 |      21.11 |               63.18 |
| R5      |     13.11 |              84.28 |      20.82 |               64.6  |
| P15-G1  |     12.65 |              85.49 |      21.34 |               62.8  |
| P15-G2  |     12.6  |              85.57 |      21.26 |               62.82 |
| P15-G3  |     12.76 |              85.17 |      21.76 |               61.67 |
| P15-G4  |     12.77 |              85.02 |      20.89 |               63.69 |
| P15-G5  |     12.61 |              85.67 |      21.57 |               61.95 |

**Deployment proxy**

| Model   |   30m MAE |   30m accuracy (%) |   120m MAE |   120m accuracy (%) |
|:--------|----------:|-------------------:|-----------:|--------------------:|
| A0+G2   |     13.33 |              83.9  |      28.89 |               52.07 |
| A0      |     13.84 |              82.84 |      29.21 |               50.87 |
| R4      |     12.65 |              85.42 |      27.16 |               55.71 |
| R5      |     13.13 |              84.28 |      26.83 |               57.21 |
| P15-G1  |     12.67 |              85.38 |      27.47 |               55.3  |
| P15-G2  |     12.61 |              85.53 |      27.57 |               54.87 |
| P15-G3  |     12.79 |              85.11 |      28.33 |               53.41 |
| P15-G4  |     12.78 |              85.01 |      27.32 |               55.56 |
| P15-G5  |     12.63 |              85.55 |      28.03 |               53.87 |

## Reproducibility

The source was the original local Padova Parquet. The production verifier rejects its hash, and the established exact-pair research exception was used. The previously exposed testing patients were excluded. All 197 automated tests passed. [Validation audit](phase15/validation_audit.json)

[All endpoints](phase15/pooled_metrics.csv) · [Per-patient results](phase15/per_patient_metrics.csv) · [Equal-weight patients](phase15/equal_patient_metrics.csv) · [Paired changes](phase15/versus_references.csv) · [Patient transitions](phase15/transitions.csv) · [Transition changes](phase15/transitions_versus_references.csv)
