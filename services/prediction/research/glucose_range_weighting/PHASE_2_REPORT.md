# Phase 2 — balanced batch sampling and W1 verification

Exploratory GRU–Hovorka validation on the same dataset hash override as Phases 0 and 1. A0 is the frozen application model. The experiment uses the original validation split and excludes testing patients.

Development has 36,499 windows. Validation has 10,881 windows. Training labels are the actual +60-minute glucose range. Each balanced batch uses integer quotas, shuffled draws from each range, and another shuffled pass through a range when it is exhausted. S1 and S2 retain A1’s effective weights (1×, 1×, 2×). The W1 combinations retain (1.25×, 1×, 3×).

Each sampled run starts from A0 and matches its same-seed control’s total optimizer updates. S1 and S2 match A1. W1+S1 and W1+S2 match W1. Phase 1 early stopping produced different control budgets. Each sampled run applies the original validation-based checkpoint selection rule within its matched budget, so selected checkpoints can come from different epochs.

## Verification

| experiment   |   low |   normal |   high |
|:-------------|------:|---------:|-------:|
| A1           | 11    |    82.58 |   6.42 |
| W1           | 11    |    82.58 |   6.42 |
| S1           | 14.99 |    70.02 |  14.99 |
| S2           | 20.02 |    60.01 |  19.97 |
| W1+S1        | 14.99 |    70.02 |  14.99 |
| W1+S2        | 20.02 |    60.01 |  19.97 |

Percentages are averaged across seeds. See [the sampling audit](phase2/sampling_distribution.csv) for exact draw counts. Every batch matched its integer quotas during training.

| experiment   |   42 | 123   | 2026   |
|:-------------|-----:|:------|:-------|
| A0           |    0 |       |        |
| A1           |  198 | 252   | 216    |
| W1           |  252 | 180   | 216    |
| S1           |  198 | 252   | 216    |
| S2           |  198 | 252   | 216    |
| W1+S1        |  252 | 180   | 216    |
| W1+S2        |  252 | 180   | 216    |

A0 has one deterministic evaluation. Trained rows use seeds 42, 123, and 2026.

## Validation results

Threshold accuracy uses absolute error <22 mg/dL for actual low and normal targets, and <30 mg/dL for actual high targets. Balanced metrics average the three ranges equally. The deployment proxy retains scheduled basal and origin events and suppresses later boluses and meals.

### Known inputs

Overall MAE in mg/dL (mean ± sample SD across seeds).

| experiment   | 30           | 60           | 120          |
|:-------------|:-------------|:-------------|:-------------|
| A0           | 13.78        | 17.86        | 22.80        |
| A1           | 13.73 ± 0.05 | 17.85 ± 0.05 | 22.85 ± 0.05 |
| W1           | 13.81 ± 0.12 | 18.00 ± 0.19 | 23.14 ± 0.23 |
| S1           | 13.91 ± 0.09 | 18.26 ± 0.11 | 23.56 ± 0.12 |
| S2           | 14.09 ± 0.02 | 18.61 ± 0.03 | 24.12 ± 0.10 |
| W1+S1        | 14.11 ± 0.08 | 18.59 ± 0.11 | 24.03 ± 0.11 |
| W1+S2        | 14.32 ± 0.16 | 18.90 ± 0.32 | 24.41 ± 0.41 |

60-minute mean MAE (mg/dL) by target range.

| experiment   |   low_mae_mean |   normal_mae_mean |   high_mae_mean |   balanced_mae_mean |
|:-------------|---------------:|------------------:|----------------:|--------------------:|
| A0           |          19.99 |             15.37 |           44.73 |               26.7  |
| A1           |          19.82 |             15.51 |           43.09 |               26.14 |
| W1           |          19.8  |             15.74 |           42.41 |               25.98 |
| S1           |          19.78 |             16.06 |           42.13 |               25.99 |
| S2           |          19.59 |             16.48 |           41.86 |               25.98 |
| W1+S1        |          19.93 |             16.44 |           41.9  |               26.09 |
| W1+S2        |          19.51 |             16.81 |           41.81 |               26.05 |

60-minute mean threshold accuracy (%) by target range.

| experiment   |   low |   normal |   high |   balanced |
|:-------------|------:|---------:|-------:|-----------:|
| A0           | 62.35 |    75.15 |  46.55 |      61.35 |
| A1           | 62.22 |    74.65 |  47.11 |      61.33 |
| W1           | 62.48 |    73.99 |  47.68 |      61.38 |
| S1           | 63.27 |    73.19 |  47.94 |      61.47 |
| S2           | 64.18 |    72.16 |  48.13 |      61.49 |
| W1+S1        | 64.05 |    72.13 |  48.09 |      61.43 |
| W1+S2        | 63.79 |    70.86 |  48.58 |      61.08 |

### Deployment no new events

Overall MAE in mg/dL (mean ± sample SD across seeds).

| experiment   | 30           | 60           | 120          |
|:-------------|:-------------|:-------------|:-------------|
| A0           | 13.84        | 19.97        | 29.21        |
| A1           | 13.78 ± 0.04 | 19.96 ± 0.04 | 29.32 ± 0.25 |
| W1           | 13.84 ± 0.12 | 20.13 ± 0.19 | 29.53 ± 0.19 |
| S1           | 13.95 ± 0.09 | 20.44 ± 0.09 | 30.07 ± 0.15 |
| S2           | 14.13 ± 0.01 | 20.82 ± 0.03 | 30.55 ± 0.19 |
| W1+S1        | 14.14 ± 0.07 | 20.77 ± 0.08 | 30.35 ± 0.24 |
| W1+S2        | 14.36 ± 0.15 | 21.09 ± 0.29 | 30.57 ± 0.19 |

60-minute mean MAE (mg/dL) by target range.

| experiment   |   low_mae_mean |   normal_mae_mean |   high_mae_mean |   balanced_mae_mean |
|:-------------|---------------:|------------------:|----------------:|--------------------:|
| A0           |          19.5  |             16.97 |           53.23 |               29.9  |
| A1           |          19.33 |             17.1  |           51.6  |               29.35 |
| W1           |          19.3  |             17.34 |           51.18 |               29.27 |
| S1           |          19.28 |             17.7  |           51    |               29.33 |
| S2           |          19.08 |             18.13 |           50.96 |               29.39 |
| W1+S1        |          19.42 |             18.07 |           51.03 |               29.51 |
| W1+S2        |          19    |             18.43 |           50.98 |               29.47 |

60-minute mean threshold accuracy (%) by target range.

| experiment   |   low |   normal |   high |   balanced |
|:-------------|------:|---------:|-------:|-----------:|
| A0           | 63.14 |    71.5  |  41.45 |      58.69 |
| A1           | 63.01 |    71.02 |  41.98 |      58.67 |
| W1           | 63.27 |    70.3  |  42.28 |      58.61 |
| S1           | 64.05 |    69.48 |  42.36 |      58.63 |
| S2           | 64.97 |    68.41 |  42.13 |      58.5  |
| W1+S1        | 64.84 |    68.45 |  42.2  |      58.5  |
| W1+S2        | 64.58 |    67.19 |  42.43 |      58.07 |

## Paired effects at 60 minutes

Deltas are candidate minus same-seed control. Negative MAE is an improvement. Accuracy and recall deltas are expressed in percentage points.

| experiment   | reference   |   balanced_mae_mean |   balanced_mae_std |   normal_mae_mean |   balanced_threshold_accuracy_mean |   low_recall_mean |   high_recall_mean |   false_high_count_mean |
|:-------------|:------------|--------------------:|-------------------:|------------------:|-----------------------------------:|------------------:|-------------------:|------------------------:|
| W1           | A1          |               -0.16 |               0.08 |              0.23 |                               0.05 |              0.39 |               3.13 |                   72    |
| S1           | A1          |               -0.15 |               0.15 |              0.55 |                               0.14 |              0.78 |               4.45 |                  114.67 |
| S2           | A1          |               -0.16 |               0.05 |              0.97 |                               0.16 |              1.83 |               8.42 |                  202.33 |
| W1+S1        | W1          |                0.11 |               0.03 |              0.7  |                               0.04 |              1.31 |               5.25 |                  115.67 |
| W1+S2        | W1          |                0.06 |               0.03 |              1.07 |                              -0.31 |              0.78 |               5.55 |                  146.67 |

## Acceptance and recommendation

**S2** has the lowest mean known-input 60-minute balanced MAE (25.978 mg/dL), 0.006 mg/dL below W1. **W1** leads the deployment proxy on the same metric (29.274 mg/dL).

Phase 1 guardrails passed by seed under known inputs: W1 1/3, S1 0/3, S2 0/3, W1+S1 0/3, W1+S2 0/3.

See [the seed-level acceptance checks](phase2/acceptance_by_seed.csv) for individual failures. The deployment columns apply the same thresholds as a supplementary check.

- W1 missed normal mae guard (1/3), overall mae guard (1/3), high fpr guard (2/3), mae 120 guard (2/3).
- S1 missed balanced mae vs a1 (1/3), normal mae guard (3/3), overall mae guard (3/3), high fpr guard (3/3), mae 120 guard (3/3), trajectory guard (2/3).
- S2 missed normal mae guard (3/3), overall mae guard (3/3), high fpr guard (3/3), mae 30 guard (3/3), mae 120 guard (3/3), trajectory guard (3/3).
- W1+S1 missed balanced mae vs a1 (1/3), normal mae guard (3/3), overall mae guard (3/3), high fpr guard (3/3), mae 30 guard (2/3), mae 120 guard (3/3), trajectory guard (3/3).
- W1+S2 missed normal mae guard (3/3), overall mae guard (3/3), high fpr guard (3/3), mae 30 guard (3/3), mae 120 guard (3/3), trajectory guard (3/3).

W1 versus A1 changed balanced MAE by -0.16 ± 0.08 mg/dL across the three paired seeds.

Neither sampled W1 variant lowered mean 60-minute balanced MAE relative to W1. The changes in 60-minute normal MAE were +1.07 mg/dL for W1+S2 and +0.70 mg/dL for W1+S1.

W1+S2 had lower overall 60-minute MAE than W1 for 1 of 6 validation patients after averaging the paired seeds.

Keep A0 in production. Every candidate missed at least one known-input guardrail on at least one seed.

See the full [endpoint means and standard deviations](phase2/endpoint_mean_sd.csv) and [seed-level endpoints](phase2/endpoint_by_seed.csv). They include low, normal and high threshold accuracy, event recall, false and missed readings, and signed bias for both input modes at 30, 60 and 120 minutes. [Patient-level means](phase2/per_patient_mean_sd.csv) preserve patient-level changes. Balanced patient metrics require all three observed ranges.
