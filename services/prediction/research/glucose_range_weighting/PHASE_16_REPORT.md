# Phase 16 — horizon-specific residual correction

**Keep A0 in production. H3 is the strongest new research configuration.**

Compared the five horizon variants and frozen A0, A0+G2 and P15-G5 on 10,881 matched Padova validation windows in both modes. All three reference forecasts reproduced their Phase 15 metrics. Settings were committed before opening validation. The six historically exposed testing patients stayed excluded.

The horizon weights blend existing trajectories. Both forecast modes use the same settings or released causal feedback. No physiological model, dose optimizer or production behavior changed. [Protocol](phase16_protocol.md) · [Pre-validation lock](phase16/locked_validation_selection.json)

## Development selection

H3 learned values from patient-disjoint inner fits when scoring recipes inside each outer training split. Its final strengths were fitted on the 17 development patients after recipe selection. A0 had previously trained on them.

| Model   | Locked rule   |   Joint / 6 |   Early preserved / 6 |   120m improved / 6 |   Held-fold joint / 6 |
|:--------|:--------------|------------:|----------------------:|--------------------:|----------------------:|
| H1      | H1-linear     |           2 |                     6 |                   3 |                     2 |
| H2      | H2-40m        |           2 |                     6 |                   3 |                     2 |
| H3      | H3.v2         |           5 |                     6 |                   5 |                     4 |
| H4      | H4.v1         |           2 |                     6 |                   3 |                     2 |
| H5      | H5-A0+G2      |           2 |                     6 |                   3 |                     1 |

The locked H3 strengths at 30, 60 and 120 minutes were **1, 1, 0.875**. H5 selected **A0+G2** as its 120-minute blend reference.

## Validation results

MAE is in mg/dL. Accuracy uses error strictly below 22 mg/dL for actual low and normal glucose and below 30 mg/dL for high.

### Known inputs

|   Minutes | Model   |   Low MAE |   Normal MAE |   High MAE |   Overall MAE |   Low |   Normal |   High |   Overall |
|----------:|:--------|----------:|-------------:|-----------:|--------------:|------:|---------:|-------:|----------:|
|        30 | A0      |     15.24 |        12.19 |      33.76 |         13.78 | 75.47 |    84.97 |  59.48 |     82.94 |
|        30 | A0+G2   |     14.16 |        11.99 |      29.85 |         13.3  | 80.38 |    85.74 |  62.75 |     83.99 |
|        30 | P15-G5  |     12.52 |        11.46 |      27.43 |         12.61 | 86.04 |    87.25 |  65.23 |     85.67 |
|        30 | H1      |     12.52 |        11.46 |      27.43 |         12.61 | 86.04 |    87.25 |  65.23 |     85.67 |
|        30 | H2      |     12.52 |        11.46 |      27.43 |         12.61 | 86.04 |    87.25 |  65.23 |     85.67 |
|        30 | H3      |     12.52 |        11.46 |      27.43 |         12.61 | 86.04 |    87.25 |  65.23 |     85.67 |
|        30 | H4      |     12.52 |        11.46 |      27.43 |         12.61 | 86.04 |    87.25 |  65.23 |     85.67 |
|        30 | H5      |     12.52 |        11.46 |      27.43 |         12.61 | 86.04 |    87.25 |  65.23 |     85.67 |
|        60 | A0      |     19.99 |        15.37 |      44.73 |         17.86 | 62.35 |    75.15 |  46.55 |     72.53 |
|        60 | A0+G2   |     17.59 |        15.05 |      37.97 |         16.97 | 70.2  |    76.29 |  49.26 |     73.95 |
|        60 | P15-G5  |     16.59 |        14.71 |      35.08 |         16.41 | 73.33 |    77.07 |  53    |     75.03 |
|        60 | H1      |     16.59 |        14.71 |      35.08 |         16.41 | 73.33 |    77.07 |  53    |     75.03 |
|        60 | H2      |     16.59 |        14.71 |      35.08 |         16.41 | 73.33 |    77.07 |  53    |     75.03 |
|        60 | H3      |     16.59 |        14.71 |      35.08 |         16.41 | 73.33 |    77.07 |  53    |     75.03 |
|        60 | H4      |     16.59 |        14.71 |      35.08 |         16.41 | 73.33 |    77.07 |  53    |     75.03 |
|        60 | H5      |     16.59 |        14.71 |      35.08 |         16.41 | 73.33 |    77.07 |  53    |     75.03 |
|       120 | A0      |     29.4  |        20.84 |      45.61 |         22.8  | 44.32 |    60.87 |  40.23 |     59.01 |
|       120 | A0+G2   |     24.78 |        20.5  |      37.47 |         21.8  | 59.85 |    61.8  |  48.96 |     60.85 |
|       120 | P15-G5  |     24.65 |        20.41 |      35.48 |         21.57 | 60.23 |    62.74 |  52.47 |     61.95 |
|       120 | H1      |     24.78 |        20.5  |      37.47 |         21.8  | 59.85 |    61.8  |  48.96 |     60.85 |
|       120 | H2      |     24.73 |        20.39 |      36.7  |         21.65 | 60.23 |    62.21 |  50    |     61.3  |
|       120 | H3      |     24.66 |        20.38 |      35.7  |         21.57 | 60.23 |    62.85 |  51.95 |     62.02 |
|       120 | H4      |     24.78 |        20.43 |      37.42 |         21.74 | 59.85 |    62.07 |  48.96 |     61.09 |
|       120 | H5      |     24.78 |        20.5  |      37.47 |         21.8  | 59.85 |    61.8  |  48.96 |     60.85 |

**60-minute detection**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0      |            25.1  |          34 |          191 |             39.52 |          269 |           534 |
| A0+G2   |            34.9  |          47 |          166 |             51.42 |          260 |           429 |
| P15-G5  |            37.65 |          58 |          159 |             58.1  |          305 |           370 |
| H1      |            37.65 |          58 |          159 |             58.1  |          305 |           370 |
| H2      |            37.65 |          58 |          159 |             58.1  |          305 |           370 |
| H3      |            37.65 |          58 |          159 |             58.1  |          305 |           370 |
| H4      |            37.65 |          58 |          159 |             58.1  |          305 |           370 |
| H5      |            37.65 |          58 |          159 |             58.1  |          305 |           370 |

### Deployment proxy

|   Minutes | Model   |   Low MAE |   Normal MAE |   High MAE |   Overall MAE |   Low |   Normal |   High |   Overall |
|----------:|:--------|----------:|-------------:|-----------:|--------------:|------:|---------:|-------:|----------:|
|        30 | A0      |     14.84 |        12.26 |      33.78 |         13.84 | 76.23 |    84.84 |  59.35 |     82.84 |
|        30 | A0+G2   |     13.7  |        12.04 |      29.88 |         13.33 | 81.13 |    85.63 |  62.61 |     83.9  |
|        30 | P15-G5  |     12.06 |        11.49 |      27.46 |         12.63 | 86.04 |    87.13 |  65.1  |     85.55 |
|        30 | H1      |     12.06 |        11.49 |      27.46 |         12.63 | 86.04 |    87.13 |  65.1  |     85.55 |
|        30 | H2      |     12.06 |        11.49 |      27.46 |         12.63 | 86.04 |    87.13 |  65.1  |     85.55 |
|        30 | H3      |     12.06 |        11.49 |      27.46 |         12.63 | 86.04 |    87.13 |  65.1  |     85.55 |
|        30 | H4      |     12.06 |        11.49 |      27.46 |         12.63 | 86.04 |    87.13 |  65.1  |     85.55 |
|        30 | H5      |     12.06 |        11.49 |      27.46 |         12.63 | 86.04 |    87.13 |  65.1  |     85.55 |
|        60 | A0      |     19.5  |        16.97 |      53.23 |         19.97 | 63.14 |    71.5  |  41.45 |     68.86 |
|        60 | A0+G2   |     17    |        16.7  |      48.26 |         19.26 | 71.76 |    72.59 |  42.81 |     70.15 |
|        60 | P15-G5  |     16    |        16.29 |      45.3  |         18.63 | 74.9  |    73.36 |  45.41 |     71.12 |
|        60 | H1      |     16    |        16.29 |      45.3  |         18.63 | 74.9  |    73.36 |  45.41 |     71.12 |
|        60 | H2      |     16    |        16.29 |      45.3  |         18.63 | 74.9  |    73.36 |  45.41 |     71.12 |
|        60 | H3      |     16    |        16.29 |      45.3  |         18.63 | 74.9  |    73.36 |  45.41 |     71.12 |
|        60 | H4      |     16    |        16.29 |      45.3  |         18.63 | 74.9  |    73.36 |  45.41 |     71.12 |
|        60 | H5      |     16    |        16.29 |      45.3  |         18.63 | 74.9  |    73.36 |  45.41 |     71.12 |
|       120 | A0      |     28.56 |        24.28 |      92.57 |         29.21 | 44.32 |    53.98 |  13.28 |     50.87 |
|       120 | A0+G2   |     23.85 |        24.11 |      91.88 |         28.89 | 60.61 |    54.65 |  16.15 |     52.07 |
|       120 | P15-G5  |     23.73 |        23.39 |      88.91 |         28.03 | 60.98 |    56.56 |  16.93 |     53.87 |
|       120 | H1      |     23.85 |        24.11 |      91.88 |         28.89 | 60.61 |    54.65 |  16.15 |     52.07 |
|       120 | H2      |     23.81 |        23.79 |      90.8  |         28.52 | 60.98 |    55.32 |  16.15 |     52.69 |
|       120 | H3      |     23.74 |        23.45 |      89.27 |         28.1  | 60.98 |    56.49 |  16.67 |     53.79 |
|       120 | H4      |     23.86 |        24.01 |      91.82 |         28.79 | 60.61 |    54.85 |  16.15 |     52.26 |
|       120 | H5      |     23.85 |        24.11 |      91.88 |         28.89 | 60.61 |    54.65 |  16.15 |     52.07 |

**60-minute detection**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0      |            25.49 |          46 |          190 |             37.37 |          245 |           553 |
| A0+G2   |            35.29 |          61 |          165 |             46.89 |          236 |           469 |
| P15-G5  |            38.43 |          76 |          157 |             51.87 |          277 |           425 |
| H1      |            38.43 |          76 |          157 |             51.87 |          277 |           425 |
| H2      |            38.43 |          76 |          157 |             51.87 |          277 |           425 |
| H3      |            38.43 |          76 |          157 |             51.87 |          277 |           425 |
| H4      |            38.43 |          76 |          157 |             51.87 |          277 |           425 |
| H5      |            38.43 |          76 |          157 |             51.87 |          277 |           425 |

All five locked variants reproduced P15-G5's 30- and 60-minute results exactly in both modes.

At 120 minutes H3 improved known-input overall accuracy by 0.06 pp with a 0.006 mg/dL reduction in MAE. Under the deployment proxy its accuracy changed -0.08 pp and MAE increased 0.077 mg/dL. It removed 15 false high calls with known inputs and 5 under the proxy while preserving low recall at that horizon. Its known-input high recall decreased.

H3 passed the joint goal in the known-input mode. No variant passed it under the deployment proxy. P15-G5 remains the stronger research reference for 120-minute deployment MAE and accuracy.

## Full trajectory accuracy and continuity

| Mode             | Model   |   24-step MAE |   Equal-weight patient MAE |   Accuracy (%) |
|:-----------------|:--------|--------------:|---------------------------:|---------------:|
| Known inputs     | A0      |         16.65 |                      18.97 |          74.81 |
| Deployment proxy | A0      |         19.25 |                      21.3  |          71.12 |
| Known inputs     | A0+G2   |         15.9  |                      18.33 |          76.08 |
| Deployment proxy | A0+G2   |         18.73 |                      20.86 |          72.24 |
| Known inputs     | P15-G5  |         15.38 |                      17.77 |          77.34 |
| Deployment proxy | P15-G5  |         18.03 |                      20.18 |          73.65 |
| Known inputs     | H1      |         15.43 |                      17.82 |          77.15 |
| Deployment proxy | H1      |         18.2  |                      20.32 |          73.33 |
| Known inputs     | H2      |         15.41 |                      17.8  |          77.22 |
| Deployment proxy | H2      |         18.15 |                      20.27 |          73.43 |
| Known inputs     | H3      |         15.38 |                      17.77 |          77.35 |
| Deployment proxy | H3      |         18.05 |                      20.19 |          73.62 |
| Known inputs     | H4      |         15.42 |                      17.81 |          77.18 |
| Deployment proxy | H4      |         18.19 |                      20.31 |          73.36 |
| Known inputs     | H5      |         15.44 |                      17.83 |          77.13 |
| Deployment proxy | H5      |         18.21 |                      20.33 |          73.32 |

The continuity diagnostics measure the adjacent change in the added correction relative to A0+G2. They include the 60-to-65-minute join. Cubic interpolation is used where anchor strengths or reference blending change.

| Mode             | Model   |   P99 adjacent change |   Max adjacent change |   P99 60→65m change |
|:-----------------|:--------|----------------------:|----------------------:|--------------------:|
| Known inputs     | A0      |                  1.77 |                  4.98 |                1.45 |
| Deployment proxy | A0      |                  0.95 |                  4.69 |                0.58 |
| Known inputs     | A0+G2   |                  0    |                  0    |                0    |
| Deployment proxy | A0+G2   |                  0    |                  0    |                0    |
| Known inputs     | P15-G5  |                  2.26 |                  5.81 |                1.45 |
| Deployment proxy | P15-G5  |                  2.26 |                  5.81 |                1.45 |
| Known inputs     | H1      |                  2.21 |                  5.81 |                1.67 |
| Deployment proxy | H1      |                  2.21 |                  5.81 |                1.67 |
| Known inputs     | H2      |                  2.21 |                  5.81 |                1.67 |
| Deployment proxy | H2      |                  2.21 |                  5.81 |                1.67 |
| Known inputs     | H3      |                  2.24 |                  5.81 |                1.45 |
| Deployment proxy | H3      |                  2.24 |                  5.81 |                1.45 |
| Known inputs     | H4      |                  2.21 |                  5.81 |                1.47 |
| Deployment proxy | H4      |                  2.21 |                  5.81 |                1.47 |
| Known inputs     | H5      |                  2.21 |                  5.81 |                1.47 |
| Deployment proxy | H5      |                  2.21 |                  5.81 |                1.47 |

## Guardrails and stricter outcomes

| Model   |   Original / 6 |   Strict vs A0+G2 / 2 |   Early / 2 |   120m / 2 |   Fewer false calls / 2 |   Joint goal / 2 |
|:--------|---------------:|----------------------:|------------:|-----------:|------------------------:|-----------------:|
| H1      |              6 |                     0 |           2 |          0 |                       2 |                0 |
| H2      |              6 |                     0 |           2 |          0 |                       2 |                0 |
| H3      |              6 |                     0 |           2 |          1 |                       2 |                1 |
| H4      |              6 |                     0 |           2 |          0 |                       2 |                0 |
| H5      |              6 |                     0 |           2 |          0 |                       2 |                0 |

Original guardrails use three frozen A1 comparisons and both modes. The Phase 16 goal compares with P15-G5 and requires early performance preserved, better 120-minute accuracy without worse MAE, and fewer false calls without any horizon-level increase in either false-low or false-high counts.

## Reproducibility

The original local Padova Parquet was the only dataset. Its hash still fails the production verifier and the existing exact-pair research exception was used. All 202 automated tests passed. [Validation audit](phase16/validation_audit.json)

[All endpoints](phase16/pooled_metrics.csv) · [Per-patient metrics](phase16/per_patient_metrics.csv) · [Equal-weight patient metrics](phase16/equal_patient_metrics.csv) · [Changes versus all three references](phase16/versus_references.csv) · [H3 nested fold audit](phase16/nested_h3_scores.csv)
