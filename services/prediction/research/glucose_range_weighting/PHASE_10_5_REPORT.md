# Phase 10.5 — final Padova testing evaluation

**Keep A0 in production and keep G2 research-only.**

The frozen comparison scored 12,882 identical windows from six Padova testing patients per mode. A0 used one checkpoint. R3, G0 and G2 used seeds 42, 123 and 2026. A1 served only as a guardrail reference. The evaluation used only the Padova Parquet; the generalization comparison uses saved Phase 9 and Phase 10 aggregates. The known-input mode has oracle therapy and the deployment proxy keeps the scheduled basal and only origin-row carbohydrate and bolus. The scheduled basal tensor matched the held-origin tensor exactly.

## 60-minute comparison and generalization

### Known inputs

Lowest overall MAE was **G2**. Highest overall accuracy was **A0**.

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 15.74 | 69.71 |    79.27 |  62.04 |     77.12 |
| R3      | 16.03 | 69.52 |    78.66 |  53.16 |     75.74 |
| G0      | 15.78 | 70.97 |    78.84 |  56.89 |     76.33 |
| G2      | 15.62 | 72    |    79.01 |  59.6  |     76.79 |

| Model   |   MAE reduction vs A0 |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:--------|----------------------:|-----------:|--------------:|------------:|---------------:|
| R3      |                 -0.29 |      -0.19 |         -0.61 |       -8.87 |          -1.37 |
| G0      |                 -0.04 |       1.26 |         -0.43 |       -5.15 |          -0.78 |
| G2      |                  0.12 |       2.29 |         -0.26 |       -2.44 |          -0.33 |

| Model   |   Validation MAE |   Test MAE |   Validation accuracy (%) |   Test accuracy (%) |
|:--------|-----------------:|-----------:|--------------------------:|--------------------:|
| A0      |            17.86 |      15.74 |                     72.53 |               77.12 |
| R3      |            17.15 |      16.03 |                     73.48 |               75.74 |
| G0      |            16.5  |      15.78 |                     74.59 |               76.33 |
| G2      |            16.12 |      15.62 |                     75.34 |               76.79 |

**Equal-weight patient results**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 15.74 | 70.21 |    78.51 |  46.63 |     77.12 |
| G0      | 15.78 | 69.84 |    78.18 |  45.57 |     76.33 |
| G2      | 15.62 | 70.3  |    78.38 |  47.85 |     76.79 |
| R3      | 16.03 | 70.36 |    77.96 |  42.16 |     75.74 |

### Deployment proxy

Lowest overall MAE was **A0**. Highest overall accuracy was **A0**.

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 17.56 | 71.11 |    76.86 |  53.16 |     74.31 |
| R3      | 17.88 | 70.45 |    76.09 |  47.52 |     73.08 |
| G0      | 17.73 | 71.95 |    76.13 |  50.34 |     73.46 |
| G2      | 17.62 | 72.98 |    76.18 |  52.1  |     73.73 |

| Model   |   MAE reduction vs A0 |   Low Δ pp |   Normal Δ pp |   High Δ pp |   Overall Δ pp |
|:--------|----------------------:|-----------:|--------------:|------------:|---------------:|
| R3      |                 -0.32 |      -0.65 |         -0.77 |       -5.64 |          -1.23 |
| G0      |                 -0.17 |       0.84 |         -0.74 |       -2.82 |          -0.85 |
| G2      |                 -0.05 |       1.87 |         -0.68 |       -1.07 |          -0.58 |

| Model   |   Validation MAE |   Test MAE |   Validation accuracy (%) |   Test accuracy (%) |
|:--------|-----------------:|-----------:|--------------------------:|--------------------:|
| A0      |            19.97 |      17.56 |                     68.86 |               74.31 |
| R3      |            19.17 |      17.88 |                     69.84 |               73.08 |
| G0      |            18.59 |      17.73 |                     71.01 |               73.46 |
| G2      |            18.31 |      17.62 |                     71.64 |               73.73 |

**Equal-weight patient results**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 17.56 | 71.73 |    76.11 |  39.72 |     74.31 |
| G0      | 17.73 | 70.82 |    75.42 |  40.76 |     73.46 |
| G2      | 17.62 | 71.27 |    75.49 |  42.25 |     73.73 |
| R3      | 17.88 | 71.44 |    75.36 |  38.28 |     73.08 |

## Accuracy and range MAE at 30, 60 and 120 minutes

Accuracy is percent under the strict <22 mg/dL low/normal and <30 mg/dL high thresholds. MAE is in mg/dL. The CSVs include paired range MAE reductions versus A0 and sample SD across seeds.

### Known inputs

|   Minutes | Model   |   Low MAE |   Normal MAE |   High MAE |   Overall MAE |   Low accuracy |   Normal accuracy |   High accuracy |   Overall accuracy |
|----------:|:--------|----------:|-------------:|-----------:|--------------:|---------------:|------------------:|----------------:|-------------------:|
|        30 | A0      |     11.72 |        11.51 |      24.39 |         12.6  |          89.55 |             87.37 |           69.52 |              85.99 |
|        30 | G0      |     11.28 |        11.66 |      25.71 |         12.82 |          89.32 |             86.68 |           65.53 |              85.04 |
|        30 | G2      |     11.23 |        11.63 |      25.13 |         12.75 |          89.64 |             86.69 |           66.11 |              85.12 |
|        30 | R3      |     11.36 |        11.68 |      26.84 |         12.94 |          88.9  |             86.72 |           64.15 |              84.94 |
|        60 | A0      |     16.97 |        14.13 |      29.49 |         15.74 |          69.71 |             79.27 |           62.04 |              77.12 |
|        60 | G0      |     16.73 |        14.2  |      29.51 |         15.78 |          70.97 |             78.84 |           56.89 |              76.33 |
|        60 | G2      |     16.54 |        14.16 |      28.3  |         15.62 |          72    |             79.01 |           59.6  |              76.79 |
|        60 | R3      |     17.08 |        14.22 |      31.77 |         16.03 |          69.52 |             78.66 |           53.16 |              75.74 |
|       120 | A0      |     24.54 |        17.33 |      30.85 |         18.85 |          47.65 |             69.84 |           57.05 |              67.54 |
|       120 | G0      |     24.93 |        17.64 |      30.26 |         19.09 |          46.03 |             68.96 |           58.22 |              66.8  |
|       120 | G2      |     24.28 |        17.77 |      29.47 |         19.1  |          48.25 |             68.49 |           60.58 |              66.71 |
|       120 | R3      |     26.05 |        17.42 |      32.38 |         19.13 |          44.6  |             69.52 |           55.69 |              66.99 |

### Deployment proxy

|   Minutes | Model   |   Low MAE |   Normal MAE |   High MAE |   Overall MAE |   Low accuracy |   Normal accuracy |   High accuracy |   Overall accuracy |
|----------:|:--------|----------:|-------------:|-----------:|--------------:|---------------:|------------------:|----------------:|-------------------:|
|        30 | A0      |     11.13 |        11.34 |      24.39 |         12.43 |          90.78 |             87.72 |           69.52 |              86.36 |
|        30 | G0      |     10.74 |        11.55 |      25.71 |         12.7  |          90.88 |             86.97 |           65.53 |              85.38 |
|        30 | G2      |     10.67 |        11.51 |      25.13 |         12.62 |          91.29 |             86.99 |           66.11 |              85.47 |
|        30 | R3      |     10.85 |        11.58 |      26.84 |         12.83 |          90.51 |             86.95 |           64.15 |              85.22 |
|        60 | A0      |     16.65 |        15.26 |      38.79 |         17.56 |          71.11 |             76.86 |           53.16 |              74.31 |
|        60 | G0      |     16.42 |        15.48 |      38.73 |         17.73 |          71.95 |             76.13 |           50.34 |              73.46 |
|        60 | G2      |     16.2  |        15.47 |      37.79 |         17.62 |          72.98 |             76.18 |           52.1  |              73.73 |
|        60 | R3      |     16.79 |        15.45 |      40.44 |         17.88 |          70.45 |             76.09 |           47.52 |              73.08 |
|       120 | A0      |     24.08 |        20.28 |      77.82 |         25.22 |          49.03 |             64.98 |           21.67 |              60.53 |
|       120 | G0      |     24.5  |        21.06 |      82.08 |         26.26 |          47.83 |             63.08 |           20.97 |              58.77 |
|       120 | G2      |     23.8  |        21.22 |      82.24 |         26.37 |          50.14 |             62.62 |           21.26 |              58.52 |
|       120 | R3      |     25.68 |        20.73 |      82.1  |         26.04 |          46.31 |             63.84 |           20.5  |              59.3  |

## Detection and physiological validity

**Known inputs at 60 minutes**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0      |            37.03 |      332    |       449    |             56.45 |       313    |        530    |
| R3      |            38.71 |      339.33 |       437    |             51.03 |       223.67 |        596    |
| G0      |            40.58 |      354    |       423.67 |             53.38 |       213.67 |        567.33 |
| G2      |            40.86 |      357.33 |       421.67 |             56.31 |       217    |        531.67 |

**Deployment proxy at 60 minutes**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0      |            37.73 |      385    |       444    |             49.88 |       243    |        610    |
| R3      |            39.5  |      383.33 |       431.33 |             46.04 |       170.33 |        656.67 |
| G0      |            41.56 |      403    |       416.67 |             48.18 |       157.67 |        630.67 |
| G2      |            41.84 |      408.67 |       414.67 |             50.59 |       161.67 |        601.33 |

| Mode             | Model   |   Negative EGP windows (%) |   Negative EGP steps (%) |   Invalid windows |
|:-----------------|:--------|---------------------------:|-------------------------:|------------------:|
| Known inputs     | A0      |                      12.51 |                     6.91 |                 0 |
| Deployment proxy | A0      |                      10.11 |                     6.14 |                 0 |
| Known inputs     | R3      |                       8.2  |                     4.16 |                 0 |
| Known inputs     | G0      |                       8.2  |                     4.16 |                 0 |
| Known inputs     | G2      |                       8.2  |                     4.16 |                 0 |
| Deployment proxy | R3      |                       6.75 |                     3.66 |                 0 |
| Deployment proxy | G0      |                       6.75 |                     3.66 |                 0 |
| Deployment proxy | G2      |                       6.75 |                     3.66 |                 0 |

G2 had 5,779 seed/mode windows with negative endogenous glucose production. The counts matched R3 and G0 window by window. Gastric timing leaves the insulin-driven EGP term frozen.

## Acceptance and production recommendation

| Model   |   Original passes / 6 |   Low recovery passes / 6 |   Combined passes / 6 |
|:--------|----------------------:|--------------------------:|----------------------:|
| R3      |                     0 |                         6 |                     0 |
| G0      |                     0 |                         6 |                     0 |
| G2      |                     0 |                         6 |                     0 |

G2 passed 0/6 combined guardrail checks on Padova testing and 6/6 on Padova validation. Its previously locked Phase 10 external result passed 0/6. Phase 10 also recorded worse high accuracy than A0 in both modes. These combined results support research-only use. [Phase 10 external report](PHASE_10_REPORT.md)

At 60 minutes with known inputs, G2's pooled high-glucose accuracy relative to A0 went from +10.27 pp on validation to -2.44 pp on testing. The high-accuracy guardrail passed in 0/6 test pairs, the 120-minute MAE guardrail in 3/6 and the trajectory MAE guardrail in 5/6. G2 passed the low-detection recovery check in 6/6 pairs and met all four 60-minute research targets in 3/3 seeds.

G0 passed the Phase 7 predecessor-relative diagnostic in 6/6 pairs and G2 passed the Phase 9 diagnostic in 6/6. These comparisons use R3 and G0, respectively, as their controls. Both personalization rules stayed frozen.

## Historical A0 and integrity

| Metric               |   Supplied |   Measured | Rounded match   |
|:---------------------|-----------:|-----------:|:----------------|
| mae_mg_dl            |      15.74 |      15.74 | True            |
| overall_accuracy_pct |      77.12 |      77.12 | True            |
| high_accuracy_pct    |      62.04 |      62.04 | True            |

The Phase 0.5 archived pooled A0 MAE and patient-window/range counts matched this run across both modes at 30, 60 and 120 minutes. The archive reports MAE and counts. The supplied threshold-accuracy values are checked against the strict Phase 10.5 metric. All three supplied values matched at the stated precision. All 184 automated tests passed.

Earlier Phase 0.5 and historical Phase 8 exposed these testing patients. Phase 9 selection used development folds. The available Padova Parquet still fails the production hash check, and this evaluation used the exact-pair research exception. [Locked protocol and exposure audit](phase10_5_protocol.md) · [Provenance](phase10_5/provenance.json)

[All endpoints and seed SD](phase10_5/forecast_mean_sd.csv) · [Per-patient results](phase10_5/patient_mean_sd.csv) · [Equal patient means](phase10_5/equal_patient_mean_sd.csv) · [Paired changes](phase10_5/vs_a0_mean_sd.csv) · [Validation comparison](phase10_5/validation_vs_testing.csv) · [Guardrails](phase10_5/acceptance_by_seed.csv)
