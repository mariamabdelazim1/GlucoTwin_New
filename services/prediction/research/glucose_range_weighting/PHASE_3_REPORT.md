# Phase 3 — transition-aware training

**T1** ranks first among T1–T4 on mean known-input 60-minute balanced MAE (25.869 mg/dL). **T4** leads the new candidates in the no-new-events deployment proxy (29.207 mg/dL).

## Setup

Exploratory results use the existing dataset hash override and the original 36,499 development and 10,881 validation windows. Testing patients were excluded. All 12 runs started independently from A0 and matched the total optimizer updates of their same-seed A1 control. Checkpoint selection still uses unmodified first-hour validation balanced MAE, so the selected epoch may differ from A1.

T1 multiplies the existing pointwise weight by 2 only for a normal origin and an out-of-range actual target at that step. T2, T3 and T4 add one auxiliary loss each. Their coefficients were set using 2,048 development windows before training. Each weighted auxiliary was 20% of the A1 forecast loss at frozen A0 on that calibration sample.

T1 transition multiplier 2.0 | T2 coefficient 0.21592 | T3 coefficient 5.09989 | T4 coefficient 0.21568

## Forecast accuracy

Accuracy uses strict absolute errors below 22 mg/dL for low and normal targets and below 30 mg/dL for high targets. Balanced metrics average each range equally. A0 has one deterministic evaluation.

### Known inputs

Overall MAE in mg/dL (mean ± SD).

| experiment   | 30           | 60           | 120          |
|:-------------|:-------------|:-------------|:-------------|
| A0           | 13.78        | 17.86        | 22.80        |
| A1           | 13.73 ± 0.05 | 17.85 ± 0.05 | 22.85 ± 0.05 |
| W1           | 13.81 ± 0.12 | 18.00 ± 0.19 | 23.14 ± 0.23 |
| S2           | 14.09 ± 0.02 | 18.61 ± 0.03 | 24.12 ± 0.10 |
| T1           | 13.86 ± 0.05 | 18.13 ± 0.05 | 23.44 ± 0.03 |
| T2           | 13.70 ± 0.10 | 17.81 ± 0.13 | 22.76 ± 0.15 |
| T3           | 13.54 ± 0.12 | 17.70 ± 0.15 | 22.35 ± 0.23 |
| T4           | 13.71 ± 0.10 | 17.81 ± 0.13 | 22.69 ± 0.16 |

60-minute MAE in mg/dL by range.

| experiment   |   low_mae_mean |   normal_mae_mean |   high_mae_mean |   balanced_mae_mean |
|:-------------|---------------:|------------------:|----------------:|--------------------:|
| A0           |         19.987 |            15.369 |          44.733 |              26.696 |
| A1           |         19.825 |            15.511 |          43.085 |              26.14  |
| W1           |         19.801 |            15.744 |          42.406 |              25.984 |
| S2           |         19.592 |            16.481 |          41.86  |              25.978 |
| T1           |         19.498 |            15.915 |          42.195 |              25.869 |
| T2           |         19.7   |            15.49  |          42.877 |              26.022 |
| T3           |         19.926 |            15.269 |          43.846 |              26.347 |
| T4           |         19.715 |            15.503 |          42.751 |              25.99  |

60-minute threshold accuracy by range (%).

| experiment   |   low |   normal |   high |   balanced |
|:-------------|------:|---------:|-------:|-----------:|
| A0           | 62.35 |    75.15 |  46.55 |      61.35 |
| A1           | 62.22 |    74.65 |  47.11 |      61.33 |
| W1           | 62.48 |    73.99 |  47.68 |      61.38 |
| S2           | 64.18 |    72.16 |  48.13 |      61.49 |
| T1           | 64.84 |    73.56 |  47.9  |      62.1  |
| T2           | 62.48 |    74.65 |  47.19 |      61.44 |
| T3           | 62.48 |    75.41 |  46.43 |      61.44 |
| T4           | 62.35 |    74.6  |  47.26 |      61.41 |

### Deployment no new events

Overall MAE in mg/dL (mean ± SD).

| experiment   | 30           | 60           | 120          |
|:-------------|:-------------|:-------------|:-------------|
| A0           | 13.84        | 19.97        | 29.21        |
| A1           | 13.78 ± 0.04 | 19.96 ± 0.04 | 29.32 ± 0.25 |
| W1           | 13.84 ± 0.12 | 20.13 ± 0.19 | 29.53 ± 0.19 |
| S2           | 14.13 ± 0.01 | 20.82 ± 0.03 | 30.55 ± 0.19 |
| T1           | 13.91 ± 0.04 | 20.31 ± 0.03 | 29.98 ± 0.21 |
| T2           | 13.74 ± 0.10 | 19.92 ± 0.11 | 29.23 ± 0.05 |
| T3           | 13.58 ± 0.12 | 19.72 ± 0.14 | 28.62 ± 0.24 |
| T4           | 13.75 ± 0.10 | 19.92 ± 0.11 | 29.14 ± 0.02 |

60-minute MAE in mg/dL by range.

| experiment   |   low_mae_mean |   normal_mae_mean |   high_mae_mean |   balanced_mae_mean |
|:-------------|---------------:|------------------:|----------------:|--------------------:|
| A0           |         19.498 |            16.972 |          53.233 |              29.901 |
| A1           |         19.335 |            17.105 |          51.596 |              29.345 |
| W1           |         19.3   |            17.341 |          51.18  |              29.274 |
| S2           |         19.085 |            18.132 |          50.965 |              29.394 |
| T1           |         18.993 |            17.557 |          51.121 |              29.224 |
| T2           |         19.209 |            17.084 |          51.414 |              29.236 |
| T3           |         19.447 |            16.806 |          51.969 |              29.407 |
| T4           |         19.221 |            17.093 |          51.306 |              29.207 |

60-minute threshold accuracy by range (%).

| experiment   |   low |   normal |   high |   balanced |
|:-------------|------:|---------:|-------:|-----------:|
| A0           | 63.14 |    71.5  |  41.45 |      58.69 |
| A1           | 63.01 |    71.02 |  41.98 |      58.67 |
| W1           | 63.27 |    70.3  |  42.28 |      58.61 |
| S2           | 64.97 |    68.41 |  42.13 |      58.5  |
| T1           | 65.62 |    69.81 |  42.39 |      59.27 |
| T2           | 63.27 |    70.99 |  42.02 |      58.76 |
| T3           | 63.27 |    71.77 |  41.6  |      58.88 |
| T4           | 63.14 |    70.96 |  42.09 |      58.73 |

## Transitions and rapid changes

Groups use the measured origin and actual endpoint. Post-event windows start within 30 minutes of the last meal or bolus. Rapid recent change uses the observed 15-minute pre-origin slope. Rapid future change is an evaluation-only grouping of the observed origin-to-endpoint slope. Rates near zero are excluded from direction errors as specified in the protocol.

60-minute transition window counts are normal → high 690, normal → low 148, high → high 175, low → low 107, normal → normal 9,015.

### Known inputs

Mean 60-minute transition MAE in mg/dL.

| experiment   |   normal_to_high |   normal_to_low |   high_to_high |   low_to_low |   normal_to_normal |
|:-------------|-----------------:|----------------:|---------------:|-------------:|-------------------:|
| A0           |            47.69 |           22.25 |          29.28 |        16.85 |              14.95 |
| A1           |            46.25 |           21.96 |          26.67 |        16.87 |              15.03 |
| W1           |            45.49 |           21.82 |          26.35 |        17    |              15.23 |
| S2           |            44.99 |           21.56 |          25.58 |        16.87 |              15.9  |
| T1           |            45.2  |           21.22 |          26.42 |        17.12 |              15.41 |
| T2           |            45.95 |           21.8  |          26.8  |        16.8  |              15.01 |
| T3           |            47.04 |           22.2  |          27.25 |        16.78 |              14.78 |
| T4           |            45.82 |           21.85 |          26.71 |        16.76 |              15.03 |

Mean 60-minute MAE in mg/dL for rapid changes and post-event windows.

| experiment   |   rapid_recent_rise |   rapid_recent_fall |   rapid_future_rise |   rapid_future_fall |   post_meal |   post_bolus |
|:-------------|--------------------:|--------------------:|--------------------:|--------------------:|------------:|-------------:|
| A0           |               26.73 |               17.8  |               50.28 |               28.69 |       30.86 |        30.21 |
| A1           |               26.06 |               18.05 |               48.97 |               29.89 |       30.05 |        29.43 |
| W1           |               26.48 |               18.41 |               48.36 |               30.51 |       30.24 |        29.62 |
| S2           |               27.35 |               19.27 |               48.16 |               32.18 |       31.21 |        30.55 |
| T1           |               26.68 |               18.35 |               48.17 |               30.45 |       30.3  |        29.69 |
| T2           |               26.12 |               17.97 |               48.73 |               29.8  |       29.96 |        29.34 |
| T3           |               25.79 |               17.96 |               49.82 |               29.72 |       29.97 |        29.33 |
| T4           |               26.07 |               18.03 |               48.59 |               29.83 |       29.93 |        29.32 |

### Deployment no new events

Mean 60-minute transition MAE in mg/dL.

| experiment   |   normal_to_high |   normal_to_low |   high_to_high |   low_to_low |   normal_to_normal |
|:-------------|-----------------:|----------------:|---------------:|-------------:|-------------------:|
| A0           |            57.89 |           22.05 |          29.32 |        15.97 |              16.65 |
| A1           |            56.46 |           21.75 |          26.71 |        16    |              16.72 |
| W1           |            56.02 |           21.61 |          26.39 |        16.11 |              16.92 |
| S2           |            55.94 |           21.34 |          25.61 |        15.97 |              17.65 |
| T1           |            55.93 |           21    |          26.46 |        16.22 |              17.15 |
| T2           |            56.2  |           21.58 |          26.84 |        15.92 |              16.7  |
| T3           |            56.77 |           21.99 |          27.29 |        15.93 |              16.41 |
| T4           |            56.09 |           21.64 |          26.75 |        15.88 |              16.71 |

Mean 60-minute MAE in mg/dL for rapid changes and post-event windows.

| experiment   |   rapid_recent_rise |   rapid_recent_fall |   rapid_future_rise |   rapid_future_fall |   post_meal |   post_bolus |
|:-------------|--------------------:|--------------------:|--------------------:|--------------------:|------------:|-------------:|
| A0           |               27.4  |               18.55 |               63.18 |               28.63 |       30.75 |        30.1  |
| A1           |               26.71 |               18.8  |               61.87 |               29.82 |       29.99 |        29.37 |
| W1           |               27.13 |               19.14 |               61.58 |               30.44 |       30.21 |        29.59 |
| S2           |               28.04 |               20    |               61.79 |               32.1  |       31.22 |        30.56 |
| T1           |               27.36 |               19.11 |               61.59 |               30.37 |       30.28 |        29.67 |
| T2           |               26.77 |               18.72 |               61.66 |               29.73 |       29.91 |        29.29 |
| T3           |               26.41 |               18.7  |               62.28 |               29.65 |       29.89 |        29.25 |
| T4           |               26.72 |               18.78 |               61.54 |               29.76 |       29.89 |        29.28 |

### Five-minute changes through 60 minutes

Slope MAE is in mg/dL per minute. Direction errors include flat predictions on eligible actual moves.

| experiment   |   Known slope MAE |   Deployment slope MAE |   Known direction error (%) |   Deployment direction error (%) |
|:-------------|------------------:|-----------------------:|----------------------------:|---------------------------------:|
| A0           |             0.648 |                  0.668 |                      28.25  |                           32.462 |
| A1           |             0.646 |                  0.666 |                      28.187 |                           32.344 |
| W1           |             0.647 |                  0.667 |                      28.365 |                           32.594 |
| S2           |             0.652 |                  0.672 |                      29.072 |                           33.784 |
| T1           |             0.648 |                  0.668 |                      28.409 |                           32.782 |
| T2           |             0.645 |                  0.665 |                      28.151 |                           32.311 |
| T3           |             0.642 |                  0.661 |                      27.916 |                           31.971 |
| T4           |             0.645 |                  0.665 |                      28.106 |                           32.258 |

## Acceptance and recommendation

Known-input passes out of three seeds: T1 0/3, T2 3/3, T3 0/3, T4 3/3.

Deployment passes out of three seeds: T1 0/3, T2 3/3, T3 1/3, T4 3/3.

Relative to A1, T1 changed normal-to-high MAE by -1.05 mg/dL and normal-to-low MAE by -0.74 mg/dL. On all 60-minute windows the changes were +0.40 mg/dL for normal-range MAE, +0.002 mg/dL/min for slope MAE, and +0.22 percentage points for direction errors. Its known-input failures across seeds were normal mae guard, overall mae guard, high fpr guard, mae 120 guard. Among the new objectives, T1 had the lowest normal-to-high MAE and T1 had the lowest normal-to-low MAE.

**T4 is the recommended research candidate.** It passed every guardrail on all three seeds in both modes. Keep A0 in production.

See the [seed-level acceptance checks](phase3/acceptance_by_seed.csv) for all guardrails.

See [all endpoint metrics](phase3/endpoint_mean_sd.csv) for 30-, 60- and 120-minute metrics, including event recall, false alarms, misses and signed bias. [Diagnostic metrics](phase3/diagnostic_mean_sd.csv) include counts, 5-minute slope MAE and direction errors by cohort and horizon, in both modes. [Patient results](phase3/per_patient_mean_sd.csv) report mean and sample SD across the same seeds.

Training used the same batch sizes and 198/252/216 optimizer updates for seeds 42/123/2026, respectively.
