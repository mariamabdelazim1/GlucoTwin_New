# Phase 8 — patient-level cross-validation

Completed **9 fresh fits** across 3 patient-disjoint folds and three seeds. Each of 17 development patients was scored out of fold once per seed, for 36,499 forecast windows per seed and mode. The six benchmark validation patients were reserved for Phase 9 and testing rows were excluded.

The earlier [Phase 8 report](https://github.com/mariamabdelazim1/GlucoTwin_New/blob/0b603e7/services/prediction/research/phase_8_final_validation/PHASE_8_REPORT.md) was a frozen-model confirmation with leave-one-patient-out summaries. This run adds actual retraining for the R3 recipe. Each fit starts from a random GRU and nominal physiological output. Feature normalization and the calibrated trajectory-loss coefficient use the training fold. The fixed final epoch is selected without a monitor set. The exploratory dataset hash override is unchanged.

## Known future inputs

MAE in mg/dL. Accuracy and recall in percent.

| aggregation           |   horizon_min |   mae_mean |   low_threshold_accuracy_mean |   normal_threshold_accuracy_mean |   high_threshold_accuracy_mean |   threshold_accuracy_mean |   low_recall_mean |   high_recall_mean |
|:----------------------|--------------:|-----------:|------------------------------:|---------------------------------:|-------------------------------:|--------------------------:|------------------:|-------------------:|
| Pooled windows        |            30 |      16.27 |                         83.08 |                            74.69 |                          60.51 |                     74.78 |             67.11 |              55.88 |
| Pooled windows        |            60 |      23.21 |                         69.38 |                            59.03 |                          45.99 |                     59.33 |             59.3  |              47.15 |
| Pooled windows        |           120 |      32.58 |                         53.28 |                            42.49 |                          35.33 |                     43.23 |             47.61 |              35.2  |
| Equal-weight patients |            30 |      16.27 |                         80.6  |                            73.79 |                          66.43 |                     74.78 |             44.74 |              49.8  |
| Equal-weight patients |            60 |      23.21 |                         62.89 |                            57.93 |                          47.34 |                     59.33 |             35.09 |              45.49 |
| Equal-weight patients |           120 |      32.58 |                         53.2  |                            42.17 |                          33.87 |                     43.23 |             30.65 |              37.95 |

## Deployment proxy

MAE in mg/dL. Accuracy and recall in percent.

| aggregation           |   horizon_min |   mae_mean |   low_threshold_accuracy_mean |   normal_threshold_accuracy_mean |   high_threshold_accuracy_mean |   threshold_accuracy_mean |   low_recall_mean |   high_recall_mean |
|:----------------------|--------------:|-----------:|------------------------------:|---------------------------------:|-------------------------------:|--------------------------:|------------------:|-------------------:|
| Pooled windows        |            30 |      16.2  |                         84.94 |                            74.7  |                          60.51 |                     74.99 |             69.44 |              55.83 |
| Pooled windows        |            60 |      24.41 |                         73.5  |                            56.72 |                          38.64 |                     57.41 |             63.18 |              43.11 |
| Pooled windows        |           120 |      35.62 |                         57.31 |                            39.39 |                          17.59 |                     40.02 |             52.49 |              15.68 |
| Equal-weight patients |            30 |      16.2  |                         81.69 |                            73.79 |                          66.43 |                     74.99 |             46.19 |              42.66 |
| Equal-weight patients |            60 |      24.41 |                         65.47 |                            55.55 |                          37.72 |                     57.41 |             36.5  |              39.66 |
| Equal-weight patients |           120 |      35.62 |                         54.04 |                            39.56 |                          10.6  |                     40.02 |             32.13 |              11.62 |

These are cold-start, out-of-fold results for the R3 training recipe. The deployed A0 checkpoint and the mature frozen R3 checkpoints were excluded from fold fitting and out-of-fold comparison. Phase 9 uses these independent predictions on development patients for rule selection.

[Fold assignments](phase8/fold_assignments.csv) · [Training audit](phase8/training_runs.csv) · [Patient results](phase8/patient_by_seed.csv) · [Aggregates](phase8/out_of_fold_mean_sd.csv)
