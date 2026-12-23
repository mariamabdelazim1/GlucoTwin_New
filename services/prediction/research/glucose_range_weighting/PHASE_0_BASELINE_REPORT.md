# Phase 0 baseline report

**Result label:** exploratory evaluation on the structurally compatible available dataset under an exact research-only SHA-256 override.

## Provenance and architecture audit

The protected checkpoint is `0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac` and remained byte-identical. It expects dataset `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`; the only compatible local dataset is `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`. The production verifier rejected it as designed. No exact matching local dataset was found.

The verified model uses 288 completed five-minute intervals plus the boundary row, four existing features, 15-minute GRU aggregation, two 64-unit GRU layers, seven bounded physiological parameters, a ten-state Hovorka-inspired simulator, six-hour initialization, historical Q1 alignment, five-substep RK4, fixed 70 kg, and 24 five-minute forecasts. No residual correction was used.

The available parquet has 1,455,319 rows and 18 columns across 17 development, 6 validation, and 6 testing patients, spanning 2027-01-01 through 2027-06-29. Timestamps are unique and five-minute spaced; required values are finite; one terminal validation row covers four rather than five source minutes and is excluded by window eligibility. Full schema, IDs, units, and split counts are in `MODEL_DATA_AUDIT.json`.

The exact current fine-tune source is unavailable. A1 reconstructs the preserved squared-plus-Huber forecast objective and parameter prior, with the checkpoint-recorded 2× high-target weight. There is no preserved nonuniform horizon weighting.

Both evaluation modes follow the archived short-horizon research protocol and use announced carbohydrates for physiological replay. The serving endpoint instead uses consumed carbohydrates for historical physiological replay. The deployment benchmark uses the recorded basal sequence as a proxy for a known schedule, retains origin-row events, and zeros later bolus and meal inputs. All model inputs exclude future CGM.

## Target distribution

| split       | scope           | range   |   count |   percent |
|:------------|:----------------|:--------|--------:|----------:|
| development | 30m             | low     |    4016 |     11    |
| development | 30m             | normal  |   30332 |     83.1  |
| development | 30m             | high    |    2151 |      5.89 |
| development | 60m             | low     |    4016 |     11    |
| development | 60m             | normal  |   30141 |     82.58 |
| development | 60m             | high    |    2342 |      6.42 |
| development | 120m            | low     |    3961 |     10.85 |
| development | 120m            | normal  |   30338 |     83.12 |
| development | 120m            | high    |    2200 |      6.03 |
| development | trajectory_120m | low     |   95886 |     10.95 |
| development | trajectory_120m | normal  |  725467 |     82.82 |
| development | trajectory_120m | high    |   54623 |      6.24 |
| validation  | 30m             | low     |     265 |      2.44 |
| validation  | 30m             | normal  |    9851 |     90.53 |
| validation  | 30m             | high    |     765 |      7.03 |
| validation  | 60m             | low     |     255 |      2.34 |
| validation  | 60m             | normal  |    9743 |     89.54 |
| validation  | 60m             | high    |     883 |      8.12 |
| validation  | 120m            | low     |     264 |      2.43 |
| validation  | 120m            | normal  |    9849 |     90.52 |
| validation  | 120m            | high    |     768 |      7.06 |
| validation  | trajectory_120m | low     |    6452 |      2.47 |
| validation  | trajectory_120m | normal  |  234762 |     89.9  |
| validation  | trajectory_120m | high    |   19930 |      7.63 |

Distinct low/high episodes are counted as contiguous runs across each patient's non-overlapping 24-step target trajectory. Per-patient episode counts are in `glucose_episodes.csv`; their split totals are: development: 5894 low, 3888 high; validation: 658 low, 1802 high.

## Frozen A0 validation metrics

| scenario                 |   horizon_min |     n |    mae |   rmse |   threshold_accuracy |   low_mae |   normal_mae |   high_mae |   balanced_mae |    bias |   median_absolute_error |   p90_absolute_error |   p95_absolute_error |
|:-------------------------|--------------:|------:|-------:|-------:|---------------------:|----------:|-------------:|-----------:|---------------:|--------:|------------------------:|---------------------:|---------------------:|
| known_inputs             |            30 | 10881 | 13.785 | 19.641 |                0.829 |    15.245 |       12.195 |     33.758 |         20.399 |  -0.612 |                  10.26  |               28.259 |               36.28  |
| known_inputs             |            60 | 10881 | 17.86  | 25.178 |                0.725 |    19.987 |       15.369 |     44.733 |         26.696 |  -2.003 |                  13.393 |               36.435 |               49.192 |
| known_inputs             |           120 | 10881 | 22.8   | 30     |                0.59  |    29.404 |       20.844 |     45.611 |         31.953 |  -3.232 |                  18.438 |               47.358 |               59.198 |
| deployment_no_new_events |            30 | 10881 | 13.835 | 19.675 |                0.828 |    14.842 |       12.259 |     33.784 |         20.295 |  -1.18  |                  10.347 |               28.282 |               36.421 |
| deployment_no_new_events |            60 | 10881 | 19.974 | 28.82  |                0.689 |    19.498 |       16.972 |     53.233 |         29.901 |  -4.973 |                  14.324 |               42.34  |               58.225 |
| deployment_no_new_events |           120 | 10881 | 29.207 | 41.304 |                0.509 |    28.56  |       24.283 |     92.575 |         48.473 | -13.417 |                  21.721 |               61.036 |               80.087 |

Patient-macro metrics, complete trajectory metrics, severe-range counts, and every range-specific RMSE/accuracy/bias are in `metrics.csv`; per-patient values are in `per_patient_metrics.csv`.

## Event detection

| scenario                 |   horizon_min | event   |   tp |    tn |   fp |   fn |   precision |   recall |   specificity |    f1 |   false_positive_rate |   false_negative_rate |
|:-------------------------|--------------:|:--------|-----:|------:|-----:|-----:|------------:|---------:|--------------:|------:|----------------------:|----------------------:|
| known_inputs             |            30 | low     |  103 | 10572 |   44 |  162 |       0.701 |    0.389 |         0.996 | 0.5   |                 0.004 |                 0.611 |
| known_inputs             |            30 | high    |  425 |  9864 |  252 |  340 |       0.628 |    0.556 |         0.975 | 0.589 |                 0.025 |                 0.444 |
| known_inputs             |            60 | low     |   64 | 10592 |   34 |  191 |       0.653 |    0.251 |         0.997 | 0.363 |                 0.003 |                 0.749 |
| known_inputs             |            60 | high    |  349 |  9729 |  269 |  534 |       0.565 |    0.395 |         0.973 | 0.465 |                 0.027 |                 0.605 |
| known_inputs             |           120 | low     |   37 | 10576 |   41 |  227 |       0.474 |    0.14  |         0.996 | 0.216 |                 0.004 |                 0.86  |
| known_inputs             |           120 | high    |  313 |  9668 |  445 |  455 |       0.413 |    0.408 |         0.956 | 0.41  |                 0.044 |                 0.592 |
| deployment_no_new_events |            30 | low     |  108 | 10570 |   46 |  157 |       0.701 |    0.408 |         0.996 | 0.516 |                 0.004 |                 0.592 |
| deployment_no_new_events |            30 | high    |  425 |  9865 |  251 |  340 |       0.629 |    0.556 |         0.975 | 0.59  |                 0.025 |                 0.444 |
| deployment_no_new_events |            60 | low     |   65 | 10580 |   46 |  190 |       0.586 |    0.255 |         0.996 | 0.355 |                 0.004 |                 0.745 |
| deployment_no_new_events |            60 | high    |  330 |  9753 |  245 |  553 |       0.574 |    0.374 |         0.975 | 0.453 |                 0.025 |                 0.626 |
| deployment_no_new_events |           120 | low     |   39 | 10554 |   63 |  225 |       0.382 |    0.148 |         0.994 | 0.213 |                 0.006 |                 0.852 |
| deployment_no_new_events |           120 | high    |   75 |  9851 |  262 |  693 |       0.223 |    0.098 |         0.974 | 0.136 |                 0.026 |                 0.902 |

## Severe ranges

|   horizon_min |   severe_low_n |   extreme_high_n |
|--------------:|---------------:|-----------------:|
|            30 |             59 |              119 |
|            60 |             48 |              150 |
|           120 |             68 |              105 |

Severe low means actual <54 mg/dL and extreme high means actual >250 mg/dL.

## Error diagnosis

The 60-minute known-input forecast underpredicted high targets by 41.18 mg/dL and overpredicted low targets by 19.50 mg/dL on average.

| group            |    n |   mae |   bias |
|:-----------------|-----:|------:|-------:|
| high_to_high     |  175 | 29.28 | -23.69 |
| high_to_normal   |  590 | 21.53 |  19.48 |
| low_to_high      |   18 | 81.66 | -81.66 |
| low_to_low       |  107 | 16.85 |  15.84 |
| low_to_normal    |  138 | 16.3  | -12.56 |
| normal_to_high   |  690 | 47.69 | -44.56 |
| normal_to_low    |  148 | 22.25 |  22.15 |
| normal_to_normal | 9015 | 14.95 |  -0.02 |

At 60 minutes, MAE during rapid recent rises was 26.73 mg/dL versus 16.34 during stable glucose. Rapid falls had a positive bias of 10.03 mg/dL. Origins within 30 minutes of a meal or bolus had MAEs of 30.86 and 30.21 mg/dL, respectively, versus about 13.3 when the last event was over six hours ago. Meal and bolus timing overlap, so these strata cannot isolate the effect of either treatment. MAE rose from 15.60 after small meals to 18.92 after large meals, while larger recorded boluses did not show the same gradient.

Patient-level 60-minute MAE ranged from 13.55 to 31.99 mg/dL. The shortest validation series contributed 146 of the 10,881 windows and had the highest MAE. Each of the other five patients contributed 2,147 windows.

See `baseline_detection_all_steps.csv` for detection across all 24 horizons, including severe low and extreme high, and `error_diagnosis.csv` for the full slope, timing, size, patient, and horizon strata.

## Phase 0 conclusion

The normal-target majority and opposing extreme-range biases support data imbalance as a plausible contributor. The larger errors during transitions and immediately after recorded events point to additional limitations. At 120 minutes, removing post-origin meal and bolus inputs raised MAE from 22.80 to 29.21 mg/dL and lowered high-glucose recall from 40.76% to 9.77%.
