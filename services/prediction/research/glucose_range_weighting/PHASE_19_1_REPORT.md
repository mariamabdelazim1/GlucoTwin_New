# Phase 19.1 — physiological timing and state-estimation diagnosis

Frozen references used 36,499 development and 10,881 validation windows. The known-input comparison retains the recorded carbohydrate and insulin conventions. Development patients had prior A0 training exposure. Previously exposed testing patients remained unopened. A0, A0+G2 and P15-G5 reproduced the archived validation metrics.

A0 is the raw GRU–physiological forecast. A0+G2 adds gastric personalization to the simulator's parameters, and P15-G5 applies the existing residual after simulation. The retrospective experiments below use future outcomes only in the oracle. They do not alter any frozen forecasts, equations or optimizer. [Protocol](phase19_1_protocol.md)

## Frozen validation forecasts

MAE is in mg/dL. Accuracy is percent using strict absolute error below 22 mg/dL for actual low and normal and below 30 mg/dL for high. The metrics CSVs include all horizons, recall, false and missed readings and per-patient results.

### Known inputs

|   Minutes | Model   |   Low MAE |   Normal MAE |   High MAE |   Overall MAE |   Low |   Normal |   High |   Overall |
|----------:|:--------|----------:|-------------:|-----------:|--------------:|------:|---------:|-------:|----------:|
|        30 | A0      |     15.24 |        12.19 |      33.76 |         13.78 | 75.47 |    84.97 |  59.48 |     82.94 |
|        30 | A0+G2   |     14.16 |        11.99 |      29.85 |         13.3  | 80.38 |    85.74 |  62.75 |     83.99 |
|        30 | P15-G5  |     12.52 |        11.46 |      27.43 |         12.61 | 86.04 |    87.25 |  65.23 |     85.67 |
|        60 | A0      |     19.99 |        15.37 |      44.73 |         17.86 | 62.35 |    75.15 |  46.55 |     72.53 |
|        60 | A0+G2   |     17.59 |        15.05 |      37.97 |         16.97 | 70.2  |    76.29 |  49.26 |     73.95 |
|        60 | P15-G5  |     16.59 |        14.71 |      35.08 |         16.41 | 73.33 |    77.07 |  53    |     75.03 |
|       120 | A0      |     29.4  |        20.84 |      45.61 |         22.8  | 44.32 |    60.87 |  40.23 |     59.01 |
|       120 | A0+G2   |     24.78 |        20.5  |      37.47 |         21.8  | 59.85 |    61.8  |  48.96 |     60.85 |
|       120 | P15-G5  |     24.65 |        20.41 |      35.48 |         21.57 | 60.23 |    62.74 |  52.47 |     61.95 |

**60-minute detection**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0      |            25.1  |          34 |          191 |             39.52 |          269 |           534 |
| A0+G2   |            34.9  |          47 |          166 |             51.42 |          260 |           429 |
| P15-G5  |            37.65 |          58 |          159 |             58.1  |          305 |           370 |

### Deployment proxy

|   Minutes | Model   |   Low MAE |   Normal MAE |   High MAE |   Overall MAE |   Low |   Normal |   High |   Overall |
|----------:|:--------|----------:|-------------:|-----------:|--------------:|------:|---------:|-------:|----------:|
|        30 | A0      |     14.84 |        12.26 |      33.78 |         13.84 | 76.23 |    84.84 |  59.35 |     82.84 |
|        30 | A0+G2   |     13.7  |        12.04 |      29.88 |         13.33 | 81.13 |    85.63 |  62.61 |     83.9  |
|        30 | P15-G5  |     12.06 |        11.49 |      27.46 |         12.63 | 86.04 |    87.13 |  65.1  |     85.55 |
|        60 | A0      |     19.5  |        16.97 |      53.23 |         19.97 | 63.14 |    71.5  |  41.45 |     68.86 |
|        60 | A0+G2   |     17    |        16.7  |      48.26 |         19.26 | 71.76 |    72.59 |  42.81 |     70.15 |
|        60 | P15-G5  |     16    |        16.29 |      45.3  |         18.63 | 74.9  |    73.36 |  45.41 |     71.12 |
|       120 | A0      |     28.56 |        24.28 |      92.57 |         29.21 | 44.32 |    53.98 |  13.28 |     50.87 |
|       120 | A0+G2   |     23.85 |        24.11 |      91.88 |         28.89 | 60.61 |    54.65 |  16.15 |     52.07 |
|       120 | P15-G5  |     23.73 |        23.39 |      88.91 |         28.03 | 60.98 |    56.56 |  16.93 |     53.87 |

**60-minute detection**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0      |            25.49 |          46 |          190 |             37.37 |          245 |           553 |
| A0+G2   |            35.29 |          61 |          165 |             46.89 |          236 |           469 |
| P15-G5  |            38.43 |          76 |          157 |             51.87 |          277 |           425 |

## Glucose trajectory errors with known inputs

Velocity and acceleration errors use successive five-minute differences through the endpoint. Bias is predicted minus observed. Opposite signs on rises and falls indicate compressed excursions in the forecasts.

|   Minutes | Model   | Cohort              |   Windows |   MAE |   Bias |   Velocity MAE |   Acceleration MAE |
|----------:|:--------|:--------------------|----------:|------:|-------:|---------------:|-------------------:|
|        60 | A0      | no_future_events    |      9469 | 17.64 |  -1.29 |           0.64 |               0.1  |
|        60 | A0      | post_meal_at_origin |      1046 | 30.86 | -20.52 |           0.97 |               0.16 |
|        60 | A0      | rapid_future_rise   |       711 | 50.28 | -47.46 |           1.31 |               0.21 |
|        60 | A0      | rapid_future_fall   |       410 | 28.69 |  23.5  |           0.84 |               0.15 |
|        60 | A0      | normal_to_high      |       690 | 47.69 | -44.56 |           1.24 |               0.2  |
|        60 | A0      | normal_to_low       |       148 | 22.25 |  22.15 |           0.59 |               0.09 |
|       120 | A0      | no_future_events    |      7536 | 21.84 |  -1.21 |           0.63 |               0.1  |
|       120 | A0      | post_meal_at_origin |      1046 | 30.85 |  13.88 |           0.89 |               0.13 |
|       120 | A0      | rapid_future_rise   |       210 | 82.57 | -81.89 |           1.47 |               0.22 |
|       120 | A0      | rapid_future_fall   |       175 | 26.72 |  21.82 |           0.8  |               0.15 |
|       120 | A0      | normal_to_high      |       718 | 44.11 | -36.75 |           1.08 |               0.16 |
|       120 | A0      | normal_to_low       |       199 | 27.8  |  27.8  |           0.54 |               0.09 |
|        60 | A0+G2   | no_future_events    |      9469 | 16.85 |  -1.35 |           0.63 |               0.1  |
|        60 | A0+G2   | post_meal_at_origin |      1046 | 27.32 | -17.06 |           0.94 |               0.16 |
|        60 | A0+G2   | rapid_future_rise   |       711 | 42.13 | -39.34 |           1.23 |               0.21 |
|        60 | A0+G2   | rapid_future_fall   |       410 | 25.14 |  19.6  |           0.81 |               0.15 |
|        60 | A0+G2   | normal_to_high      |       690 | 40.27 | -37.15 |           1.17 |               0.2  |
|        60 | A0+G2   | normal_to_low       |       148 | 18.61 |  18.31 |           0.56 |               0.09 |
|       120 | A0+G2   | no_future_events    |      7536 | 21.13 |  -1.76 |           0.62 |               0.1  |
|       120 | A0+G2   | post_meal_at_origin |      1046 | 29.28 |  15.98 |           0.86 |               0.13 |
|       120 | A0+G2   | rapid_future_rise   |       210 | 63.47 | -62.7  |           1.39 |               0.22 |
|       120 | A0+G2   | rapid_future_fall   |       175 | 19.58 |  12.49 |           0.76 |               0.15 |
|       120 | A0+G2   | normal_to_high      |       718 | 36.35 | -28.59 |           1.03 |               0.16 |
|       120 | A0+G2   | normal_to_low       |       199 | 22.69 |  22.36 |           0.53 |               0.09 |
|        60 | P15-G5  | no_future_events    |      9469 | 16.32 |   0.18 |           0.61 |               0.1  |
|        60 | P15-G5  | post_meal_at_origin |      1046 | 26.42 | -14.29 |           0.92 |               0.16 |
|        60 | P15-G5  | rapid_future_rise   |       711 | 39.51 | -36.54 |           1.2  |               0.21 |
|        60 | P15-G5  | rapid_future_fall   |       410 | 24.89 |  19.72 |           0.78 |               0.14 |
|        60 | P15-G5  | normal_to_high      |       690 | 37.32 | -33.9  |           1.14 |               0.2  |
|        60 | P15-G5  | normal_to_low       |       148 | 17.35 |  16.93 |           0.55 |               0.09 |
|       120 | P15-G5  | no_future_events    |      7536 | 20.97 |   1.31 |           0.61 |               0.1  |
|       120 | P15-G5  | post_meal_at_origin |      1046 | 31.33 |  20.27 |           0.85 |               0.13 |
|       120 | P15-G5  | rapid_future_rise   |       210 | 61.39 | -60.32 |           1.39 |               0.22 |
|       120 | P15-G5  | rapid_future_fall   |       175 | 20.59 |  14.96 |           0.74 |               0.14 |
|       120 | P15-G5  | normal_to_high      |       718 | 34.31 | -24.73 |           1.02 |               0.17 |
|       120 | P15-G5  | normal_to_low       |       199 | 22.67 |  22.33 |           0.52 |               0.09 |

## Absorption and insulin timing

Meal peak magnitude is the maximum within the observed post-meal forecast portion. Delay uses only pairs where both CGM peaks were interior to that portion. Glucose appearance and insulin timing are simulated rates and states. Padova CGM does not directly measure either quantity.

| Model   |   Single early meals |   Interior pairs |   Observed boundary peaks |   Forecast boundary peaks |   Median CGM delay (min) |   Peak bias | Appearance peak (min)   | Appearance peak mmol/min   |
|:--------|---------------------:|-----------------:|--------------------------:|--------------------------:|-------------------------:|------------:|:------------------------|:---------------------------|
| A0      |                  979 |              434 |                        89 |                       520 |                       15 |      -18.09 | 65.0                    | 1.47                       |
| A0+G2   |                  979 |              456 |                        89 |                       498 |                       15 |      -14.61 | 65.0                    | 1.51                       |
| P15-G5  |                  979 |              449 |                        89 |                       503 |                       15 |      -11.33 | —                       | —                          |

| Single early bolus   | Signal                |   Windows |   Median tmax_i |   Median peak (min) |   At last boundary |
|:---------------------|:----------------------|----------:|----------------:|--------------------:|-------------------:|
| paired_meal          | depot_delivery_mU_min |       478 |          109.98 |                  95 |                254 |
| paired_meal          | plasma_I_mU_L         |       478 |          109.98 |                 100 |                328 |
| paired_meal          | X1                    |       478 |          109.98 |                 105 |                477 |
| paired_meal          | X2                    |       478 |          109.98 |                 105 |                427 |
| paired_meal          | X3                    |       478 |          109.98 |                 105 |                470 |

## Replay states and estimated parameters

Q1 agrees with observed glucose at the forecast origin. Innovation is the observed-minus-modeled discrepancy just before a projection. Hidden-state values are replay estimates. Units are native to each state.

| State or innovation      |    P05 |   Median |     P95 |
|:-------------------------|-------:|---------:|--------:|
| Q1                       |  49.4  |    78.94 |  117.61 |
| Q2                       |  22.27 |    61.46 |  105.67 |
| S1                       | 539.52 |  2441.41 | 8699.62 |
| S2                       | 557.28 |  2207.71 | 6906.99 |
| I                        |   5.72 |    20.5  |   46.45 |
| X1                       |   0.03 |     0.05 |    0.09 |
| X2                       |   0    |     0.01 |    0.01 |
| X3                       |   0.24 |     0.54 |    0.96 |
| D1                       |   0    |    10.66 |  188.95 |
| D2                       |   0    |    28.94 |  114.34 |
| last_Q1_innovation_mg_dl |  -9.87 |    -0.33 |   10.4  |
| replay_Q1_rms_mg_dl      |   3.27 |     5.24 |    9.15 |

| Model   | Parameter   |   P05 |   Median |    P95 |   Near lower (%) |   Near upper (%) |
|:--------|:------------|------:|---------:|-------:|-----------------:|-----------------:|
| A0      | si1         |  0    |     0    |   0    |                0 |                0 |
| A0      | si2         |  0    |     0    |   0    |                0 |                0 |
| A0      | si3         |  0.02 |     0.03 |   0.04 |                0 |                0 |
| A0      | tmax_i      | 68.11 |   108.97 | 131.46 |                0 |                0 |
| A0      | tmax_g      | 55.36 |    66.38 |  80.34 |                0 |                0 |
| A0      | egp0        |  0.01 |     0.01 |   0.01 |                0 |                0 |
| A0      | f01         |  0    |     0    |   0.01 |                0 |                0 |
| A0+G2   | si1         |  0    |     0    |   0    |                0 |                0 |
| A0+G2   | si2         |  0    |     0    |   0    |                0 |                0 |
| A0+G2   | si3         |  0.02 |     0.03 |   0.04 |                0 |                0 |
| A0+G2   | tmax_i      | 68.11 |   108.97 | 131.46 |                0 |                0 |
| A0+G2   | tmax_g      | 47.48 |    66.34 |  80.48 |                0 |                0 |
| A0+G2   | egp0        |  0.01 |     0.01 |   0.01 |                0 |                0 |
| A0+G2   | f01         |  0    |     0    |   0.01 |                0 |                0 |

| Model   | Mode             |   Negative EGP windows (%) |   Negative EGP boundaries (%) |   Invalid glucose windows |
|:--------|:-----------------|---------------------------:|------------------------------:|--------------------------:|
| A0      | Known inputs     |                      11.23 |                          6.45 |                         0 |
| A0      | Deployment proxy |                       9.56 |                          6.03 |                         0 |
| A0+G2   | Known inputs     |                      11.23 |                          6.45 |                         0 |
| A0+G2   | Deployment proxy |                       9.56 |                          6.03 |                         0 |

P15-G5 changes the output glucose forecast only and shares A0+G2's internal physiological states.

## Bounded sensitivity and retrospective headroom

The known-input sample contains 295 development and 211 validation windows, enriched by patient, glucose range and trend. It is distinct from the full-window benchmark. Only retrospective fits within this section use the future glucose trace.

| Fit                     |   Windows |   Frozen MAE |   Fitted MAE |   MAE reduction |   Negative EGP windows |   Both EGP nonnegative |   Reduction on that subset |
|:------------------------|----------:|-------------:|-------------:|----------------:|-----------------------:|-----------------------:|---------------------------:|
| joint_parameters_states |       211 |        22.92 |         3.7  |           19.22 |                    106 |                     86 |                      18.79 |
| group_all_parameters    |       211 |        22.92 |         4.93 |           17.99 |                     98 |                     95 |                      17.06 |
| state_all_hidden        |       211 |        22.92 |         7.29 |           15.63 |                     93 |                    114 |                      14.85 |
| group_insulin           |       211 |        22.92 |         7.6  |           15.32 |                     55 |                    131 |                      14.01 |
| group_glucose_flux      |       211 |        22.92 |        10.31 |           12.61 |                     50 |                    161 |                      12.47 |
| state_insulin_depot     |       211 |        22.92 |        12.18 |           10.74 |                     69 |                    138 |                       9.24 |
| single_si1              |       211 |        22.92 |        12.49 |           10.43 |                     50 |                    161 |                       9.56 |
| single_si3              |       211 |        22.92 |        13.36 |            9.56 |                     78 |                    108 |                       7.36 |
| single_si2              |       211 |        22.92 |        13.39 |            9.53 |                     50 |                    161 |                       8.48 |
| single_f01              |       211 |        22.92 |        13.74 |            9.18 |                     50 |                    161 |                       9.31 |
| state_insulin_action    |       211 |        22.92 |        13.78 |            9.14 |                     71 |                    138 |                       8.63 |
| single_egp0             |       211 |        22.92 |        15.44 |            7.48 |                     50 |                    161 |                       8.57 |
| single_tmax_i           |       211 |        22.92 |        15.57 |            7.35 |                     67 |                    138 |                       4.73 |
| state_gut               |       211 |        22.92 |        15.8  |            7.12 |                     50 |                    161 |                       6.3  |
| single_tmax_g           |       211 |        22.92 |        16.41 |            6.51 |                     50 |                    161 |                       6.43 |
| state_q2                |       211 |        22.92 |        16.62 |            6.3  |                     50 |                    161 |                       6.45 |

**Fixed probes in the same validation sample**

|   Minutes | Group             | Probe                  |   Windows |   MAE |   Bias |
|----------:|:------------------|:-----------------------|----------:|------:|-------:|
|        60 | all               | frozen_A0+G2           |       211 | 26.14 |  -2.48 |
|        60 | rapid_future_rise | frozen_A0+G2           |        72 | 28.41 | -23.26 |
|        60 | rapid_future_fall | frozen_A0+G2           |        47 | 31.41 |  23.76 |
|       120 | all               | frozen_A0+G2           |       211 | 29.69 |   7.27 |
|       120 | rapid_future_rise | frozen_A0+G2           |         7 | 57.29 | -57.29 |
|       120 | rapid_future_fall | frozen_A0+G2           |         8 | 20.15 |   3.09 |
|        60 | all               | parameter_tmax_i_0.8x  |       211 | 29.3  |  -8.68 |
|        60 | rapid_future_rise | parameter_tmax_i_0.8x  |        72 | 35.27 | -32.68 |
|        60 | rapid_future_fall | parameter_tmax_i_0.8x  |        47 | 31.01 |  17.21 |
|       120 | all               | parameter_tmax_i_0.8x  |       211 | 27.92 |  -1.26 |
|       120 | rapid_future_rise | parameter_tmax_i_0.8x  |         7 | 77.16 | -77.16 |
|       120 | rapid_future_fall | parameter_tmax_i_0.8x  |         8 | 16.61 |  -3.63 |
|        60 | all               | parameter_tmax_i_1.2x  |       211 | 25.57 |   2.89 |
|        60 | rapid_future_rise | parameter_tmax_i_1.2x  |        72 | 25.34 | -16.48 |
|        60 | rapid_future_fall | parameter_tmax_i_1.2x  |        47 | 35.3  |  31.51 |
|       120 | all               | parameter_tmax_i_1.2x  |       211 | 33.47 |  15.64 |
|       120 | rapid_future_rise | parameter_tmax_i_1.2x  |         7 | 44.36 | -40.48 |
|       120 | rapid_future_fall | parameter_tmax_i_1.2x  |         8 | 24.61 |  15.02 |
|        60 | all               | parameter_tmax_g_0.8x  |       211 | 25.56 |   4.68 |
|        60 | rapid_future_rise | parameter_tmax_g_0.8x  |        72 | 27.84 |  -2.88 |
|        60 | rapid_future_fall | parameter_tmax_g_0.8x  |        47 | 29.51 |  19.24 |
|       120 | all               | parameter_tmax_g_0.8x  |       211 | 34.19 |  10.64 |
|       120 | rapid_future_rise | parameter_tmax_g_0.8x  |         7 | 47.8  | -40.25 |
|       120 | rapid_future_fall | parameter_tmax_g_0.8x  |         8 | 18.95 | -10.83 |
|        60 | all               | parameter_tmax_g_1.2x  |       211 | 31.09 |  -8.17 |
|        60 | rapid_future_rise | parameter_tmax_g_1.2x  |        72 | 38.85 | -38.03 |
|        60 | rapid_future_fall | parameter_tmax_g_1.2x  |        47 | 32.59 |  25.5  |
|       120 | all               | parameter_tmax_g_1.2x  |       211 | 27.74 |   3.34 |
|       120 | rapid_future_rise | parameter_tmax_g_1.2x  |         7 | 73.02 | -73.02 |
|       120 | rapid_future_fall | parameter_tmax_g_1.2x  |         8 | 21.24 |  10.64 |
|        60 | all               | replay_24h_repeated_q1 |       211 | 28.48 |  -9.52 |
|        60 | rapid_future_rise | replay_24h_repeated_q1 |        72 | 35.81 | -33.53 |
|        60 | rapid_future_fall | replay_24h_repeated_q1 |        47 | 28.71 |  18.82 |
|       120 | all               | replay_24h_repeated_q1 |       211 | 27.22 |  -1.24 |
|       120 | rapid_future_rise | replay_24h_repeated_q1 |         7 | 64.49 | -64.49 |
|       120 | rapid_future_fall | replay_24h_repeated_q1 |         8 | 18.83 |  -1.94 |
|        60 | all               | replay_6h_origin_only  |       211 | 29.48 |   0.39 |
|        60 | rapid_future_rise | replay_6h_origin_only  |        72 | 27.16 | -14.71 |
|        60 | rapid_future_fall | replay_6h_origin_only  |        47 | 27.07 |  13.18 |
|       120 | all               | replay_6h_origin_only  |       211 | 32    |   9.85 |
|       120 | rapid_future_rise | replay_6h_origin_only  |         7 | 48.77 | -41.38 |
|       120 | rapid_future_fall | replay_6h_origin_only  |         8 | 18.93 |  -4.85 |

## Ranked intervention priorities

Estimated improvement is the reduction in 24-step trajectory MAE on the enriched validation sample. The fits use later glucose outcomes. Shared fitting directions make these gains nonadditive.

| Restricted fit       |   Oracle reduction |   Common EGP-valid windows |   Reduction on common subset |   Converged fits |
|:---------------------|-------------------:|---------------------------:|-----------------------------:|-----------------:|
| single_tmax_g        |               6.51 |                         66 |                         4.89 |              191 |
| group_all_parameters |              17.99 |                         66 |                        17.37 |              158 |
| state_all_hidden     |              15.63 |                         66 |                        15.65 |              211 |
| group_insulin        |              15.32 |                         66 |                        15.16 |              159 |

1. **Carbohydrate appearance timing.** In 979 single early-meal windows, the gastric simulator's peak was 14.61 mg/dL low on average and 15 minutes late among 456 interior peak pairs. Shortening tmax_g by 20% shifted rapid-rise 60-minute bias from -23.26 to -2.88 mg/dL. The same fixed change raised 120-minute sample MAE by 4.50 mg/dL. Test meal-time alignment and a bounded context-dependent appearance shape before applying a global timing change. The signals describe effective model timing because these meal windows also contain boluses and CGM does not measure gut appearance. The gastric-only oracle shortened tmax_g in 35 rapid-rise windows and lengthened it in 37. The direction was not uniform across windows.

2. **Forecast-time parameter estimation.** The all-parameter oracle reduced trajectory MAE by 17.99 mg/dL. Its gain includes directions that can compensate for hidden-state and input error. Test identifiable parameter groups separately after the carbohydrate timing comparison.

3. **Hidden-state estimation.** With Q1 fixed, fitting hidden states reduced MAE by 15.63 mg/dL. Origin-only Q1 alignment increased 60-minute sample MAE by 3.34 mg/dL relative to repeated alignment. A small, constrained Q2/gut-state EKF or UKF comparison is justified after the timing audit, with repeated Q1 as the control. The oracle sees future glucose, so its improvement is not a bound on what a real-time filter can observe.

4. **Insulin dynamics.** Shortening tmax_i by 20% shifted rapid-fall bias from 23.76 to 17.21 mg/dL and rapid-rise bias from -23.26 to -32.68 mg/dL. Insulin action peaks are frequently censored at forecast end, and the measured cohort mixes bolus and meal effects. Screen timing and sensitivity separately before revising insulin dynamics.

The four primary fits and frozen reference retained 66 common nonnegative-EGP windows. The joint fit reduced MAE by 19.22 mg/dL and had 106 negative-EGP windows. The optimizer retained feasible solutions when a solve reached its budget. Convergence counts describe numerical stopping, and none of these oracle scores identify true physiology.

**Implement first:** compare a bounded meal-appearance timing/shape change against announcement-versus-consumption timing on development patients, then lock it for validation. Preserve repeated Q1 alignment and use the frozen insulin dynamics and dose optimizer. Check 30/60/120 errors and low-glucose detection together.

The earlier UKF experiment with a different frozen comparator worsened deployment 120-minute patient-macro MAE by 4.856 mg/dL. Its result is a reason to benchmark a new state estimator against repeated Q1 alignment. [Archived UKF validation](https://github.com/mariamabdelazim1/GlucoTwin_New/blob/139521d/services/prediction/research/phase_6_ukf/PHASE_6_REPORT.md)

The original Padova Parquet was the only dataset. Its hash is rejected by the production verifier, so the existing exact-pair research exception applies. All 208 automated tests passed. [Evaluation audit](phase19_1/evaluation_audit.json)

[All forecast metrics and patients](phase19_1/validation_forecast_metrics.csv) · [Equal-weight patients](phase19_1/equal_patient_metrics.csv) · [Sensitivity results](phase19_1/validation_sensitivity.csv) · [Oracle headroom](phase19_1/validation_oracle_headroom.csv) · [Fitted values](phase19_1/validation_oracle_fitted_values.csv)
