# Phase 4 — hard-example mining

**T4+H1** has the lowest mean known-input balanced MAE among the mining variants (26.153 mg/dL at 60 minutes). **T4+H1** leads the mining variants in the deployment proxy (29.370 mg/dL).

All 18 mining runs started from A0. Each matched its same-seed A1 or T4 control for total optimizer updates. Validation selected checkpoints with the original score and distribution. The protocol preserves the 2× high-target weight, the physiological prior and the Phase 3 T4 coefficient. Results use the same exploratory dataset hash override. Testing patients were excluded.

## Accuracy at 30, 60 and 120 minutes

### Known inputs

Overall MAE in mg/dL (mean ± sample SD across seeds). A0 is one evaluation.

| experiment   | 30           | 60           | 120          |
|:-------------|:-------------|:-------------|:-------------|
| A0           | 13.78        | 17.86        | 22.80        |
| A1           | 13.73 ± 0.05 | 17.85 ± 0.05 | 22.85 ± 0.05 |
| T4           | 13.71 ± 0.10 | 17.81 ± 0.13 | 22.69 ± 0.16 |
| H1           | 13.80 ± 0.03 | 17.95 ± 0.04 | 22.95 ± 0.07 |
| H2           | 13.76 ± 0.07 | 17.89 ± 0.08 | 22.97 ± 0.05 |
| H3           | 13.78 ± 0.02 | 17.91 ± 0.04 | 22.93 ± 0.00 |
| T4+H1        | 13.71 ± 0.07 | 17.82 ± 0.11 | 22.78 ± 0.08 |
| T4+H2        | 13.76 ± 0.08 | 17.90 ± 0.11 | 22.90 ± 0.11 |
| T4+H3        | 13.75 ± 0.09 | 17.87 ± 0.13 | 22.86 ± 0.06 |

Mean 60-minute MAE in mg/dL and threshold accuracy (%) under the original strict thresholds.

| experiment   |   low_mae_mean |   normal_mae_mean |   high_mae_mean |   balanced_mae_mean |   overall |   low |   normal |   high |   balanced |
|:-------------|---------------:|------------------:|----------------:|--------------------:|----------:|------:|---------:|-------:|-----------:|
| A0           |          19.99 |             15.37 |           44.73 |               26.7  |     72.53 | 62.35 |    75.15 |  46.55 |      61.35 |
| A1           |          19.82 |             15.51 |           43.09 |               26.14 |     72.13 | 62.22 |    74.65 |  47.11 |      61.33 |
| T4           |          19.71 |             15.5  |           42.75 |               25.99 |     72.1  | 62.35 |    74.6  |  47.26 |      61.41 |
| H1           |          19.95 |             15.62 |           43.08 |               26.22 |     71.75 | 61.83 |    74.22 |  47.34 |      61.13 |
| H2           |          19.84 |             15.53 |           43.32 |               26.23 |     72.06 | 61.96 |    74.59 |  47.07 |      61.21 |
| H3           |          19.81 |             15.54 |           43.56 |               26.3  |     72.02 | 61.96 |    74.55 |  47.04 |      61.18 |
| T4+H1        |          19.75 |             15.47 |           43.24 |               26.15 |     72.21 | 62.48 |    74.75 |  46.92 |      61.39 |
| T4+H2        |          19.86 |             15.55 |           43.23 |               26.21 |     71.97 | 62.35 |    74.45 |  47.3  |      61.37 |
| T4+H3        |          19.8  |             15.5  |           43.48 |               26.26 |     72.11 | 62.48 |    74.63 |  47.07 |      61.4  |

### Deployment no new events

Overall MAE in mg/dL (mean ± sample SD across seeds). A0 is one evaluation.

| experiment   | 30           | 60           | 120          |
|:-------------|:-------------|:-------------|:-------------|
| A0           | 13.84        | 19.97        | 29.21        |
| A1           | 13.78 ± 0.04 | 19.96 ± 0.04 | 29.32 ± 0.25 |
| T4           | 13.75 ± 0.10 | 19.92 ± 0.11 | 29.14 ± 0.02 |
| H1           | 13.84 ± 0.03 | 20.05 ± 0.04 | 29.25 ± 0.16 |
| H2           | 13.81 ± 0.07 | 20.02 ± 0.06 | 29.39 ± 0.07 |
| H3           | 13.83 ± 0.02 | 20.03 ± 0.03 | 29.35 ± 0.14 |
| T4+H1        | 13.76 ± 0.07 | 19.94 ± 0.10 | 29.32 ± 0.12 |
| T4+H2        | 13.81 ± 0.08 | 20.02 ± 0.10 | 29.37 ± 0.11 |
| T4+H3        | 13.80 ± 0.08 | 19.99 ± 0.12 | 29.31 ± 0.12 |

Mean 60-minute MAE in mg/dL and threshold accuracy (%) under the original strict thresholds.

| experiment   |   low_mae_mean |   normal_mae_mean |   high_mae_mean |   balanced_mae_mean |   overall |   low |   normal |   high |   balanced |
|:-------------|---------------:|------------------:|----------------:|--------------------:|----------:|------:|---------:|-------:|-----------:|
| A0           |          19.5  |             16.97 |           53.23 |               29.9  |     68.86 | 63.14 |    71.5  |  41.45 |      58.69 |
| A1           |          19.33 |             17.1  |           51.6  |               29.35 |     68.47 | 63.01 |    71.02 |  41.98 |      58.67 |
| T4           |          19.22 |             17.09 |           51.31 |               29.21 |     68.43 | 63.14 |    70.96 |  42.09 |      58.73 |
| H1           |          19.46 |             17.2  |           51.67 |               29.44 |     68.07 | 62.61 |    70.56 |  42.09 |      58.42 |
| H2           |          19.35 |             17.14 |           51.94 |               29.47 |     68.38 | 62.75 |    70.93 |  41.86 |      58.51 |
| H3           |          19.32 |             17.14 |           52.09 |               29.52 |     68.38 | 62.75 |    70.93 |  41.86 |      58.51 |
| T4+H1        |          19.26 |             17.08 |           51.77 |               29.37 |     68.48 | 63.27 |    71.04 |  41.83 |      58.71 |
| T4+H2        |          19.36 |             17.16 |           51.78 |               29.43 |     68.27 | 63.14 |    70.78 |  42.09 |      58.67 |
| T4+H3        |          19.31 |             17.1  |           52    |               29.47 |     68.46 | 63.27 |    71    |  41.94 |      58.74 |

## Paired effects and acceptance

Deltas are candidate minus same-seed training control in 60-minute balanced MAE (mg/dL). Acceptance preserves the Phase 3 checks against A0 and A1.

| experiment   | control   |   deployment_no_new_events delta |   known_inputs delta | known_inputs passes   | deployment_no_new_events passes   |
|:-------------|:----------|---------------------------------:|---------------------:|:----------------------|:----------------------------------|
| H1           | A1        |                            0.098 |                0.077 | 0/3                   | 0/3                               |
| H2           | A1        |                            0.13  |                0.092 | 0/3                   | 0/3                               |
| H3           | A1        |                            0.171 |                0.161 | 0/3                   | 0/3                               |
| T4+H1        | T4        |                            0.163 |                0.164 | 1/3                   | 1/3                               |
| T4+H2        | T4        |                            0.228 |                0.222 | 1/3                   | 1/3                               |
| T4+H3        | T4        |                            0.262 |                0.269 | 0/3                   | 0/3                               |

No combination lowered 60-minute balanced MAE versus T4 under known inputs.
Better than T4 by seed: T4+H1 1/3, T4+H2 0/3, T4+H3 0/3.
No combination lowered 60-minute balanced MAE versus T4 under deployment no new events.
Better than T4 by seed: T4+H1 1/3, T4+H2 0/3, T4+H3 0/3.

Every mining variant missed a guardrail on at least one seed or in one mode. Keep A0 in production.

T4 remains the preferred research configuration. Its mean balanced MAE was lower than every mining combination in both modes.

## Transition and excursion errors

60-minute transition MAE under known inputs (mg/dL).

| experiment   |   normal_to_high |   normal_to_low |   high_to_high |   low_to_low |   normal_to_normal |
|:-------------|-----------------:|----------------:|---------------:|-------------:|-------------------:|
| A0           |            47.69 |           22.25 |          29.28 |        16.85 |              14.95 |
| A1           |            46.25 |           21.96 |          26.67 |        16.87 |              15.03 |
| T4           |            45.82 |           21.85 |          26.71 |        16.76 |              15.03 |
| H1           |            46.16 |           22.17 |          27.02 |        16.88 |              15.11 |
| H2           |            46.33 |           22.02 |          27.6  |        16.82 |              15.06 |
| H3           |            46.66 |           22.11 |          27.42 |        16.63 |              15.05 |
| T4+H1        |            46.33 |           21.77 |          27.09 |        16.96 |              15    |
| T4+H2        |            46.34 |           22    |          27.02 |        16.89 |              15.06 |
| T4+H3        |            46.62 |           22.02 |          27.19 |        16.72 |              15.01 |

Rapid changes and post-event MAE at 60 minutes (mg/dL).

| experiment   |   rapid_recent_rise |   rapid_recent_fall |   rapid_future_rise |   rapid_future_fall |   post_meal |   post_bolus |
|:-------------|--------------------:|--------------------:|--------------------:|--------------------:|------------:|-------------:|
| A0           |               26.73 |               17.8  |               50.28 |               28.69 |       30.86 |        30.21 |
| A1           |               26.06 |               18.05 |               48.97 |               29.89 |       30.05 |        29.43 |
| T4           |               26.07 |               18.03 |               48.59 |               29.83 |       29.93 |        29.32 |
| H1           |               26.52 |               18.39 |               48.96 |               30.27 |       30.32 |        29.69 |
| H2           |               26.57 |               18.04 |               49.11 |               29.69 |       30.37 |        29.74 |
| H3           |               26.39 |               18.19 |               49.38 |               29.9  |       30.33 |        29.7  |
| T4+H1        |               26.06 |               17.94 |               49.09 |               29.74 |       30.06 |        29.43 |
| T4+H2        |               26.22 |               18.18 |               49.1  |               30.1  |       30.16 |        29.53 |
| T4+H3        |               26.2  |               18.16 |               49.34 |               30    |       30.22 |        29.59 |

60-minute transition MAE under deployment no new events (mg/dL).

| experiment   |   normal_to_high |   normal_to_low |   high_to_high |   low_to_low |   normal_to_normal |
|:-------------|-----------------:|----------------:|---------------:|-------------:|-------------------:|
| A0           |            57.89 |           22.05 |          29.32 |        15.97 |              16.65 |
| A1           |            56.46 |           21.75 |          26.71 |        16    |              16.72 |
| T4           |            56.09 |           21.64 |          26.75 |        15.88 |              16.71 |
| H1           |            56.48 |           21.96 |          27.06 |        16    |              16.79 |
| H2           |            56.67 |           21.81 |          27.65 |        15.93 |              16.77 |
| H3           |            56.9  |           21.9  |          27.46 |        15.75 |              16.75 |
| T4+H1        |            56.57 |           21.56 |          27.13 |        16.08 |              16.71 |
| T4+H2        |            56.61 |           21.79 |          27.06 |        16.01 |              16.77 |
| T4+H3        |            56.84 |           21.81 |          27.22 |        15.84 |              16.71 |

Rapid changes and post-event MAE at 60 minutes (mg/dL).

| experiment   |   rapid_recent_rise |   rapid_recent_fall |   rapid_future_rise |   rapid_future_fall |   post_meal |   post_bolus |
|:-------------|--------------------:|--------------------:|--------------------:|--------------------:|------------:|-------------:|
| A0           |               27.4  |               18.55 |               63.18 |               28.63 |       30.75 |        30.1  |
| A1           |               26.71 |               18.8  |               61.87 |               29.82 |       29.99 |        29.37 |
| T4           |               26.72 |               18.78 |               61.54 |               29.76 |       29.89 |        29.28 |
| H1           |               27.17 |               19.13 |               61.95 |               30.2  |       30.26 |        29.64 |
| H2           |               27.23 |               18.79 |               62.14 |               29.63 |       30.3  |        29.68 |
| H3           |               27.05 |               18.94 |               62.32 |               29.84 |       30.25 |        29.62 |
| T4+H1        |               26.72 |               18.7  |               62    |               29.67 |       29.99 |        29.38 |
| T4+H2        |               26.87 |               18.94 |               62.06 |               30.03 |       30.1  |        29.47 |
| T4+H3        |               26.85 |               18.91 |               62.26 |               29.93 |       30.14 |        29.51 |

## Which development windows stay hard?

Repeated means promoted in at least half a run's epochs. Patient counts and within-patient rates are in the persistence table.

Repeatedly promoted windows as a percentage of each true +60-minute range.

| experiment   |   low |   normal |   high |
|:-------------|------:|---------:|-------:|
| H1           | 16.37 |    18.36 |  48.51 |
| H2           | 16.53 |    18.34 |  48.24 |
| H3           | 20.12 |    20.04 |  19.9  |
| T4+H1        | 16.31 |    18.38 |  48.33 |
| T4+H2        | 16.38 |    18.35 |  48.19 |
| T4+H3        | 20.19 |    20.05 |  20    |

adult#009 contributed the most repeatedly promoted windows by count across variant totals (10.5% of repeated examples, 5.9% of development windows).

Repeatedly promoted windows by actual origin-to-60-minute slope (%).

| experiment   |   rise |   fall |   other |
|:-------------|-------:|-------:|--------:|
| H1           |  50.67 |  59.52 |   17.87 |
| H2           |  50.47 |  59.25 |   17.87 |
| H3           |  30.26 |  56.34 |   18.88 |
| T4+H1        |  50.61 |  59.52 |   17.87 |
| T4+H2        |  50.43 |  59.3  |   17.85 |
| T4+H3        |  30.42 |  56.45 |   18.9  |

## Extreme-outlier concentration

Extreme windows are the global top 1% by pre-epoch difficulty. The base-weight comparison uses the same predictions with the mining multiplier set to one. Shares concern the forecast objective alone.

| experiment   |   hard_share |   extreme_share |   extreme_base_share |   peak_extreme_share |
|:-------------|-------------:|----------------:|---------------------:|---------------------:|
| H1           |        67.01 |           10.39 |                 8.92 |                10.73 |
| H2           |        72.91 |           11.23 |                 8.84 |                11.66 |
| H3           |        69.96 |           11.55 |                 8.88 |                12    |
| T4+H1        |        67.03 |           10.42 |                 8.95 |                10.73 |
| T4+H2        |        72.89 |           11.28 |                 8.88 |                11.69 |
| T4+H3        |        70.01 |           11.57 |                 8.9  |                11.95 |

The top 1% accounted for at most 12.0% of a run's epoch forecast loss. The group never accounted for a majority of the objective.

The full promoted quintile accounted for 67.0–72.9% of forecast loss across variant means.

See [endpoint results](phase4/endpoint_mean_sd.csv) for recall, false alarms, missed readings and signed bias. [Diagnostic results](phase4/diagnostic_mean_sd.csv) include both input modes at 30, 60 and 120 minutes. [Per-patient results](phase4/per_patient_mean_sd.csv) and [mining persistence](phase4/mining_persistence_mean_sd.csv) include seed means and standard deviations. [Seed acceptance](phase4/acceptance_by_seed.csv) lists every guardrail.
