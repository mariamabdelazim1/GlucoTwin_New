# Phase 22 — Adaptive model selection and dynamic blending

## Frozen model design

The six candidate paths are frozen A0, C4, S3, H2, F4+S3 and F5+S3. Phase 19.6 established horizon and glucose-range trade-offs, Phase 20 locked H2 with the S3/C4/A0 anchors, and Phase 21 found modest gains from pretrained IOB/COB fine-tuning with an EGP penalty. Phase 22 reuses these exact checkpoints, C4 gastric personalization, S3 state filter, residual rules and H2 blend. F4 and F5 use all three existing seeds (42, 123, 2026); the other four paths are deterministic and are reused across the three matched seed comparisons. No GRU or physiological model was retrained. Only the lightweight conditional-cost selectors were fitted.

The original 17 development patients (36,499 windows) and six validation patients (10,881 windows) were used. A0, F4 and F5 previously trained on the development cohort; earlier research also selected and evaluated models on these same validation patients. H2's fixed anchors reflect prior exploratory testing results. Patient-disjoint folds establish separation for the new selector fits only. They do not make the underlying frozen sources independent of these patients. No testing patients were loaded for this phase. The original hash mismatch remains exploratory: expected `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`, available original Padova parquet `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`. The strict production integrity check retains its original behavior.

## Causal indicators and selector design

The only inputs are observed origin range (<70, 70–180, >180 mg/dL), backward slopes over 5/15/30 minutes, 15-minute acceleration, recent announced carbohydrates and bolus, causal six-hour IOB/COB proxies and standard deviation of the six deployment-proxy model predictions at 30/60/120 minutes and across the path. The decision indicators and weights are identical in known-input and deployment-proxy comparisons. Actual future ranges, actual future glucose, known future events and oracle choices are excluded from selector inputs. Targets enter only supervised development cost calculation and diagnostic evaluation. IOB uses a 55-minute retention kernel on boluses and completed basal intervals; COB uses 40- and 80-minute kernels on announcements.

| Variant | Rule |
| --- | --- |
| M1 | Current glucose range; conditional mean cost table shrunk toward development-wide mean costs |
| M2 | Historical slope and acceleration; shallow multioutput conditional-cost tree |
| M3 | Historical meal, bolus, IOB and COB; shallow cost tree |
| M4 | Deployment-prediction disagreement; shallow cost tree |
| M5 | All indicators; shallow cost tree, one chosen trajectory per window |
| M6 | All indicators; temperature-scaled softmax over conditional costs, one weight vector per trajectory |
| M7 | All indicators; horizon-specific cost estimates and convex weight vectors, interpolated with cubic smoothstep from 30 to 60 and 60 to 120 minutes |

The fitted target is expected continuous model risk. The per-horizon risk is normalized absolute error (divided by the actual range's unchanged threshold), plus a threshold-miss penalty of 1, range weight 3 for low/high and 1 for normal, a false-alarm penalty of 1.5 and a missed-event penalty of 0.75; each adds 0.15 times normalized full-path MAE. M1–M6 aggregate horizons with weights 0.25/0.50/0.25. M7 estimates each horizon separately. Both scenarios contribute equally to the cost. No per-window oracle label is fitted. M1–M5 select one complete existing trajectory. M6 and M7 use nonnegative weights summing to one with a common observed starting glucose; M7 uses zero blend-weight derivatives at the 30- and 60-minute seams. Blends belong to the pointwise convex hull of component trajectories and are prediction-layer outputs.

All variants were screened in all three original patient-disjoint development folds, with every seed assigned to the same patient fold. The candidate trees had depth 2 or 3 and at least 1,500 pooled seed-window observations per leaf. The softmax temperatures were 0.10, 0.30 and 0.60. M1 shrinkage candidates were 600 and 1,800. Ranking used fewer original risk-margin misses against S3, fewer strict objective misses, greater mean low/high accuracy gain, then lower 60-minute and full-path MAE. The chosen rule in each family was refitted on the entire development cohort and committed before validation at `0b568bb`. The underlying forecast checkpoints and cached development artifacts are hash-audited.

## Development error diagnosis

Best fixed-model 60-minute MAE by forecast-time indicator was measured descriptively across the complete development cohort. The IOB, COB and disagreement strata are seed-specific development tertiles. Trend uses ±1 mg/dL/min at 15 minutes and acceleration uses ±0.03 mg/dL/min². These descriptive groups and retrospective oracle are separate from selector fitting.

| Indicator | Group | Known inputs best MAE | Deployment proxy best MAE |
| --- | --- | --- | --- |
| origin_range | Low | F4+S3 (10.82) | F4+S3 (12.41) |
| origin_range | Normal | F4+S3 (12.16) | F4+S3 (13.62) |
| origin_range | High | A0 (16.68) | A0 (16.70) |
| trend | Falling | F4+S3 (13.58) | F4+S3 (14.40) |
| trend | Stable | F4+S3 (12.00) | F4+S3 (13.52) |
| trend | Rising | A0 (14.67) | A0 (15.30) |
| acceleration | Negative | F4+S3 (12.58) | A0 (13.81) |
| acceleration | Near zero | F4+S3 (11.95) | F4+S3 (13.40) |
| acceleration | Positive | F4+S3 (12.71) | F4+S3 (14.11) |
| recent_meal | No meal | A0 (12.13) | F4+S3 (13.79) |
| recent_meal | Meal | F4+S3 (13.32) | F4+S3 (13.41) |
| bolus_iob | Lower | F4+S3 (11.80) | F5+S3 (15.04) |
| bolus_iob | Middle | A0 (11.53) | A0 (12.34) |
| bolus_iob | Upper | F4+S3 (13.55) | F4+S3 (13.63) |
| cob | Lower | F4+S3 (11.95) | F4+S3 (14.98) |
| cob | Middle | A0 (11.82) | A0 (12.87) |
| cob | Upper | F4+S3 (13.19) | F4+S3 (13.25) |
| disagreement60 | Lower | F4+S3 (11.48) | F4+S3 (13.00) |
| disagreement60 | Middle | F4+S3 (11.85) | F4+S3 (13.04) |
| disagreement60 | Upper | F4+S3 (13.70) | F4+S3 (15.14) |

At 60 minutes, F4+S3 was the best pooled fixed development source (12.34 mg/dL known, 13.73 proxy). The retrospective diagnostic optimum selects the minimum absolute error source independently at each endpoint; the separate trajectory oracle selects the minimum mean absolute-error source for the entire 24-point path. These use realized glucose and are theoretical upper bounds on source selection capacity, unavailable for deployment and excluded from the fitting process.

| Mode | Horizon | Oracle MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- | --- |
| Known inputs | 30m | 9.02 | 93.73 | 93.10 | 88.01 | 92.87 |
| Known inputs | 60m | 10.79 | 86.45 | 88.88 | 82.34 | 88.20 |
| Known inputs | 120m | 12.58 | 79.28 | 82.96 | 79.76 | 82.37 |
| Known inputs | Full trajectory | 10.46 | 87.68 | 89.59 | 85.44 | 89.12 |
| Deployment proxy | 30m | 8.95 | 94.51 | 93.18 | 88.01 | 93.02 |
| Deployment proxy | 60m | 12.22 | 87.83 | 86.05 | 72.16 | 85.35 |
| Deployment proxy | 120m | 17.74 | 81.05 | 75.84 | 35.70 | 73.98 |
| Deployment proxy | Full trajectory | 12.38 | 88.83 | 86.71 | 69.54 | 85.87 |

The 60-minute MAE oracle therefore has approximately 1.55 mg/dL known-input and 1.51 mg/dL proxy headroom versus the best fixed source on development. Whether causal indicators predict the appropriate source is a separate question.

## Locked patient-disjoint development ranking

| Variant | Configuration | Margin misses | Strict misses | Mean low/high gain pp | Δ60 MAE | Path MAE |
| --- | --- | --- | --- | --- | --- | --- |
| M7 | {'depth': 2, 'min_leaf': 1500, 'temperature': 0.1} | 0.39 | 3.06 | 0.21 | -0.09 | 12.44 |
| M2 | {'depth': 2, 'min_leaf': 1500} | 0.44 | 4.17 | 0.50 | -0.08 | 12.47 |
| M6 | {'depth': 3, 'min_leaf': 1500, 'temperature': 0.1} | 0.50 | 2.89 | 0.22 | -0.09 | 12.45 |
| M3 | {'depth': 3, 'min_leaf': 1500} | 0.56 | 4.44 | 0.26 | -0.04 | 12.47 |
| M5 | {'depth': 3, 'min_leaf': 1500} | 0.56 | 4.44 | 0.26 | -0.04 | 12.47 |
| M4 | {'depth': 3, 'min_leaf': 1500} | 0.67 | 3.94 | 0.35 | -0.08 | 12.47 |
| M1 | {'shrinkage': 600} | 0.72 | 5.17 | 0.69 | -0.08 | 12.50 |

M7 was the locked development recommendation. Every selected model was then evaluated without further setting changes.

## Matched validation

All six frozen reference metrics match Phase 21. Strict threshold accuracy uses <22 mg/dL absolute error for low (<70) and normal (70–180) targets; high (>180) uses <30 mg/dL. MAE is in mg/dL; values are mean ± sample SD over three matched seeds where variable. All range-specific MAE, balanced metrics, bias, accuracy, counts and patient outcomes are in the saved CSVs.

### Known inputs, 30 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 13.78 | 75.47 | 84.97 | 59.48 | 82.94 |
| C4 | 12.44 | 86.04 | 87.26 | 66.80 | 85.79 |
| S3 | 12.30 | 86.79 | 87.65 | 67.19 | 86.19 |
| H2 | 12.30 | 86.79 | 87.65 | 67.19 | 86.19 |
| F4+S3 | 12.24 ± 0.06 | 86.42 ± 0.38 | 87.50 ± 0.13 | 68.93 ± 0.49 | 86.17 ± 0.11 |
| F5+S3 | 12.25 ± 0.05 | 86.42 ± 0.38 | 87.50 ± 0.07 | 68.89 ± 0.73 | 86.16 ± 0.09 |
| M1 | 12.54 ± 0.04 | 86.42 ± 0.38 | 87.24 ± 0.09 | 64.84 ± 0.68 | 85.64 ± 0.08 |
| M2 | 12.37 ± 0.04 | 86.42 ± 0.38 | 87.61 ± 0.12 | 67.84 ± 0.68 | 86.19 ± 0.11 |
| M3 | 12.24 ± 0.05 | 86.54 ± 0.22 | 87.52 ± 0.11 | 68.93 ± 0.40 | 86.19 ± 0.10 |
| M4 | 12.30 ± 0.03 | 86.42 ± 0.38 | 87.55 ± 0.06 | 67.49 ± 0.27 | 86.11 ± 0.05 |
| M5 | 12.24 ± 0.05 | 86.54 ± 0.22 | 87.52 ± 0.11 | 68.93 ± 0.40 | 86.19 ± 0.10 |
| M6 | 12.44 ± 0.02 | 85.66 | 87.42 ± 0.03 | 66.54 ± 0.13 | 85.91 ± 0.02 |
| M7 | 12.40 ± 0.02 | 85.79 ± 0.22 | 87.46 ± 0.04 | 66.80 ± 0.13 | 85.97 ± 0.05 |

### Known inputs, 60 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 17.86 | 62.35 | 75.15 | 46.55 | 72.53 |
| C4 | 16.15 | 73.33 | 77.36 | 54.02 | 75.37 |
| S3 | 16.04 | 74.51 | 77.73 | 54.81 | 75.79 |
| H2 | 16.15 | 73.33 | 77.36 | 54.02 | 75.37 |
| F4+S3 | 15.98 ± 0.12 | 75.16 ± 0.60 | 77.56 ± 0.31 | 56.06 ± 0.49 | 75.76 ± 0.26 |
| F5+S3 | 15.98 ± 0.10 | 74.90 ± 0.68 | 77.54 ± 0.28 | 56.21 ± 0.35 | 75.74 ± 0.24 |
| M1 | 16.20 ± 0.08 | 75.16 ± 0.60 | 77.14 ± 0.26 | 52.74 ± 0.57 | 75.12 ± 0.20 |
| M2 | 16.09 ± 0.09 | 75.16 ± 0.60 | 77.66 ± 0.25 | 53.38 ± 0.58 | 75.63 ± 0.19 |
| M3 | 15.96 ± 0.12 | 75.16 ± 0.60 | 77.47 ± 0.34 | 55.91 ± 0.24 | 75.67 ± 0.30 |
| M4 | 16.08 ± 0.04 | 74.12 ± 0.39 | 77.57 ± 0.19 | 53.76 ± 0.17 | 75.56 ± 0.17 |
| M5 | 15.96 ± 0.12 | 75.16 ± 0.60 | 77.47 ± 0.34 | 55.91 ± 0.24 | 75.67 ± 0.30 |
| M6 | 16.24 ± 0.03 | 72.81 ± 0.23 | 77.21 ± 0.16 | 52.17 ± 0.17 | 75.08 ± 0.14 |
| M7 | 16.22 ± 0.03 | 72.81 ± 0.23 | 77.22 ± 0.15 | 52.43 ± 0.11 | 75.11 ± 0.15 |

### Known inputs, 120 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 22.80 | 44.32 | 60.87 | 40.23 | 59.01 |
| C4 | 21.40 | 60.23 | 63.05 | 53.52 | 62.31 |
| S3 | 21.33 | 60.98 | 63.22 | 53.52 | 62.49 |
| H2 | 22.80 | 44.32 | 60.87 | 40.23 | 59.01 |
| F4+S3 | 21.38 ± 0.07 | 62.25 ± 0.22 | 63.21 ± 0.37 | 56.29 ± 0.27 | 62.70 ± 0.35 |
| F5+S3 | 21.29 ± 0.05 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| M1 | 21.54 ± 0.04 | 61.49 ± 0.22 | 62.68 ± 0.37 | 55.82 ± 0.20 | 62.17 ± 0.34 |
| M2 | 21.30 ± 0.04 | 62.25 ± 0.22 | 63.50 ± 0.38 | 56.03 ± 0.27 | 62.94 ± 0.36 |
| M3 | 21.71 ± 0.16 | 62.25 ± 0.22 | 61.78 ± 0.28 | 55.73 ± 0.26 | 61.36 ± 0.26 |
| M4 | 22.61 ± 0.03 | 45.20 ± 0.22 | 60.62 ± 0.14 | 43.79 ± 0.08 | 59.05 ± 0.13 |
| M5 | 21.71 ± 0.16 | 62.25 ± 0.22 | 61.78 ± 0.28 | 55.73 ± 0.26 | 61.36 ± 0.26 |
| M6 | 21.65 ± 0.01 | 57.95 | 62.73 ± 0.15 | 50.09 ± 0.33 | 61.72 ± 0.16 |
| M7 | 21.67 ± 0.02 | 57.32 ± 0.22 | 62.70 ± 0.23 | 49.65 ± 0.27 | 61.65 ± 0.22 |

### Deployment proxy, 30 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 13.84 | 76.23 | 84.84 | 59.35 | 82.84 |
| C4 | 12.46 | 86.04 | 87.13 | 66.67 | 85.66 |
| S3 | 12.33 | 87.17 | 87.52 | 67.06 | 86.08 |
| H2 | 12.33 | 87.17 | 87.52 | 67.06 | 86.08 |
| F4+S3 | 12.26 ± 0.04 | 86.79 ± 0.38 | 87.37 ± 0.09 | 68.80 ± 0.49 | 86.05 ± 0.09 |
| F5+S3 | 12.27 ± 0.04 | 86.79 ± 0.38 | 87.39 ± 0.06 | 68.76 ± 0.73 | 86.06 ± 0.09 |
| M1 | 12.56 ± 0.03 | 86.79 ± 0.38 | 87.10 ± 0.06 | 64.71 ± 0.68 | 85.52 ± 0.07 |
| M2 | 12.39 ± 0.03 | 86.79 ± 0.38 | 87.47 ± 0.09 | 67.71 ± 0.68 | 86.07 ± 0.10 |
| M3 | 12.26 ± 0.04 | 86.92 ± 0.22 | 87.39 ± 0.08 | 68.80 ± 0.40 | 86.07 ± 0.07 |
| M4 | 12.32 ± 0.03 | 86.79 ± 0.38 | 87.41 ± 0.03 | 67.36 ± 0.27 | 85.98 ± 0.03 |
| M5 | 12.26 ± 0.04 | 86.92 ± 0.22 | 87.39 ± 0.08 | 68.80 ± 0.40 | 86.07 ± 0.07 |
| M6 | 12.46 ± 0.01 | 85.66 | 87.32 ± 0.04 | 66.41 ± 0.13 | 85.81 ± 0.02 |
| M7 | 12.42 ± 0.01 | 85.79 ± 0.22 | 87.36 ± 0.02 | 66.67 ± 0.13 | 85.87 ± 0.02 |

### Deployment proxy, 60 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 19.97 | 63.14 | 71.50 | 41.45 | 68.86 |
| C4 | 18.37 | 74.90 | 73.63 | 46.77 | 71.48 |
| S3 | 18.28 | 76.08 | 74.00 | 47.45 | 71.90 |
| H2 | 18.37 | 74.90 | 73.63 | 46.77 | 71.48 |
| F4+S3 | 18.20 ± 0.08 | 76.73 ± 0.60 | 73.84 ± 0.23 | 48.89 ± 0.13 | 71.88 ± 0.21 |
| F5+S3 | 18.19 ± 0.06 | 76.47 ± 0.68 | 73.84 ± 0.21 | 49.11 ± 0.35 | 71.90 ± 0.20 |
| M1 | 18.42 ± 0.04 | 76.73 ± 0.60 | 73.41 ± 0.17 | 45.56 ± 0.24 | 71.23 ± 0.15 |
| M2 | 18.32 ± 0.05 | 76.73 ± 0.60 | 73.93 ± 0.18 | 46.21 ± 0.23 | 71.75 ± 0.16 |
| M3 | 18.20 ± 0.09 | 76.73 ± 0.60 | 73.78 ± 0.28 | 48.89 ± 0.13 | 71.83 ± 0.25 |
| M4 | 18.31 ± 0.02 | 75.69 ± 0.39 | 73.84 ± 0.08 | 46.55 ± 0.11 | 71.67 ± 0.08 |
| M5 | 18.20 ± 0.09 | 76.73 ± 0.60 | 73.78 ± 0.28 | 48.89 ± 0.13 | 71.83 ± 0.25 |
| M6 | 18.46 ± 0.02 | 74.38 ± 0.23 | 73.50 ± 0.12 | 45.56 ± 0.07 | 71.25 ± 0.11 |
| M7 | 18.44 ± 0.02 | 74.38 ± 0.23 | 73.52 ± 0.11 | 45.79 ± 0.17 | 71.29 ± 0.12 |

### Deployment proxy, 120 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 29.21 | 44.32 | 53.98 | 13.28 | 50.87 |
| C4 | 27.88 | 60.98 | 56.96 | 17.58 | 54.28 |
| S3 | 27.86 | 61.74 | 56.94 | 17.71 | 54.29 |
| H2 | 29.21 | 44.32 | 53.98 | 13.28 | 50.87 |
| F4+S3 | 27.83 ± 0.24 | 63.01 ± 0.22 | 57.05 ± 0.82 | 18.45 ± 0.20 | 54.47 ± 0.72 |
| F5+S3 | 27.71 ± 0.20 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| M1 | 27.95 ± 0.26 | 62.25 ± 0.22 | 56.66 ± 0.84 | 17.97 ± 0.26 | 54.07 ± 0.74 |
| M2 | 27.76 ± 0.26 | 63.01 ± 0.22 | 57.29 ± 0.85 | 18.32 ± 0.20 | 54.68 ± 0.75 |
| M3 | 28.36 ± 0.06 | 63.01 ± 0.22 | 55.57 ± 0.27 | 18.32 ± 0.20 | 53.12 ± 0.23 |
| M4 | 29.04 ± 0.11 | 45.58 ± 0.22 | 54.22 ± 0.30 | 13.54 ± 0.13 | 51.14 ± 0.26 |
| M5 | 28.36 ± 0.06 | 63.01 ± 0.22 | 55.57 ± 0.27 | 18.32 ± 0.20 | 53.12 ± 0.23 |
| M6 | 28.12 ± 0.09 | 58.71 | 56.41 ± 0.24 | 16.80 ± 0.13 | 53.67 ± 0.22 |
| M7 | 28.13 ± 0.10 | 58.21 ± 0.22 | 56.36 ± 0.34 | 16.75 ± 0.08 | 53.61 ± 0.30 |

## Paired 60-minute changes and detection

Accuracy changes are low / normal / high / overall percentage points. The comparison is across matched seed predictions.

### Known inputs

| Model | Reference | Δ MAE | Δ Low / Normal / High / Overall (pp) |
| --- | --- | --- | --- |
| M1 | S3 | +0.16 | +0.65 / -0.59 / -2.08 / -0.68 |
| M1 | H2 | +0.05 | +1.83 / -0.22 / -1.28 / -0.25 |
| M1 | F5+S3 | +0.22 | +0.26 / -0.39 / -3.47 / -0.63 |
| M2 | S3 | +0.06 | +0.65 / -0.07 / -1.43 / -0.17 |
| M2 | H2 | -0.05 | +1.83 / +0.30 / -0.64 / +0.26 |
| M2 | F5+S3 | +0.12 | +0.26 / +0.12 / -2.83 / -0.12 |
| M3 | S3 | -0.08 | +0.65 / -0.25 / +1.09 / -0.12 |
| M3 | H2 | -0.19 | +1.83 / +0.12 / +1.89 / +0.30 |
| M3 | F5+S3 | -0.02 | +0.26 / -0.06 / -0.30 / -0.07 |
| M4 | S3 | +0.04 | -0.39 / -0.16 / -1.06 / -0.24 |
| M4 | H2 | -0.07 | +0.78 / +0.21 / -0.26 / +0.19 |
| M4 | F5+S3 | +0.10 | -0.78 / +0.03 / -2.45 / -0.19 |
| M5 | S3 | -0.08 | +0.65 / -0.25 / +1.09 / -0.12 |
| M5 | H2 | -0.19 | +1.83 / +0.12 / +1.89 / +0.30 |
| M5 | F5+S3 | -0.02 | +0.26 / -0.06 / -0.30 / -0.07 |
| M6 | S3 | +0.20 | -1.70 / -0.51 / -2.64 / -0.71 |
| M6 | H2 | +0.09 | -0.52 / -0.14 / -1.85 / -0.29 |
| M6 | F5+S3 | +0.26 | -2.09 / -0.32 / -4.04 / -0.66 |
| M7 | S3 | +0.19 | -1.70 / -0.50 / -2.38 / -0.68 |
| M7 | H2 | +0.08 | -0.52 / -0.13 / -1.59 / -0.26 |
| M7 | F5+S3 | +0.24 | -2.09 / -0.31 / -3.78 / -0.63 |

| Model | Low recall % | High recall % | False low / high | Missed low / high |
| --- | --- | --- | --- | --- |
| A0 | 25.10 | 39.52 | 34.0 / 269.0 | 191.0 / 534.0 |
| C4 | 37.65 | 60.59 | 58.0 / 280.0 | 159.0 / 348.0 |
| S3 | 40.78 | 60.59 | 65.0 / 294.0 | 151.0 / 348.0 |
| H2 | 37.65 | 60.59 | 58.0 / 280.0 | 159.0 / 348.0 |
| F4+S3 | 41.70 ± 1.13 | 64.10 ± 0.91 | 65.7 / 322.3 | 148.7 / 317.0 |
| F5+S3 | 42.35 ± 0.68 | 64.29 ± 0.77 | 64.3 / 328.3 | 147.0 / 315.3 |
| M1 | 41.70 ± 1.13 | 60.32 ± 0.77 | 65.7 / 312.7 | 148.7 / 350.3 |
| M2 | 41.70 ± 1.13 | 60.59 ± 0.79 | 65.7 / 307.0 | 148.7 / 348.0 |
| M3 | 41.70 ± 1.13 | 64.06 ± 0.85 | 65.7 / 311.3 | 148.7 / 317.3 |
| M4 | 39.48 ± 0.23 | 61.53 ± 0.17 | 60.0 / 295.0 | 154.3 / 339.7 |
| M5 | 41.70 ± 1.13 | 64.06 ± 0.85 | 65.7 / 311.3 | 148.7 / 317.3 |
| M6 | 36.99 ± 0.23 | 60.10 ± 0.66 | 55.0 / 286.3 | 160.7 / 352.3 |
| M7 | 37.52 ± 0.23 | 60.14 ± 0.63 | 56.0 / 290.0 | 159.3 / 352.0 |

### Deployment proxy

| Model | Reference | Δ MAE | Δ Low / Normal / High / Overall (pp) |
| --- | --- | --- | --- |
| M1 | S3 | +0.15 | +0.65 / -0.59 / -1.89 / -0.66 |
| M1 | H2 | +0.05 | +1.83 / -0.22 / -1.21 / -0.25 |
| M1 | F5+S3 | +0.23 | +0.26 / -0.43 / -3.55 / -0.67 |
| M2 | S3 | +0.04 | +0.65 / -0.07 / -1.25 / -0.15 |
| M2 | H2 | -0.05 | +1.83 / +0.30 / -0.57 / +0.26 |
| M2 | F5+S3 | +0.13 | +0.26 / +0.09 / -2.91 / -0.15 |
| M3 | S3 | -0.08 | +0.65 / -0.23 / +1.43 / -0.07 |
| M3 | H2 | -0.18 | +1.83 / +0.14 / +2.11 / +0.34 |
| M3 | F5+S3 | +0.00 | +0.26 / -0.07 / -0.23 / -0.07 |
| M4 | S3 | +0.03 | -0.39 / -0.16 / -0.91 / -0.22 |
| M4 | H2 | -0.06 | +0.78 / +0.21 / -0.23 / +0.19 |
| M4 | F5+S3 | +0.12 | -0.78 / +0.00 / -2.57 / -0.23 |
| M5 | S3 | -0.08 | +0.65 / -0.23 / +1.43 / -0.07 |
| M5 | H2 | -0.18 | +1.83 / +0.14 / +2.11 / +0.34 |
| M5 | F5+S3 | +0.00 | +0.26 / -0.07 / -0.23 / -0.07 |
| M6 | S3 | +0.18 | -1.70 / -0.50 / -1.89 / -0.64 |
| M6 | H2 | +0.08 | -0.52 / -0.13 / -1.21 / -0.23 |
| M6 | F5+S3 | +0.27 | -2.09 / -0.35 / -3.55 / -0.65 |
| M7 | S3 | +0.16 | -1.70 / -0.48 / -1.66 / -0.61 |
| M7 | H2 | +0.07 | -0.52 / -0.11 / -0.98 / -0.19 |
| M7 | F5+S3 | +0.25 | -2.09 / -0.33 / -3.32 / -0.61 |

| Model | Low recall % | High recall % | False low / high | Missed low / high |
| --- | --- | --- | --- | --- |
| A0 | 25.49 | 37.37 | 46.0 / 245.0 | 190.0 / 553.0 |
| C4 | 38.43 | 54.36 | 76.0 / 250.0 | 157.0 / 403.0 |
| S3 | 41.96 | 54.47 | 84.0 / 263.0 | 148.0 / 402.0 |
| H2 | 38.43 | 54.36 | 76.0 / 250.0 | 157.0 / 403.0 |
| F4+S3 | 42.61 ± 0.91 | 57.04 ± 0.80 | 86.0 / 289.3 | 146.3 / 379.3 |
| F5+S3 | 43.27 ± 0.60 | 57.19 ± 0.60 | 84.3 / 295.3 | 144.7 / 378.0 |
| M1 | 42.61 ± 0.91 | 53.38 ± 0.64 | 86.0 / 280.0 | 146.3 / 411.7 |
| M2 | 42.61 ± 0.91 | 53.53 ± 0.68 | 86.0 / 274.0 | 146.3 / 410.3 |
| M3 | 42.61 ± 0.91 | 57.00 ± 0.74 | 86.0 / 279.0 | 146.3 / 379.7 |
| M4 | 40.65 ± 0.23 | 55.23 ± 0.13 | 80.0 / 262.0 | 151.3 / 395.3 |
| M5 | 42.61 ± 0.91 | 57.00 ± 0.74 | 86.0 / 279.0 | 146.3 / 379.7 |
| M6 | 38.17 ± 0.23 | 54.51 ± 0.54 | 70.7 / 257.0 | 157.7 / 401.7 |
| M7 | 38.69 ± 0.23 | 54.55 ± 0.51 | 72.0 / 260.0 | 156.3 / 401.3 |

## Whole-path error, continuity and rapid changes

Smoothness uses the 99.9th percentile of observed five-minute steps on development as a descriptive large-step threshold (25.55 mg/dL). Every validation output was finite and positive. The pointwise envelope check uses all six original paths. An adaptive time-varying blend can exceed a component velocity even inside its glucose envelope; the acceleration and large-step checks quantify this trade-off. EGP refers to active component simulations; the blend itself has no unique physiological state.

### Known inputs

| Model | Trajectory MAE | Velocity MAE | Acceleration MAE | Large-step windows | Outside envelopes | Exceeds source velocity | Negative EGP % |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 16.65 | 0.645 | 0.101 | 10.00 | 0.00 | 0.00 | 11.23 |
| C4 | 15.19 | 0.629 | 0.101 | 6.00 | 0.00 | 0.00 | 11.23 |
| S3 | 15.07 | 0.628 | 0.101 | 5.00 | 0.00 | 0.00 | 11.23 |
| H2 | 15.52 | 0.630 | 0.101 | 5.00 | 0.00 | 0.00 | 11.23 |
| F4+S3 | 15.05 ± 0.08 | 0.628 | 0.101 | 3.67 | 0.00 | 0.00 | 12.91 |
| F5+S3 | 15.03 ± 0.07 | 0.628 | 0.101 | 4.33 | 0.00 | 0.00 | 6.30 |
| M1 | 15.26 ± 0.06 | 0.631 | 0.101 | 9.67 | 0.00 | 0.00 | 12.90 |
| M2 | 15.14 ± 0.06 | 0.629 | 0.101 | 3.67 | 0.00 | 0.00 | 12.88 |
| M3 | 15.12 ± 0.11 | 0.629 | 0.101 | 3.67 | 0.00 | 0.00 | 12.40 |
| M4 | 15.44 ± 0.03 | 0.629 | 0.101 | 4.67 | 0.00 | 0.00 | 12.26 |
| M5 | 15.12 ± 0.11 | 0.629 | 0.101 | 3.67 | 0.00 | 0.00 | 12.40 |
| M6 | 15.30 ± 0.02 | 0.629 | 0.101 | 4.67 | 0.00 | 0.00 | 13.05 |
| M7 | 15.29 ± 0.02 | 0.628 | 0.101 | 4.67 | 0.00 | 494.67 | 13.05 |

60-minute cohort MAE / accuracy.

| Model | Rapid rise | Rapid fall | Normal→high | Normal→low |
| --- | --- | --- | --- | --- |
| A0 | 50.28 / 35.02% | 28.69 / 39.76% | 47.69 / 43.77% | 22.25 / 52.70% |
| C4 | 36.92 / 41.49% | 24.05 / 59.51% | 34.73 / 50.87% | 17.38 / 71.62% |
| S3 | 37.15 / 41.63% | 24.50 / 58.29% | 34.81 / 51.16% | 16.68 / 73.65% |
| H2 | 36.92 / 41.49% | 24.05 / 59.51% | 34.73 / 50.87% | 17.38 / 71.62% |
| F4+S3 | 35.76 / 42.43% | 24.60 / 57.89% | 33.30 / 51.84% | 16.46 / 74.77% |
| F5+S3 | 35.64 / 42.24% | 24.80 / 57.48% | 33.20 / 51.74% | 16.49 / 74.32% |
| M1 | 36.07 / 42.29% | 27.50 / 45.53% | 33.30 / 51.84% | 16.46 / 74.77% |
| M2 | 37.52 / 40.88% | 24.26 / 58.37% | 35.19 / 50.00% | 16.46 / 74.77% |
| M3 | 35.67 / 42.24% | 24.55 / 58.13% | 33.31 / 51.64% | 16.46 / 74.77% |
| M4 | 36.79 / 41.68% | 24.24 / 59.19% | 34.52 / 50.53% | 17.19 / 72.97% |
| M5 | 35.67 / 42.24% | 24.55 / 58.13% | 33.31 / 51.64% | 16.46 / 74.77% |
| M6 | 38.54 / 39.33% | 24.88 / 54.72% | 36.17 / 48.50% | 17.67 / 70.72% |
| M7 | 38.35 / 39.43% | 24.84 / 55.12% | 35.98 / 48.60% | 17.59 / 70.72% |

### Deployment proxy

| Model | Trajectory MAE | Velocity MAE | Acceleration MAE | Large-step windows | Outside envelopes | Exceeds source velocity | Negative EGP % |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 19.25 | 0.678 | 0.101 | 9.00 | 0.00 | 0.00 | 9.56 |
| C4 | 17.84 | 0.662 | 0.101 | 5.00 | 0.00 | 0.00 | 9.56 |
| S3 | 17.75 | 0.661 | 0.101 | 4.00 | 0.00 | 0.00 | 9.56 |
| H2 | 18.15 | 0.663 | 0.101 | 4.00 | 0.00 | 0.00 | 9.56 |
| F4+S3 | 17.70 ± 0.02 | 0.660 | 0.101 | 2.67 | 0.00 | 0.00 | 10.89 |
| F5+S3 | 17.66 ± 0.01 | 0.660 | 0.101 | 3.33 | 0.00 | 0.00 | 5.22 |
| M1 | 17.90 ± 0.03 | 0.664 | 0.101 | 8.67 | 0.00 | 0.00 | 10.90 |
| M2 | 17.78 ± 0.04 | 0.662 | 0.101 | 2.67 | 0.00 | 0.00 | 10.85 |
| M3 | 17.81 ± 0.05 | 0.662 | 0.101 | 2.67 | 0.00 | 0.00 | 10.41 |
| M4 | 18.10 ± 0.02 | 0.662 | 0.101 | 3.67 | 0.00 | 0.00 | 10.41 |
| M5 | 17.81 ± 0.05 | 0.662 | 0.101 | 2.67 | 0.00 | 0.00 | 10.41 |
| M6 | 17.94 ± 0.01 | 0.662 | 0.101 | 3.67 | 0.00 | 0.00 | 11.01 |
| M7 | 17.93 ± 0.01 | 0.661 | 0.101 | 3.67 | 0.00 | 497.67 | 11.01 |

60-minute cohort MAE / accuracy.

| Model | Rapid rise | Rapid fall | Normal→high | Normal→low |
| --- | --- | --- | --- | --- |
| A0 | 63.18 / 29.11% | 28.63 / 40.00% | 57.89 / 37.25% | 22.05 / 53.38% |
| C4 | 52.63 / 32.07% | 23.99 / 59.76% | 46.86 / 41.59% | 17.10 / 72.30% |
| S3 | 52.89 / 32.07% | 24.43 / 58.78% | 46.94 / 41.74% | 16.39 / 74.32% |
| H2 | 52.63 / 32.07% | 23.99 / 59.76% | 46.86 / 41.59% | 17.10 / 72.30% |
| F4+S3 | 51.54 / 32.96% | 24.54 / 58.37% | 45.51 / 42.66% | 16.17 / 75.45% |
| F5+S3 | 51.42 / 33.01% | 24.73 / 57.97% | 45.40 / 42.66% | 16.19 / 75.00% |
| M1 | 51.85 / 32.82% | 27.44 / 45.77% | 45.51 / 42.66% | 16.17 / 75.45% |
| M2 | 53.30 / 31.41% | 24.20 / 58.86% | 47.43 / 40.82% | 16.17 / 75.45% |
| M3 | 51.46 / 33.01% | 24.48 / 58.62% | 45.53 / 42.66% | 16.17 / 75.45% |
| M4 | 52.57 / 32.21% | 24.18 / 59.51% | 46.69 / 41.30% | 16.90 / 73.65% |
| M5 | 51.46 / 33.01% | 24.48 / 58.62% | 45.53 / 42.66% | 16.17 / 75.45% |
| M6 | 53.88 / 30.90% | 24.82 / 55.20% | 48.05 / 40.05% | 17.39 / 71.40% |
| M7 | 53.73 / 30.99% | 24.78 / 55.61% | 47.89 / 40.10% | 17.31 / 71.40% |

## Patient results and acceptance

Per-patient MAE is averaged over the three seeds. Full per-patient range metrics, detection and paired changes are provided in the CSVs. The pooled validation cohort contains uneven patient window counts; equal-weight patient results are also saved.

### Known inputs, 60-minute per-patient MAE

| patient_id | A0 | C4 | S3 | H2 | F4+S3 | F5+S3 | M1 | M2 | M3 | M4 | M5 | M6 | M7 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adolescent#003 | 13.55 | 13.49 | 13.44 | 13.49 | 13.44 | 13.45 | 13.39 | 13.38 | 13.44 | 13.44 | 13.44 | 13.44 | 13.44 |
| adolescent#006 | 16.78 | 16.29 | 16.16 | 16.29 | 16.34 | 16.31 | 16.33 | 16.32 | 16.34 | 16.33 | 16.34 | 16.28 | 16.28 |
| adult#003 | 17.76 | 16.38 | 16.37 | 16.38 | 16.45 | 16.46 | 16.35 | 16.38 | 16.38 | 16.32 | 16.38 | 16.51 | 16.51 |
| adult#010 | 14.01 | 14.07 | 13.69 | 14.07 | 13.53 | 13.59 | 13.54 | 13.54 | 13.53 | 13.77 | 13.53 | 13.76 | 13.75 |
| child#003 | 31.99 | 31.33 | 31.4 | 31.33 | 32.32 | 32.12 | 32.24 | 32.27 | 32.32 | 31.53 | 32.32 | 31.7 | 31.71 |
| child#010 | 26.24 | 19.47 | 19.48 | 19.47 | 19.0 | 18.99 | 20.28 | 19.76 | 19.0 | 19.5 | 19.0 | 20.17 | 20.08 |

### Deployment proxy, 60-minute per-patient MAE

| patient_id | A0 | C4 | S3 | H2 | F4+S3 | F5+S3 | M1 | M2 | M3 | M4 | M5 | M6 | M7 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adolescent#003 | 14.82 | 14.81 | 14.8 | 14.81 | 14.74 | 14.76 | 14.69 | 14.68 | 14.74 | 14.74 | 14.74 | 14.75 | 14.75 |
| adolescent#006 | 18.8 | 18.13 | 18.01 | 18.13 | 18.19 | 18.14 | 18.18 | 18.16 | 18.19 | 18.18 | 18.19 | 18.15 | 18.15 |
| adult#003 | 19.82 | 18.26 | 18.25 | 18.26 | 18.29 | 18.28 | 18.19 | 18.21 | 18.26 | 18.2 | 18.26 | 18.41 | 18.41 |
| adult#010 | 16.53 | 16.6 | 16.24 | 16.6 | 16.11 | 16.13 | 16.12 | 16.12 | 16.11 | 16.33 | 16.11 | 16.31 | 16.3 |
| child#003 | 32.55 | 32.1 | 32.21 | 32.1 | 32.81 | 32.67 | 32.72 | 32.75 | 32.81 | 32.26 | 32.81 | 32.35 | 32.36 |
| child#010 | 29.04 | 23.13 | 23.15 | 23.13 | 22.68 | 22.68 | 23.96 | 23.45 | 22.68 | 23.17 | 22.68 | 23.72 | 23.64 |

All variants passed the existing acceptance and low-detection recovery checks in all three seeds and both modes. These compare with A0 and the matched archived A1 control. A separate strict test against each reference requires both low/high accuracy improvement with preserved normal performance, 60- and 120-minute MAE, detection and false alarms. No candidate passed every strict check against S3, H2 or F5+S3 in any seed/mode.

## Model usage and computation

Mean weight equals selection frequency for the hard selectors. In M6/M7 it represents the contribution at the specified forecast horizon. Weights are shared across forecast modes; dominant counts and origin-range breakdowns are saved separately.

| experiment | A0 | C4 | S3 | H2 | F4+S3 | F5+S3 |
| --- | --- | --- | --- | --- | --- | --- |
| M1 | 7.03 | 0.0 | 0.0 | 0.0 | 92.97 | 0.0 |
| M2 | 2.94 | 0.0 | 0.0 | 2.1 | 94.95 | 0.0 |
| M3 | 0.0 | 0.0 | 0.0 | 19.73 | 80.27 | 0.0 |
| M4 | 0.0 | 0.0 | 0.0 | 45.07 | 54.93 | 0.0 |
| M5 | 0.0 | 0.0 | 0.0 | 19.73 | 80.27 | 0.0 |
| M6 | 14.25 | 16.49 | 16.17 | 17.55 | 18.15 | 17.38 |
| M7 | 13.94 | 16.42 | 16.12 | 16.53 | 19.02 | 17.98 |

M7 changes the following weight composition at the three anchors.

| horizon_min | A0 | C4 | S3 | H2 | F4+S3 | F5+S3 |
| --- | --- | --- | --- | --- | --- | --- |
| 30 | 10.58 | 16.73 | 17.36 | 17.47 | 19.1 | 18.77 |
| 60 | 13.94 | 16.42 | 16.12 | 16.53 | 19.02 | 17.98 |
| 120 | 18.31 | 15.72 | 15.25 | 18.54 | 16.44 | 15.74 |

Measured validation source-generation times cover both modes. Shared preparation includes the frozen original, gastric and EKF pipelines and historical calibration. F4/F5 timing includes loading the exact frozen checkpoint and its adapted S3 replay for one seed. The recorded components exclude auxiliary evaluation, file I/O and metric calculation.

| Component | Mean seconds | ms/window |
| --- | --- | --- |
| F4+S3 | 3.476 | 0.3194 |
| F5+S3 | 3.504 | 0.3221 |
| causal_features_all_seeds | 0.308 | 0.0283 |
| shared_A0_C4_S3_preparation | 16.981 | 1.5606 |

Cached selection and blend overhead, excluding candidate forecast generation, in ms per window.

| experiment | cached_path_combination | selector_only |
| --- | --- | --- |
| M1 | 0.00056 | 2e-05 |
| M2 | 0.00054 | 4e-05 |
| M3 | 0.00054 | 5e-05 |
| M4 | 0.00054 | 5e-05 |
| M5 | 0.00054 | 5e-05 |
| M6 | 0.00055 | 8e-05 |
| M7 | 0.0005 | 0.00039 |

M1–M3 can compute a rule from history alone; the actual research evaluation caches all candidate predictions for exact comparisons. M4–M7's disagreement indicators require the source forecasts to be available. Local development and validation caches retain matched candidate arrays, targets and forecast-origin metadata with checksums for repeatable evaluation. They remain excluded from git.

## Conclusions and recommendation

**M3 and M5 are the strongest adaptive variants at 60 minutes on validation.** They learn the same effective hard selection, using F4+S3 for 80.3% of windows and H2 for 19.7%. Known-input M3/M5 MAE is 15.96 mg/dL with low 75.16%, normal 77.47%, high 55.91% and overall 75.67% accuracy. Versus S3, low and high accuracy increase 0.65 pp and 1.09 pp, but normal and overall decrease 0.25 pp and 0.12 pp. The deployment proxy has 18.20 mg/dL MAE and improvements of 0.65 pp low and 1.43 pp high versus S3, with normal accuracy down 0.23 pp. Against F5+S3, M3/M5 reduce known-input false highs by 17 per seed and proxy false highs by 16.3, but false lows rise slightly and high accuracy declines. Accuracy/MAE differences are small; full-trajectory and 120-minute MAE remain worse than F5+S3 in both modes. M3/M5 also show worse equal-weight patient MAE than F5+S3 in both modes, limiting evidence of a broad patient benefit.

**The development-selected M7 did not transfer.** Known-input M7 MAE is 16.22 and high accuracy 52.44%, with deployment MAE 18.44 and high accuracy 45.79%. Relative to S3, high accuracy declines 2.38 pp known and 1.66 pp proxy, despite slightly fewer false-high alerts. Mean acceleration error stays similar to fixed models, yet M7 has about 495 known and 498 proxy validation windows with a five-minute velocity exceeding the component source maxima. All blended forecast values stay within the source envelope. M6 also dilutes the best source gains.

Development oracle headroom exists, but the locked available indicators did not reliably select better forecasts for validation. The original guardrails are satisfied, and the stricter no-worsening objectives are unsatisfied. F5+S3 remains the lowest whole-trajectory MAE reference and its earlier physiological advantage remains relevant; the small selective benefit from M3 is insufficient to justify added adaptive complexity or a production change. Recommend retaining frozen F5+S3 and S3/H2 as research references; M3 is the simpler adaptive candidate to investigate if reducing false-high burden becomes the primary research endpoint. A0 should remain in production. Future evaluation should use genuinely unseen patients and prelocked detection trade-offs.

## Reproduction and evidence

Run `python run_phase22.py develop` using the original local research assets and the committed protocol, commit the generated validation lock and then run `python run_phase22.py validate`. Cached forecasts are verified by SHA-256, split, checkpoint identity and protocol identity before reuse. All 267 research and prediction tests passed, including causal feature isolation, convex weight constraints, anchor continuity, testing-cache rejection and cost behavior. No production model, physiological equations or dose optimizer were modified.

- [Protocol](phase22_plan.json), [development cache audit](phase22/development_cache_audit.json), [locked selector rules](phase22/validation_lock.json), [validation audit](phase22/validation_audit.json)
- [Development condition metrics](phase22/development_condition_metrics.csv), [retrospective oracle](phase22/development_oracle.csv), [folds](phase22/development_folds.csv), [screen](phase22/development_screen.csv), [ranking](phase22/development_ranking.csv)
- [Validation metrics by seed and patient](phase22/validation_metrics.csv), [mean/SD](phase22/validation_mean_sd.csv), [equal-patient averages](phase22/validation_equal_patient.csv), [paired changes](phase22/validation_changes.csv), [paired mean/SD](phase22/validation_change_mean_sd.csv)
- [Transition and rapid-change metrics](phase22/validation_cohorts.csv), [smoothness](phase22/validation_smoothness.csv), [physiological validity](phase22/validation_physiology.csv), [selection frequencies](phase22/validation_weights.csv), [source runtime](phase22/validation_source_runtime.csv), [cached runtime](phase22/validation_runtime.csv)
- [Original guardrails](phase22/validation_guardrails.csv), [strict objective](phase22/validation_strict.csv)
