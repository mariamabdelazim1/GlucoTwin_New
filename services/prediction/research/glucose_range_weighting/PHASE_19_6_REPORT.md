# Phase 19.6 — Exploratory frozen Padova testing

## Evaluation protocol

Six frozen models were selected by the requested comparison, with no retraining or adjustment of settings. The evaluation protocol and exact configuration lock were committed at `83c82d3` before opening the testing cohort. All six models use the same A0 GRU checkpoint and original physiological bounds.

| Model | Frozen configuration |
| --- | --- |
| A0 | Original production checkpoint and repeated Q1 alignment |
| P15-G5 | Phase 9 adaptive gastric estimate and Phase 15 gated residual correction |
| C4 | Phase 19.2 completed-meal 28-day peak-aware gastric correction plus P15-G5 residual increment |
| S3 | C4 with the Phase 19.3 constrained Q2, D1 and D2 EKF |
| I4 | C4 with Phase 19.5 adaptive timing using a 28-day history and 0.60 strength cap |
| I6 | I4 plus 14-day adaptive sensitivity (0.35 strength cap) and frozen S3 |

Phase 19.1 diagnosed delayed meal response and retrospective parameter/state fitting headroom. Phase 19.2 selected C4 for balanced improvements. Phase 19.3 found small additional gains from S3 with additional false alerts. Phase 19.4's retrained candidates failed the original guardrails, and none is included in this test. Phase 19.5's I6 had the lowest 60-minute pooled validation MAE while I4 had the lowest 120-minute MAE. Physiological validity and additional false alarms remained important trade-offs.

The testing cohort is the six original Padova patients, adolescent#008, adolescent#009, adult#001, adult#002, child#001 and child#006, with 2,147 matched windows each (12,882 total). History, origins, targets and input tensors must reproduce the Phase 10.5 and Phase 15.5 identity digests. These patients were evaluated in previous research phases. This is **exploratory retesting** and does not establish independent generalization.

The known-input mode discloses recorded future therapy to the simulator. The deployment proxy retains origin-known meals and boluses, and origin-held basal. Each patient's gastric/insulin estimates and residual feedback use only their own historical information, with completed responses available at or before the forecast origin. The residual increment continues to originate from the frozen A0+G2 causal forecast ledger. The existing Phase 15.5 adapter assigns the verified testing-only records an internal validation role to use the previously locked preparation and causal ledger code. No other split enters this role. No settings depend on evaluation outcomes.

The authorized research-only dataset hash exception remains in force. Expected SHA-256 `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`, observed SHA-256 `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`. A0 checkpoint SHA-256 `0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac`. Production models, equations, integrity checks and dose optimizers remain unchanged.

## Reproduction and testing results

A0 and P15-G5 reproduced the archived Phase 15.5 pooled and per-patient metrics within the committed tolerance at every endpoint and over the complete trajectory. At 60 minutes, known-input A0 again had 15.74 mg/dL MAE, 77.12% overall accuracy and 62.04% high accuracy. The matching P15-G5 results were 15.24 mg/dL, 78.19% and 68.28%.

MAE is in mg/dL and accuracy is percent. The strict error thresholds are <22 mg/dL for actual low (<70) or normal (70–180) and <30 mg/dL for high (>180).

### Known inputs

**30 minutes**

| Model | MAE | Low MAE | Normal MAE | High MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 12.60 | 11.72 | 11.51 | 24.39 | 89.55 | 87.37 | 69.52 | 85.99 |
| P15-G5 | 11.94 | 10.72 | 11.14 | 20.93 | 91.33 | 88.03 | 75.32 | 87.14 |
| C4 | 11.80 | 10.71 | 11.09 | 19.74 | 91.33 | 88.17 | 77.99 | 87.49 |
| S3 | 11.75 | 10.52 | 11.06 | 19.66 | 91.88 | 88.43 | 78.08 | 87.75 |
| I4 | 11.80 | 10.71 | 11.09 | 19.74 | 91.33 | 88.17 | 77.99 | 87.49 |
| I6 | 11.75 | 10.52 | 11.06 | 19.66 | 91.88 | 88.43 | 78.08 | 87.75 |

**60 minutes**

| Model | MAE | Low MAE | Normal MAE | High MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 15.74 | 16.97 | 14.13 | 29.49 | 69.71 | 79.27 | 62.04 | 77.12 |
| P15-G5 | 15.24 | 16.10 | 14.13 | 24.73 | 73.91 | 79.57 | 68.28 | 78.19 |
| C4 | 15.00 | 15.97 | 14.07 | 22.84 | 74.47 | 79.71 | 71.57 | 78.65 |
| S3 | 15.00 | 15.75 | 14.06 | 23.02 | 75.04 | 79.78 | 71.08 | 78.70 |
| I4 | 15.00 | 15.97 | 14.07 | 22.84 | 74.47 | 79.71 | 71.57 | 78.65 |
| I6 | 15.00 | 15.75 | 14.06 | 23.02 | 75.04 | 79.78 | 71.08 | 78.70 |

**120 minutes**

| Model | MAE | Low MAE | Normal MAE | High MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 18.85 | 24.54 | 17.33 | 30.85 | 47.65 | 69.84 | 57.05 | 67.54 |
| P15-G5 | 19.10 | 23.76 | 18.02 | 27.24 | 50.28 | 67.52 | 63.58 | 66.23 |
| C4 | 19.19 | 23.47 | 18.18 | 26.79 | 50.83 | 66.94 | 64.71 | 65.85 |
| S3 | 19.09 | 23.48 | 18.08 | 26.71 | 51.11 | 67.23 | 64.90 | 66.13 |
| I4 | 19.19 | 23.47 | 18.18 | 26.79 | 50.83 | 66.94 | 64.71 | 65.85 |
| I6 | 19.09 | 23.48 | 18.09 | 26.71 | 51.11 | 67.23 | 64.90 | 66.13 |

### Deployment proxy

**30 minutes**

| Model | MAE | Low MAE | Normal MAE | High MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 12.43 | 11.13 | 11.34 | 24.39 | 90.78 | 87.72 | 69.52 | 86.36 |
| P15-G5 | 11.78 | 10.10 | 10.99 | 20.93 | 92.85 | 88.56 | 75.32 | 87.69 |
| C4 | 11.63 | 10.09 | 10.94 | 19.74 | 92.85 | 88.70 | 77.99 | 88.03 |
| S3 | 11.59 | 9.91 | 10.91 | 19.66 | 93.26 | 88.93 | 78.08 | 88.26 |
| I4 | 11.63 | 10.09 | 10.94 | 19.74 | 92.85 | 88.70 | 77.99 | 88.03 |
| I6 | 11.59 | 9.91 | 10.91 | 19.66 | 93.26 | 88.93 | 78.08 | 88.26 |

**60 minutes**

| Model | MAE | Low MAE | Normal MAE | High MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 17.56 | 16.65 | 15.26 | 38.79 | 71.11 | 76.86 | 53.16 | 74.31 |
| P15-G5 | 17.12 | 15.76 | 15.27 | 34.58 | 75.46 | 77.13 | 58.09 | 75.24 |
| C4 | 16.89 | 15.63 | 15.20 | 32.77 | 76.02 | 77.26 | 61.30 | 75.69 |
| S3 | 16.91 | 15.41 | 15.22 | 32.95 | 76.44 | 77.28 | 60.97 | 75.69 |
| I4 | 16.89 | 15.63 | 15.20 | 32.77 | 76.02 | 77.26 | 61.30 | 75.69 |
| I6 | 16.91 | 15.41 | 15.22 | 32.95 | 76.44 | 77.28 | 60.97 | 75.69 |

**120 minutes**

| Model | MAE | Low MAE | Normal MAE | High MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 25.22 | 24.08 | 20.28 | 77.82 | 49.03 | 64.98 | 21.67 | 60.53 |
| P15-G5 | 25.27 | 23.17 | 20.59 | 75.89 | 52.22 | 63.63 | 22.99 | 59.66 |
| C4 | 25.40 | 22.87 | 20.78 | 75.63 | 52.77 | 63.02 | 24.03 | 59.25 |
| S3 | 25.36 | 22.88 | 20.73 | 75.68 | 52.77 | 63.24 | 24.22 | 59.46 |
| I4 | 25.40 | 22.87 | 20.78 | 75.63 | 52.77 | 63.02 | 24.03 | 59.25 |
| I6 | 25.36 | 22.88 | 20.73 | 75.68 | 52.77 | 63.24 | 24.22 | 59.46 |

## Horizon and overall rankings

I4 and C4 have equal threshold accuracies in both modes at every reported horizon, and I6 and S3 likewise have identical threshold accuracies. MAE differences within each pair are below 0.001 mg/dL; show these near-ties together.

| Horizon | Known lowest MAE | Known highest overall accuracy | Proxy lowest MAE | Proxy highest overall accuracy |
| --- | --- | --- | --- | --- |
| 30 min | S3 / I6 | S3 / I6 | S3 / I6 | S3 / I6 |
| 60 min | S3 / I6 | S3 / I6 | C4 / I4 | S3 / I6 |
| 120 min | A0 | A0 | A0 | A0 |

| Model | Known trajectory MAE | Proxy trajectory MAE | Mean of modes |
| --- | --- | --- | --- |
| A0 | 14.477 | 16.872 | 15.674 |
| P15-G5 | 14.132 | 16.516 | 15.324 |
| C4 | 14.020 | 16.413 | 15.217 |
| S3 | 13.970 | 16.389 | 15.179 |
| I4 | 14.020 | 16.413 | 15.217 |
| I6 | 13.970 | 16.389 | 15.180 |

S3 has the lowest full-trajectory MAE averaged across both modes (15.1794 mg/dL). I6 is effectively tied (15.1795 mg/dL). C4/I4 have the highest 60-minute high accuracy in each mode. S3/I6 have the highest low, normal and overall accuracy. A0 has the best 120-minute MAE and overall accuracy in both modes.

## Percentage-point changes at 60 minutes

Positive accuracy changes indicate improvement. Negative MAE changes indicate improvement.

### Versus A0

| Model | Known Δ MAE | Low pp | Normal pp | High pp | Overall pp | Proxy Δ MAE | Low pp | Normal pp | High pp | Overall pp |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P15-G5 | -0.50 | +4.21 | +0.29 | +6.24 | +1.07 | -0.44 | +4.35 | +0.26 | +4.93 | +0.93 |
| C4 | -0.74 | +4.77 | +0.44 | +9.53 | +1.54 | -0.67 | +4.91 | +0.40 | +8.13 | +1.38 |
| S3 | -0.74 | +5.33 | +0.51 | +9.04 | +1.58 | -0.65 | +5.33 | +0.42 | +7.81 | +1.39 |
| I4 | -0.74 | +4.77 | +0.44 | +9.53 | +1.54 | -0.67 | +4.91 | +0.40 | +8.13 | +1.38 |
| I6 | -0.74 | +5.33 | +0.51 | +9.04 | +1.58 | -0.65 | +5.33 | +0.42 | +7.81 | +1.39 |

### Versus P15-G5

| Model | Known Δ MAE | Low pp | Normal pp | High pp | Overall pp | Proxy Δ MAE | Low pp | Normal pp | High pp | Overall pp |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | +0.50 | -4.21 | -0.29 | -6.24 | -1.07 | +0.44 | -4.35 | -0.26 | -4.93 | -0.93 |
| C4 | -0.24 | +0.56 | +0.15 | +3.29 | +0.47 | -0.23 | +0.56 | +0.14 | +3.20 | +0.45 |
| S3 | -0.25 | +1.12 | +0.22 | +2.79 | +0.51 | -0.21 | +0.98 | +0.16 | +2.88 | +0.46 |
| I4 | -0.24 | +0.56 | +0.15 | +3.29 | +0.47 | -0.23 | +0.56 | +0.14 | +3.20 | +0.45 |
| I6 | -0.25 | +1.12 | +0.22 | +2.79 | +0.51 | -0.21 | +0.98 | +0.16 | +2.88 | +0.46 |

## Detection, patient performance and transitions

### Known inputs

| Model | Low recall % | False / missed low | High recall % | False / missed high |
| --- | --- | --- | --- | --- |
| A0 | 37.03 | 332 / 449 | 56.45 | 313 / 530 |
| P15-G5 | 40.81 | 358 / 422 | 63.85 | 327 / 440 |
| C4 | 40.81 | 363 / 422 | 68.36 | 334 / 385 |
| S3 | 41.37 | 369 / 418 | 68.53 | 327 / 383 |
| I4 | 40.81 | 363 / 422 | 68.36 | 334 / 385 |
| I6 | 41.37 | 369 / 418 | 68.53 | 327 / 383 |

60-minute MAE for each patient.

| Patient | A0 | P15-G5 | C4 | S3 | I4 | I6 |
| --- | --- | --- | --- | --- | --- | --- |
| adolescent#008 | 16.24 | 16.20 | 16.33 | 16.18 | 16.33 | 16.18 |
| adolescent#009 | 12.48 | 12.41 | 12.37 | 12.20 | 12.37 | 12.20 |
| adult#001 | 13.19 | 12.52 | 12.43 | 12.44 | 12.43 | 12.44 |
| adult#002 | 11.79 | 11.90 | 11.92 | 11.76 | 11.92 | 11.76 |
| child#001 | 18.02 | 18.35 | 18.05 | 18.16 | 18.05 | 18.16 |
| child#006 | 22.73 | 20.10 | 18.93 | 19.23 | 18.93 | 19.23 |

Equal-weight patient averages. All patients have equal window counts, but range-specific denominators vary by patient.

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 15.74 | 70.21 | 78.51 | 46.63 | 77.12 |
| P15-G5 | 15.24 | 73.77 | 78.73 | 53.05 | 78.19 |
| C4 | 15.00 | 73.99 | 78.89 | 56.11 | 78.65 |
| S3 | 15.00 | 76.00 | 78.94 | 56.18 | 78.70 |
| I4 | 15.00 | 73.99 | 78.89 | 56.11 | 78.65 |
| I6 | 15.00 | 76.00 | 78.94 | 56.18 | 78.70 |

### Deployment proxy

| Model | Low recall % | False / missed low | High recall % | False / missed high |
| --- | --- | --- | --- | --- |
| A0 | 37.73 | 385 / 444 | 49.88 | 243 / 610 |
| P15-G5 | 42.08 | 424 / 413 | 55.63 | 260 / 540 |
| C4 | 42.08 | 429 / 413 | 59.98 | 267 / 487 |
| S3 | 42.64 | 435 / 409 | 60.15 | 259 / 485 |
| I4 | 42.08 | 429 / 413 | 59.98 | 267 / 487 |
| I6 | 42.64 | 435 / 409 | 60.15 | 259 / 485 |

60-minute MAE for each patient.

| Patient | A0 | P15-G5 | C4 | S3 | I4 | I6 |
| --- | --- | --- | --- | --- | --- | --- |
| adolescent#008 | 17.65 | 17.68 | 17.81 | 17.72 | 17.81 | 17.72 |
| adolescent#009 | 14.36 | 14.35 | 14.30 | 14.19 | 14.30 | 14.19 |
| adult#001 | 14.45 | 13.46 | 13.37 | 13.39 | 13.37 | 13.39 |
| adult#002 | 11.65 | 11.78 | 11.80 | 11.67 | 11.80 | 11.67 |
| child#001 | 22.30 | 22.56 | 22.30 | 22.42 | 22.30 | 22.42 |
| child#006 | 24.96 | 22.89 | 21.73 | 22.04 | 21.73 | 22.04 |

Equal-weight patient averages. All patients have equal window counts, but range-specific denominators vary by patient.

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 17.56 | 71.73 | 76.11 | 39.72 | 74.31 |
| P15-G5 | 17.12 | 75.36 | 76.27 | 44.96 | 75.24 |
| C4 | 16.89 | 75.58 | 76.43 | 47.92 | 75.69 |
| S3 | 16.91 | 77.15 | 76.42 | 48.09 | 75.69 |
| I4 | 16.89 | 75.58 | 76.43 | 47.92 | 75.69 |
| I6 | 16.91 | 77.15 | 76.42 | 48.09 | 75.69 |

### 60-minute cohort MAE

| Condition | Known A0 | Known P15-G5 | Known C4 | Known S3 | Proxy A0 | Proxy P15-G5 | Proxy C4 | Proxy S3 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Rapid rise | 33.79 | 27.87 | 25.38 | 25.71 | 50.04 | 45.19 | 42.80 | 43.15 |
| Rapid fall | 27.37 | 27.65 | 27.16 | 27.85 | 27.23 | 27.51 | 27.01 | 27.69 |
| Normal → high | 32.42 | 26.48 | 24.15 | 24.38 | 43.59 | 38.33 | 36.11 | 36.35 |
| Normal → low | 19.84 | 18.85 | 18.66 | 18.44 | 19.59 | 18.59 | 18.40 | 18.18 |


C4 reduces rapid-rise MAE substantially in both modes compared with P15-G5, and also improves normal-to-high transitions. S3 improves low transitions at the cost of slightly worse rapid-fall MAE relative to C4. The known-input S3 improves MAE in all six patients relative to A0 except child#001. The deployment improvement is less consistent across patients. C4 improves 60-minute MAE versus P15-G5 in four of six patients in each mode, while S3 improves all six with known inputs and five of six in deployment. The equal-weight high accuracy gain is positive relative to P15-G5, despite patient-specific differences.

## Validation versus testing

### Known inputs

| Model | Validation MAE | Test MAE | Validation overall % | Test overall % | Δ high pp vs G5 (val → test) | Δ overall pp vs G5 (val → test) |
| --- | --- | --- | --- | --- | --- | --- |
| A0 | 17.86 | 15.74 | 72.53 | 77.12 | -6.46 → -6.24 | -2.50 → -1.07 |
| P15-G5 | 16.41 | 15.24 | 75.03 | 78.19 | +0.00 → +0.00 | +0.00 → +0.00 |
| C4 | 16.15 | 15.00 | 75.37 | 78.65 | +1.02 → +3.29 | +0.34 → +0.47 |
| S3 | 16.04 | 15.00 | 75.79 | 78.70 | +1.81 → +2.79 | +0.76 → +0.51 |
| I4 | 15.85 | 15.00 | 75.90 | 78.65 | +1.47 → +3.29 | +0.87 → +0.47 |
| I6 | 15.76 | 15.00 | 76.32 | 78.70 | +2.38 → +2.79 | +1.29 → +0.51 |

### Deployment proxy

| Model | Validation MAE | Test MAE | Validation overall % | Test overall % | Δ high pp vs G5 (val → test) | Δ overall pp vs G5 (val → test) |
| --- | --- | --- | --- | --- | --- | --- |
| A0 | 19.97 | 17.56 | 68.86 | 74.31 | -3.96 → -4.93 | -2.26 → -0.93 |
| P15-G5 | 18.63 | 17.12 | 71.12 | 75.24 | +0.00 → +0.00 | +0.00 → +0.00 |
| C4 | 18.37 | 16.89 | 71.48 | 75.69 | +1.36 → +3.20 | +0.36 → +0.45 |
| S3 | 18.28 | 16.91 | 71.90 | 75.69 | +2.04 → +2.88 | +0.77 → +0.46 |
| I4 | 18.07 | 16.89 | 72.03 | 75.69 | +1.81 → +3.20 | +0.91 → +0.45 |
| I6 | 18.00 | 16.91 | 72.43 | 75.69 | +2.72 → +2.88 | +1.31 → +0.46 |


The C4 60-minute MAE advantage over P15-G5 transferred with similar magnitude, reducing MAE by 0.24 mg/dL in known inputs and 0.23 mg/dL in the proxy. High accuracy gains were larger on the testing cohort (+3.29 and +3.20 pp) than validation (+1.02 and +1.36 pp). S3's extra 60-minute MAE benefit over C4 was only 0.008 mg/dL with known inputs, and the proxy MAE increased by 0.020 mg/dL. Low accuracy and recall remained stronger with S3.

The adaptive insulin corrections scarcely activated. I4 changed tmax_i in 52 of 12,882 testing origins (0.40%) versus 5,228 of 10,881 validation origins (48.05%). I6 changed any insulin parameter in 85 origins (0.66%) versus 5,433 validation origins (49.93%). The timing adjustments were limited to adolescent#009 and adult#002, and the 33 sensitivity adjustments were all in adult#002. The frozen conservative insulin evidence and exposure gates therefore led to almost complete fallback to C4 or S3. The prior 60-minute incremental MAE gains of I4 and I6 did not transfer. No rules were revised.

There were 1,692 eligible completed insulin responses, all co-announced with meals. This compares with 1,355 eligible validation responses. The frozen calibration scored all three gastric nuisance assumptions, and no invalid grid responses occurred. The presence of historical boluses alone is insufficient to establish robust prior improvement. The low adaptation coverage is a limitation of transferring the locked policy to the testing cohort.

## Peak timing and physiological validity

Among 1,177 early-meal testing windows, the median signed known-input peak delay is **0 minutes for all six models**. This differs from the 15-minute delay observed on validation. The median timing can differ across patient cohorts and does not imply that all meal peaks were predicted at the correct time. On common interior peak pairs versus P15-G5, C4 reduces mean absolute timing error by 0.16 minutes (known) and 0.35 minutes (proxy); S3 reduces it by 0.19 and 0.18 minutes. Peak magnitude MAE across all 1,177 windows changes from 24.20/68.36 mg/dL with P15-G5 to 23.79/68.05 for C4 and 23.76/68.27 for S3, known/proxy respectively. I4 and I6 have effectively identical peak metrics to their parent models.

All six models retain bounded parameters, positive finite forecast glucose and nonnegative hidden states at origin and forecast boundaries. I6 recorded zero EKF fallbacks. Every model has identical negative EGP counts on this testing cohort. Known inputs have 1,612/12,882 affected windows (12.51%) and 21,362/309,168 forecast boundaries (6.91%). Deployment has 1,302 affected windows (10.11%) and 18,973 boundaries (6.14%). The insulin corrections were too sparse to change the counts. Negative EGP remains a physiological limitation of the frozen models.

## Acceptance and recommendation

All five experimental models pass the original guardrails and low detection recovery across all six frozen A1 seed and mode comparisons. None passes the stricter Phase 11 60-minute objective versus A0 or P15-G5, or the extended Phase 19.5 objective against either reference. Higher low recall comes with more false low alerts. At 120 minutes, A0 retains the best overall MAE and accuracy, despite its worse high accuracy. These horizon and detection trade-offs matter to the recommendation.

Keep A0 in production. **C4 is the preferred simpler research model at 60 minutes**, especially for high-glucose accuracy and deployment MAE. S3 is the lowest full-trajectory MAE candidate and improves low detection, with a small increase in false lows and practically tied 60-minute performance. I4 and I6 provide no material incremental benefit on this cohort because their historical adaptation barely activates. The results support retaining C4 and S3 for independent-patient evaluation with particular attention to long-horizon and alert performance. The previously exposed Padova patients cannot be used as proof of independent improvement.

## Reproducibility and results

The frozen evaluation command is `python run_phase19_6.py` with the existing local assets and committed configuration lock. All 238 research and prediction automated tests passed. No new checkpoint or dataset was committed.

- [Protocol](phase19_6_protocol.md), [configuration lock](phase19_6_lock.json), [testing audit](phase19_6/testing_audit.json), [baseline reproduction](phase19_6/baseline_reproduction.csv)
- [All pooled, trajectory and per-patient metrics](phase19_6/testing_metrics.csv), [equal-patient results](phase19_6/testing_equal_patient.csv), [paired changes](phase19_6/testing_changes.csv)
- [Validation versus testing](phase19_6/validation_vs_testing.csv), [paired transfer](phase19_6/validation_transfer.csv), [transition and rapid-change cohorts](phase19_6/testing_cohorts.csv)
- [Peak timing and magnitude](phase19_6/testing_peaks.csv), [paired interior peaks](phase19_6/testing_paired_peaks.csv), [insulin timing](phase19_6/testing_insulin_timing.csv)
- [Parameter changes](phase19_6/testing_parameters.csv), [historical response eligibility](phase19_6/testing_eligibility.csv), [correction coverage](phase19_6/testing_activity.csv), [physiology](phase19_6/testing_physiology.csv)
- [Original guardrails](phase19_6/testing_guardrails.csv), [strict 60-minute checks](phase19_6/testing_strict_60m.csv), [extended strict checks](phase19_6/testing_strict_extended.csv)
