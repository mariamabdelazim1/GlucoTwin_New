# Phase 5 — preprocessing information loss

**P3** leads P1–P5 with known inputs at 60 minutes (25.100 mg/dL balanced MAE). **P3** leads the new variants in the deployment proxy (28.281 mg/dL).

## Audit and controls

Across 3,503,904 completed development history-window bins, 15.8% spanned at least 10 mg/dL. Averaging reduced the represented within-bin peak by 2.89 mg/dL on average. 35,383 bins contained multiple positive bolus rows. Basal rate varied within 0 completed bins. The bin totals are recoverable using elapsed duration, while exact event placement and glucose shape are discarded. History overlap means a raw bin can appear in multiple windows.

The archived recent_raw code path overlaps P1 tokenization. No matching T4 experiment was found for reuse. The [preprocessing audit](phase5_protocol.md) documents the original units, duration-weighted readout, and causal features.

P4 and P5 exactly reproduced A0's inferred physiological parameters and both forecast trajectories on the 32-window development parity sample at initialization. Only the added features received newly fitted development normalization. All 15 runs matched the same-seed T4 update budgets and used the frozen T4 objective. Testing patients were excluded. The existing exploratory dataset hash override was retained.

Threshold accuracy uses strict absolute error below 22 mg/dL for low and normal targets and below 30 mg/dL for high targets.

## Accuracy at 30, 60 and 120 minutes

### Known inputs

Overall MAE in mg/dL (mean ± sample SD across seeds). A0 is one evaluation.

| experiment   | 30           | 60           | 120          |
|:-------------|:-------------|:-------------|:-------------|
| A0           | 13.78        | 17.86        | 22.80        |
| A1           | 13.73 ± 0.05 | 17.85 ± 0.05 | 22.85 ± 0.05 |
| T4           | 13.71 ± 0.10 | 17.81 ± 0.13 | 22.69 ± 0.16 |
| P1           | 13.81 ± 0.06 | 17.97 ± 0.09 | 23.17 ± 0.08 |
| P2           | 13.60 ± 0.07 | 17.30 ± 0.17 | 21.70 ± 0.26 |
| P3           | 13.54 ± 0.06 | 17.13 ± 0.11 | 21.28 ± 0.21 |
| P4           | 13.82 ± 0.05 | 17.91 ± 0.10 | 22.73 ± 0.19 |
| P5           | 13.80 ± 0.02 | 17.85 ± 0.05 | 22.66 ± 0.15 |

Mean 60-minute MAE in mg/dL and threshold accuracy (%) under the original strict thresholds.

| experiment   |   low_mae_mean |   normal_mae_mean |   high_mae_mean |   balanced_mae_mean |   overall |   low |   normal |   high |   balanced |
|:-------------|---------------:|------------------:|----------------:|--------------------:|----------:|------:|---------:|-------:|-----------:|
| A0           |          19.99 |             15.37 |           44.73 |               26.7  |     72.53 | 62.35 |    75.15 |  46.55 |      61.35 |
| A1           |          19.82 |             15.51 |           43.09 |               26.14 |     72.13 | 62.22 |    74.65 |  47.11 |      61.33 |
| T4           |          19.71 |             15.5  |           42.75 |               25.99 |     72.1  | 62.35 |    74.6  |  47.26 |      61.41 |
| P1           |          21.77 |             15.77 |           41.23 |               26.26 |     71.48 | 55.69 |    73.95 |  48.77 |      59.47 |
| P2           |          21.94 |             14.93 |           42.05 |               26.31 |     73.73 | 58.56 |    76.53 |  47.23 |      60.77 |
| P3           |          22.71 |             15.15 |           37.45 |               25.1  |     73.66 | 54.64 |    76.11 |  52.1  |      60.95 |
| P4           |          20.32 |             15.57 |           43    |               26.3  |     71.77 | 61.05 |    74.26 |  47.41 |      60.9  |
| P5           |          20    |             15.42 |           44.05 |               26.49 |     72.22 | 61.83 |    74.82 |  46.51 |      61.05 |

### Deployment no new events

Overall MAE in mg/dL (mean ± sample SD across seeds). A0 is one evaluation.

| experiment   | 30           | 60           | 120          |
|:-------------|:-------------|:-------------|:-------------|
| A0           | 13.84        | 19.97        | 29.21        |
| A1           | 13.78 ± 0.04 | 19.96 ± 0.04 | 29.32 ± 0.25 |
| T4           | 13.75 ± 0.10 | 19.92 ± 0.11 | 29.14 ± 0.02 |
| P1           | 13.85 ± 0.06 | 20.07 ± 0.09 | 29.75 ± 0.09 |
| P2           | 13.62 ± 0.07 | 19.23 ± 0.15 | 27.66 ± 0.16 |
| P3           | 13.55 ± 0.06 | 19.10 ± 0.11 | 27.28 ± 0.21 |
| P4           | 13.86 ± 0.05 | 19.99 ± 0.11 | 29.03 ± 0.19 |
| P5           | 13.83 ± 0.02 | 19.93 ± 0.07 | 28.93 ± 0.20 |

Mean 60-minute MAE in mg/dL and threshold accuracy (%) under the original strict thresholds.

| experiment   |   low_mae_mean |   normal_mae_mean |   high_mae_mean |   balanced_mae_mean |   overall |   low |   normal |   high |   balanced |
|:-------------|---------------:|------------------:|----------------:|--------------------:|----------:|------:|---------:|-------:|-----------:|
| A0           |          19.5  |             16.97 |           53.23 |               29.9  |     68.86 | 63.14 |    71.5  |  41.45 |      58.69 |
| A1           |          19.33 |             17.1  |           51.6  |               29.35 |     68.47 | 63.01 |    71.02 |  41.98 |      58.67 |
| T4           |          19.22 |             17.09 |           51.31 |               29.21 |     68.43 | 63.14 |    70.96 |  42.09 |      58.73 |
| P1           |          21.3  |             17.36 |           49.6  |               29.42 |     67.79 | 56.08 |    70.29 |  43.56 |      56.64 |
| P2           |          21.47 |             16.37 |           50.07 |               29.31 |     70.26 | 58.95 |    73.12 |  41.94 |      58    |
| P3           |          22.18 |             16.58 |           46.08 |               28.28 |     70.05 | 55.03 |    72.6  |  46.36 |      58    |
| P4           |          19.82 |             17.13 |           51.52 |               29.49 |     68.23 | 61.83 |    70.75 |  42.2  |      58.26 |
| P5           |          19.51 |             16.98 |           52.61 |               29.7  |     68.64 | 62.88 |    71.27 |  41.22 |      58.46 |

## Matched effects and consistency

60-minute balanced MAE deltas are candidate minus reference in mg/dL. Acceptance uses the original Phase 3/4 guardrails against A0 and A1.

| experiment   |   known Δ vs A0 |   deployment Δ vs A0 |   known Δ vs T4 |   deployment Δ vs T4 | Known passes   | Deployment passes   |
|:-------------|----------------:|---------------------:|----------------:|---------------------:|:---------------|:--------------------|
| P1           |          -0.44  |               -0.48  |           0.266 |                0.214 | 0/3            | 0/3                 |
| P2           |          -0.387 |               -0.595 |           0.319 |                0.1   | 0/3            | 0/3                 |
| P3           |          -1.596 |               -1.621 |          -0.89  |               -0.926 | 0/3            | 0/3                 |
| P4           |          -0.4   |               -0.41  |           0.307 |                0.284 | 0/3            | 0/3                 |
| P5           |          -0.204 |               -0.2   |           0.502 |                0.494 | 0/3            | 0/3                 |

Known-input 60-minute wins versus T4. Patient wins use each patient's seed-mean paired error. A balanced MAE comparison requires all three ranges. The last column counts pooled balanced-MAE seed wins.

| experiment   | balanced_mae   | high_mae   | low_mae   | mae   | normal_mae   | pooled balanced seeds   |
|:-------------|:---------------|:-----------|:----------|:------|:-------------|:------------------------|
| P1           | 1/4            | 3/6        | 1/4       | 3/6   | 3/6          | 0/3                     |
| P2           | 1/4            | 4/6        | 0/4       | 5/6   | 5/6          | 1/3                     |
| P3           | 3/4            | 4/6        | 1/4       | 5/6   | 5/6          | 3/3                     |
| P4           | 1/4            | 3/6        | 1/4       | 2/6   | 2/6          | 0/3                     |
| P5           | 2/4            | 3/6        | 1/4       | 3/6   | 4/6          | 0/3                     |

## Transition and excursion errors

60-minute transition MAE under known inputs (mg/dL).

| experiment   |   normal_to_high |   normal_to_low |   high_to_high |   low_to_low |   normal_to_normal |
|:-------------|-----------------:|----------------:|---------------:|-------------:|-------------------:|
| A0           |            47.69 |           22.25 |          29.28 |        16.85 |              14.95 |
| A1           |            46.25 |           21.96 |          26.67 |        16.87 |              15.03 |
| T4           |            45.82 |           21.85 |          26.71 |        16.76 |              15.03 |
| P1           |            44.91 |           24.85 |          22.74 |        17.52 |              15.15 |
| P2           |            45.09 |           23.89 |          25.96 |        19.25 |              14.35 |
| P3           |            40.98 |           26.23 |          19.87 |        17.82 |              14.34 |
| P4           |            46.14 |           22.84 |          26.74 |        16.84 |              15.09 |
| P5           |            46.63 |           22.12 |          30.1  |        17.06 |              15.01 |

Rapid changes and post-event MAE at 60 minutes (mg/dL).

| experiment   |   rapid_recent_rise |   rapid_recent_fall |   rapid_future_rise |   rapid_future_fall |   post_meal |   post_bolus |
|:-------------|--------------------:|--------------------:|--------------------:|--------------------:|------------:|-------------:|
| A0           |               26.73 |               17.8  |               50.28 |               28.69 |       30.86 |        30.21 |
| A1           |               26.06 |               18.05 |               48.97 |               29.89 |       30.05 |        29.43 |
| T4           |               26.07 |               18.03 |               48.59 |               29.83 |       29.93 |        29.32 |
| P1           |               24.72 |               19.01 |               47.44 |               33.09 |       29.09 |        28.59 |
| P2           |               24.45 |               18.85 |               47.64 |               32.81 |       29.16 |        28.6  |
| P3           |               22.82 |               21.03 |               43.42 |               37.73 |       27.28 |        26.76 |
| P4           |               26.11 |               18.52 |               48.76 |               30.12 |       30.11 |        29.47 |
| P5           |               26.91 |               17.88 |               49.23 |               28.68 |       30.35 |        29.73 |

60-minute transition MAE under deployment no new events (mg/dL).

| experiment   |   normal_to_high |   normal_to_low |   high_to_high |   low_to_low |   normal_to_normal |
|:-------------|-----------------:|----------------:|---------------:|-------------:|-------------------:|
| A0           |            57.89 |           22.05 |          29.32 |        15.97 |              16.65 |
| A1           |            56.46 |           21.75 |          26.71 |        16    |              16.72 |
| T4           |            56.09 |           21.64 |          26.75 |        15.88 |              16.71 |
| P1           |            55    |           24.64 |          22.73 |        16.68 |              16.84 |
| P2           |            54.75 |           23.69 |          25.94 |        18.4  |              15.88 |
| P3           |            51.35 |           26.02 |          19.8  |        16.88 |              15.85 |
| P4           |            56.37 |           22.63 |          26.78 |        15.95 |              16.74 |
| P5           |            56.89 |           21.91 |          30.16 |        16.18 |              16.67 |

Rapid changes and post-event MAE at 60 minutes (mg/dL).

| experiment   |   rapid_recent_rise |   rapid_recent_fall |   rapid_future_rise |   rapid_future_fall |   post_meal |   post_bolus |
|:-------------|--------------------:|--------------------:|--------------------:|--------------------:|------------:|-------------:|
| A0           |               27.4  |               18.55 |               63.18 |               28.63 |       30.75 |        30.1  |
| A1           |               26.71 |               18.8  |               61.87 |               29.82 |       29.99 |        29.37 |
| T4           |               26.72 |               18.78 |               61.54 |               29.76 |       29.89 |        29.28 |
| P1           |               25.35 |               19.76 |               60.05 |               32.98 |       29.04 |        28.54 |
| P2           |               25.01 |               19.51 |               59.73 |               32.71 |       29.07 |        28.52 |
| P3           |               23.39 |               21.64 |               56.54 |               37.61 |       27.27 |        26.76 |
| P4           |               26.75 |               19.25 |               61.68 |               30.05 |       30.04 |        29.4  |
| P5           |               27.56 |               18.61 |               62.19 |               28.62 |       30.27 |        29.65 |

## Cost

Training wall time sums completed epochs, including validation. Two full-resolution workers were resumed at epoch boundaries after reducing concurrency. Discarded partial epochs are excluded. Controls use archived timings and worker contention varies across runs. Inference is separately timed on a one-thread CPU, after warmup. Forecast times are milliseconds per batch for the history encoder and 120-minute simulation together.

| experiment   |   tokens |   encoder_parameters | wall_seconds_mean   | wall_seconds_std   | seconds_per_update_mean   |   forecast_batch_1_ms |   forecast_batch_128_ms |
|:-------------|---------:|---------------------:|:--------------------|:-------------------|:--------------------------|----------------------:|------------------------:|
| A0           |       97 |                47111 |                     |                    |                           |                  8.77 |                   20.39 |
| A1           |       97 |                47111 | 171.53              | 16.64              | 0.78                      |                  9    |                   20.39 |
| T4           |       97 |                47111 | 212.43              | 13.56              | 0.97                      |                  9.01 |                   20.27 |
| P1           |      105 |                47111 | 488.91              | 109.10             | 2.19                      |                  9.12 |                   21.31 |
| P2           |      121 |                47111 | 419.25              | 32.10              | 1.92                      |                  9.37 |                   23.2  |
| P3           |      289 |                47111 | 839.38              | 175.50             | 3.82                      |                 11.15 |                   43.47 |
| P4           |       97 |                47687 | 304.71              | 48.53              | 1.37                      |                  9.22 |                   20.49 |
| P5           |       97 |                47879 | 284.34              | 5.15               | 1.29                      |                  9.08 |                   21.13 |

## Interpretation

P3's known-input balanced MAE changed by -0.890 mg/dL versus T4, with improvements in 3/3 seeds. Its overall MAE improved for 5/6 patients. P3's deployment balanced MAE changed by -0.926 mg/dL versus T4, with improvements in 3/3 seeds. Its overall MAE improved for 5/6 patients. The audit confirms information loss. The same-layout feature extensions did not establish a mean balanced-MAE benefit in both modes. P3 improved mean balanced MAE in both modes. Raw resolution changes event timing, recurrent steps and the history readout together, so this comparison measures their joint effect. P3 missed the low-range accuracy guard in 6/6 seed and mode checks and the low-recall guard in 6/6. Every variant missed at least one guardrail across seeds or modes. Keep A0 in production.

See [endpoint results](phase5/endpoint_mean_sd.csv) for range accuracy, recall, false alarms, misses and bias. [Diagnostic results](phase5/diagnostic_mean_sd.csv) include both modes at 30, 60 and 120 minutes. [Paired patient results](phase5/paired_patient_deltas_mean_sd.csv), [inference timings](phase5/inference_cost.csv) and [acceptance checks](phase5/acceptance_by_seed.csv) give the detailed comparisons.
