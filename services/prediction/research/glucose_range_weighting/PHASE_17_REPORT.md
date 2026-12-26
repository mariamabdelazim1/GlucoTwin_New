# Phase 17 — forecast error diagnosis and future-event uncertainty

Used frozen P15-G5 on 36,499 development and 10,881 validation windows. The analysis below prioritizes validation. Development patients had prior A0 training exposure. Previously exposed testing patients stayed unopened.

Each oracle path only changes the inputs disclosed to the simulator. Gastric estimates, causal residual history and gating decisions are identical across paths. The deployment proxy and all-input validation forecasts reproduce Phase 15. The two additional channel combinations complete the factorial and are available in the CSVs.

## Matched validation scenarios

MAE is in mg/dL. Accuracy is percent using strict error below 22 mg/dL for low and normal and below 30 mg/dL for high. The CSVs include all range MAEs, recall, and false and missed calls at each horizon.

### 30 minutes

| Inputs                 |   MAE |   High MAE |   High bias |   Low |   Normal |   High |   Overall |
|:-----------------------|------:|-----------:|------------:|------:|---------:|-------:|----------:|
| Deployment proxy       | 12.63 |      27.46 |      -24    | 86.04 |    87.13 |  65.1  |     85.55 |
| Future meals only      | 12.62 |      27.43 |      -23.97 | 86.04 |    87.23 |  65.23 |     85.65 |
| Future boluses only    | 12.64 |      27.46 |      -24    | 86.04 |    87.09 |  65.1  |     85.52 |
| Future basal only      | 12.63 |      27.46 |      -24    | 86.04 |    87.13 |  65.1  |     85.55 |
| Future meals + boluses | 12.61 |      27.43 |      -23.97 | 86.04 |    87.25 |  65.23 |     85.67 |
| All future inputs      | 12.61 |      27.43 |      -23.97 | 86.04 |    87.25 |  65.23 |     85.67 |

### 60 minutes

| Inputs                 |   MAE |   High MAE |   High bias |   Low |   Normal |   High |   Overall |
|:-----------------------|------:|-----------:|------------:|------:|---------:|-------:|----------:|
| Deployment proxy       | 18.63 |      45.3  |      -41.16 | 74.9  |    73.36 |  45.41 |     71.12 |
| Future meals only      | 16.3  |      33.41 |      -28.13 | 73.33 |    77.06 |  56.51 |     75.31 |
| Future boluses only    | 19.05 |      47.29 |      -43.27 | 74.9  |    73.13 |  45.3  |     70.91 |
| Future basal only      | 18.63 |      45.3  |      -41.16 | 74.9  |    73.36 |  45.41 |     71.12 |
| Future meals + boluses | 16.41 |      35.08 |      -30.9  | 73.33 |    77.07 |  53    |     75.03 |
| All future inputs      | 16.41 |      35.08 |      -30.9  | 73.33 |    77.07 |  53    |     75.03 |

### 120 minutes

| Inputs                 |   MAE |   High MAE |   High bias |   Low |   Normal |   High |   Overall |
|:-----------------------|------:|-----------:|------------:|------:|---------:|-------:|----------:|
| Deployment proxy       | 28.03 |      88.91 |      -85.27 | 60.98 |    56.56 |  16.93 |     53.87 |
| Future meals only      | 23.94 |      39.49 |        9.84 | 60.23 |    60.82 |  47.27 |     59.85 |
| Future boluses only    | 31.22 |     108.61 |     -105.88 | 60.98 |    54.66 |  16.41 |     52.11 |
| Future basal only      | 28.03 |      88.91 |      -85.27 | 60.98 |    56.56 |  16.93 |     53.87 |
| Future meals + boluses | 21.57 |      35.48 |      -26.34 | 60.23 |    62.74 |  52.47 |     61.95 |
| All future inputs      | 21.57 |      35.48 |      -26.34 | 60.23 |    62.74 |  52.47 |     61.95 |

## Revealing recorded inputs

Positive values are reductions in MAE. Order-averaged channel contributions allocate the all-input difference across all possible disclosure orders. The last column is the interaction between meal and bolus disclosure with future basal hidden. It can be negative when the effects offset each other.

|   Minutes | Actual range   |   Windows |   Total |   Meals |   Boluses |   Basal |   Meal×bolus interaction |
|----------:|:---------------|----------:|--------:|--------:|----------:|--------:|-------------------------:|
|        30 | all            |     10881 |    0.02 |    0.02 |     -0    |       0 |                     0.03 |
|        30 | high           |       765 |    0.03 |    0.03 |     -0    |       0 |                    -0    |
|        60 | all            |     10881 |    2.23 |    2.49 |     -0.26 |       0 |                     0.3  |
|        60 | high           |       883 |   10.22 |   12.04 |     -1.83 |       0 |                     0.32 |
|       120 | all            |     10881 |    6.45 |    6.86 |     -0.41 |       0 |                     5.56 |
|       120 | high           |       768 |   53.43 |   61.28 |     -7.84 |       0 |                    23.72 |

### Observed high glucose by recorded event overlap

|   Minutes | Later events   |   Windows |   Total |   Meals |   Boluses |   Meal×bolus interaction |
|----------:|:---------------|----------:|--------:|--------:|----------:|-------------------------:|
|        60 | none           |       699 |    0    |    0    |      0    |                     0    |
|        60 | boluses        |        24 |   -5.7  |    0    |     -5.7  |                     0    |
|        60 | meals+boluses  |       160 |   57.23 |   66.47 |     -9.24 |                     1.76 |
|       120 | none           |       173 |    0    |    0    |      0    |                     0    |
|       120 | boluses        |        18 |   -3.95 |    0    |     -3.95 |                     0    |
|       120 | meals+boluses  |       577 |   71.24 |   81.56 |    -10.32 |                    31.57 |

## Where errors remain

Signed bias is predicted minus actual. Continuous persistence means every five-minute observation remains in its origin range through the endpoint. The data also include endpoint-only high-to-high and low-to-low strata.

|   Minutes | Group                     |   Windows |   Proxy MAE |   All-input MAE |   Proxy bias |   All-input bias |
|----------:|:--------------------------|----------:|------------:|----------------:|-------------:|-----------------:|
|        60 | no_future_events          |      9469 |       16.32 |           16.32 |         0.18 |             0.18 |
|        60 | post_meal_at_origin       |      1046 |       26.32 |           26.42 |       -13.88 |           -14.29 |
|        60 | post_new_meal_at_endpoint |      1356 |       34.7  |           16.77 |       -29.51 |            -3.37 |
|        60 | rapid_future_rise         |       711 |       55.23 |           39.51 |       -52.57 |           -36.54 |
|        60 | rapid_future_fall         |       410 |       24.83 |           24.89 |        19.58 |            19.72 |
|        60 | normal_to_high            |       690 |       49.47 |           37.32 |       -46.08 |           -33.9  |
|        60 | normal_to_low             |       148 |       17.06 |           17.35 |        16.64 |            16.93 |
|        60 | persistent_high           |       165 |       23.48 |           23.43 |       -15.55 |           -15.5  |
|        60 | persistent_low            |        80 |       16.91 |           18.25 |        14.17 |            15.61 |
|       120 | no_future_events          |      7536 |       20.97 |           20.97 |         1.31 |             1.31 |
|       120 | post_meal_at_origin       |      1046 |       32.07 |           31.33 |        21.96 |            20.27 |
|       120 | post_new_meal_at_endpoint |      3289 |       43.91 |           22.79 |       -39.75 |            -3.1  |
|       120 | rapid_future_rise         |       210 |      150.51 |           61.39 |      -149.4  |           -60.32 |
|       120 | rapid_future_fall         |       175 |       21.12 |           20.59 |        15.31 |            14.96 |
|       120 | normal_to_high            |       718 |       86.97 |           34.31 |       -83.14 |           -24.73 |
|       120 | normal_to_low             |       199 |       22.31 |           22.67 |        21.95 |            22.33 |
|       120 | persistent_high           |         3 |       21.31 |           21.31 |       -21.31 |           -21.31 |
|       120 | persistent_low            |        36 |       35.18 |           39.84 |        34.08 |            38.74 |

**Disjoint groups ranked by remaining high absolute error with all inputs**

|   Minutes | High group              |   Windows |   MAE |   Bias |   Share (%) |
|----------:|:------------------------|----------:|------:|-------:|------------:|
|        60 | rapid_rise              |       528 | 45.37 | -43.34 |       77.33 |
|        60 | nonrapid_high_origin    |       169 | 21.96 | -14.04 |       11.98 |
|        60 | nonrapid_normal_to_high |       186 | 17.8  | -10.91 |       10.68 |
|       120 | nonrapid_normal_to_high |       543 | 25.48 | -13.21 |       50.79 |
|       120 | rapid_rise              |       204 | 61.52 | -60.41 |       46.06 |
|       120 | nonrapid_high_origin    |        20 | 41.82 | -37.47 |        3.07 |
|       120 | other_nonrapid_high     |         1 | 20.98 |  20.98 |        0.08 |

### First crossing from normal glucose

Offsets use cases where both the observed and predicted trajectories cross by the same horizon. A positive offset is a delayed prediction. Misses are shown separately to avoid measuring timing only on successful forecasts.

|   Minutes | Inputs            | Crossing   |   Actual |   Missed (%) |   Late among matched (%) |   Median offset (min) |   Median abs offset (min) |
|----------:|:------------------|:-----------|---------:|-------------:|-------------------------:|----------------------:|--------------------------:|
|        60 | Deployment proxy  | low        |      285 |        82.46 |                    70    |                    10 |                      12.5 |
|        60 | Deployment proxy  | high       |      919 |        57.24 |                    60.31 |                     5 |                      10   |
|       120 | Deployment proxy  | low        |      482 |        76.14 |                    80    |                    30 |                      35   |
|       120 | Deployment proxy  | high       |     1619 |        68.44 |                    62.82 |                     5 |                      10   |
|        60 | All future inputs | low        |      285 |        83.16 |                    68.75 |                    10 |                      12.5 |
|        60 | All future inputs | high       |      919 |        51.36 |                    58.39 |                     5 |                      10   |
|       120 | All future inputs | low        |      482 |        77.39 |                    78.9  |                    30 |                      30   |
|       120 | All future inputs | high       |     1619 |        40.15 |                    59.75 |                     5 |                      10   |

### Age groups and patient variation

|   Minutes | Age group   |   Windows |   High windows |   Proxy high MAE |   All-input high MAE |
|----------:|:------------|----------:|---------------:|-----------------:|---------------------:|
|        60 | child       |      2293 |            470 |            62.55 |                49.39 |
|        60 | adolescent  |      4294 |            224 |            22.59 |                17.84 |
|        60 | adult       |      4294 |            189 |            29.3  |                19.95 |
|       120 | child       |      2293 |            411 |           104.16 |                44    |
|       120 | adolescent  |      4294 |            191 |            73.82 |                25.41 |
|       120 | adult       |      4294 |            166 |            68.52 |                25.96 |

| Patient        |   High windows |   Proxy high MAE |   All-input high MAE |   All-input high bias |
|:---------------|---------------:|-----------------:|---------------------:|----------------------:|
| adolescent#003 |            144 |            71.66 |                23.9  |                  6.86 |
| adolescent#006 |             47 |            80.42 |                30.01 |                -24.55 |
| adult#003      |             33 |            76.34 |                49.01 |                -48.24 |
| adult#010      |            133 |            66.58 |                20.24 |                 -9.28 |
| child#003      |             16 |            91.52 |                64.29 |                -60.46 |
| child#010      |            395 |           104.67 |                43.18 |                -41.18 |

Each validation age group has two patients. A single child accounts for 395 of the 768 high endpoints at 120 minutes, so these age differences also reflect patient mix.

## Physiological checks

The simulator comparison measures error before and after the existing P15-G5 output correction. Negative EGP is a diagnostic of the frozen internal equations. Its presence alone does not explain a particular forecast error.

| Inputs            |   Negative EGP windows (%) |   Negative EGP steps (%) |   Invalid glucose windows |
|:------------------|---------------------------:|-------------------------:|--------------------------:|
| Deployment proxy  |                       9.56 |                     6.03 |                         0 |
| All future inputs |                      11.23 |                     6.45 |                         0 |

|   Minutes | Inputs            | Stage                     |   Overall MAE |   High MAE |   High bias |
|----------:|:------------------|:--------------------------|--------------:|-----------:|------------:|
|        60 | Deployment proxy  | simulator_before_residual |         19.26 |      48.26 |      -44.7  |
|        60 | Deployment proxy  | frozen_P15-G5             |         18.63 |      45.3  |      -41.16 |
|       120 | Deployment proxy  | simulator_before_residual |         28.89 |      91.88 |      -88.98 |
|       120 | Deployment proxy  | frozen_P15-G5             |         28.03 |      88.91 |      -85.27 |
|        60 | All future inputs | simulator_before_residual |         16.97 |      37.97 |      -34.43 |
|        60 | All future inputs | frozen_P15-G5             |         16.41 |      35.08 |      -30.9  |
|       120 | All future inputs | simulator_before_residual |         21.8  |      37.47 |      -30.05 |
|       120 | All future inputs | frozen_P15-G5             |         21.57 |      35.48 |      -26.34 |

At most 0.00% of validation estimates for any parameter were within 1% of a parameter bound in log space. The bolus-only oracle produced 49 development and 5 validation nonpositive five-minute predictions. The bolus-plus-basal path duplicated these results because basal never changed after the origin in these windows. The original values remain in the metrics. Deployment and the all-input oracle had no nonpositive values. This incomplete-input stress case should not be interpreted as a treatment comparison.

## Ranked findings and next experiment

1. **Future meal uncertainty is the largest measured input limitation.** At 60 and 120 minutes, all-input disclosure reduced high-glucose MAE by 10.22 and 53.43 mg/dL in validation. Development showed the same direction, with reductions of 7.75 and 41.85 mg/dL. The validation meal contributions were 12.04 and 61.28 mg/dL after averaging disclosure order. Future basal contributed zero because the recorded basal did not change after the origin.

2. **Rapid rises and transitions dominate the remaining high error.** With all inputs, rapid rises accounted for 77% of high absolute error at 60 minutes. At 120 minutes, rapid rises and slower normal-to-high transitions accounted for about 97% together. Even event-free high windows had 35.45 and 26.42 mg/dL MAE at 60 and 120 minutes. With full disclosure, 40% of observed normal-to-high crossings were still missed by 120 minutes. Detected crossings had a median five-minute delay. Normal-to-low transitions tended to be overpredicted. These patterns support investigating meal timing alignment and state initialization after event uncertainty is addressed. They do not identify one physiological cause.

3. **Bolus information depends on meal information.** At 120 minutes, bolus-only disclosure increased high MAE from 88.91 to 108.61 mg/dL. Once meal information was visible, adding bolus information reduced high MAE from 39.49 to 35.48. The meal–bolus interaction was +23.72 mg/dL. At 60 minutes, the meal-only oracle had lower high MAE than the complete-input oracle. Selective disclosure can cancel bias, so neither pattern justifies suppressing recorded boluses in production.

**Next experiment:** build a causal probabilistic forecast of meal occurrence, timing and size, with joint scenarios for associated observed bolus events and an explicit no-event branch. Keep P15-G5 and the dose optimizers frozen. Score uncertainty calibration and high-glucose errors on patient-disjoint validation. Audit timing and physiological state errors on the fully disclosed and event-free cohorts in parallel. Defer further residual correction until these gaps are measured.

The original local Padova Parquet was the only input dataset. Its hash is rejected by the production verifier. This analysis used the existing exact-pair research exception. All 205 automated tests passed. [Protocol](phase17_protocol.md) · [Evaluation audit](phase17/evaluation_audit.json)

[Complete scenarios and patient metrics](phase17/metrics.csv) · [Cohort metrics](phase17/cohort_metrics.csv) · [Paired effects and detection](phase17/scenario_changes_vs_proxy.csv) · [Attribution and event patterns](phase17/disclosure_attribution.csv) · [Crossing timing](phase17/crossing_timing.csv) · [Parameter distributions](phase17/parameter_distributions.csv)
