# Phase 6 — physiological model limitations

On 277 matched validation windows, R3's mean 120-minute trajectory MAE was **24.86 mg/dL**. Retrospective parameter fitting reduced it to **5.18** within the original bounds and **5.14** with expanded bounds. The fitted runs use future CGM and recorded future inputs.

## Matched forecast references

All forecast comparisons use the six audited validation patients and 10,881 windows. A0 is one frozen result. T4, P3 and R3 use seed-mean metrics from the three existing checkpoints. Testing patients were excluded. The original exploratory dataset hash override and strict accuracy thresholds of <22 mg/dL for low/normal and <30 mg/dL for high glucose were retained.

### Known inputs

MAE in mg/dL and 60-minute accuracy and recall in percent.

| experiment   |   MAE 30 |   MAE 60 |   MAE 120 |   Low MAE 60 |   Normal MAE 60 |   High MAE 60 |   Balanced MAE 60 |   Accuracy 60 |   Low recall 60 |   High recall 60 |
|:-------------|---------:|---------:|----------:|-------------:|----------------:|--------------:|------------------:|--------------:|----------------:|-----------------:|
| A0           |   13.785 |   17.86  |    22.8   |       19.987 |          15.369 |        44.733 |            26.696 |        72.53  |          25.098 |           39.524 |
| T4           |   13.713 |   17.813 |    22.688 |       19.715 |          15.503 |        42.751 |            25.99  |        72.095 |          27.059 |           46.735 |
| P3           |   13.539 |   17.134 |    21.282 |       22.705 |          15.147 |        37.449 |            25.1   |        73.661 |          21.176 |           52.85  |
| R3           |   13.53  |   17.155 |    21.504 |       21.822 |          15.171 |        37.696 |            24.896 |        73.48  |          24.967 |           51.906 |

### Deployment proxy

MAE in mg/dL and 60-minute accuracy and recall in percent.

| experiment   |   MAE 30 |   MAE 60 |   MAE 120 |   Low MAE 60 |   Normal MAE 60 |   High MAE 60 |   Balanced MAE 60 |   Accuracy 60 |   Low recall 60 |   High recall 60 |
|:-------------|---------:|---------:|----------:|-------------:|----------------:|--------------:|------------------:|--------------:|----------------:|-----------------:|
| A0           |   13.835 |   19.974 |    29.207 |       19.498 |          16.972 |        53.233 |            29.901 |        68.863 |          25.49  |           37.373 |
| T4           |   13.753 |   19.92  |    29.144 |       19.221 |          17.093 |        51.306 |            29.207 |        68.431 |          27.451 |           44.13  |
| P3           |   13.548 |   19.105 |    27.285 |       22.184 |          16.58  |        46.078 |            28.281 |        70.055 |          22.222 |           50.245 |
| R3           |   13.555 |   19.167 |    27.686 |       21.299 |          16.645 |        46.377 |            28.107 |        69.843 |          26.275 |           49.377 |

## Parameter estimates

R3 known-input 60-minute estimates below show seed-mean distribution summaries. Near a bound means within 5% of the log interval. The full tables include A0, T4 and P3, both forecast modes, ranges, transitions and individual patients. Correlations compare log parameters with absolute or signed error within each group. They summarize associations between fitted outputs and errors.

| parameter   |   Lower |   Upper |        Mean |          SD |         P05 |       Median |          P95 |   Near lower (%) |   Near upper (%) |
|:------------|--------:|--------:|------------:|------------:|------------:|-------------:|-------------:|-----------------:|-----------------:|
| si1         |  0.0002 |   0.02  |   0.0032652 |  0.00078547 |  0.0022213  |   0.0029999  |   0.0045619  |                0 |                0 |
| si2         |  5e-05  |   0.005 |   0.0002328 |  0.00013171 |  0.00011111 |   0.00017422 |   0.00046951 |                0 |                0 |
| si3         |  0.001  |   0.1   |   0.023299  |  0.0087928  |  0.0123     |   0.020457   |   0.038189   |                0 |                0 |
| tmax_i      | 15      | 180     | 107.39      | 17.957      | 77.718      | 112.49       | 132          |                0 |                0 |
| tmax_g      | 10      | 180     |  68.322     |  9.1719     | 53.306      |  68.471      |  82.973      |                0 |                0 |
| egp0        |  0.002  |   0.05  |   0.006951  |  0.0017638  |  0.0052595  |   0.0063985  |   0.0089472  |                0 |                0 |
| f01         |  0.001  |   0.03  |   0.005404  |  0.0017141  |  0.0032921  |   0.004805   |   0.0087974  |                0 |                0 |

The maximum observed near-bound rate across the references was **0.00%**. R3 mean gastric timing was 60.2 minutes in low cases, 69.1 minutes in normal cases and 62.0 minutes in high cases. Mean insulin timing by patient ranged from 55.7 to 126.9 minutes.

## Retrospective oracle

Each patient’s windows were stratified by actual +60-minute range and rise/fall category. The table describes that deliberately enriched sample without population reweighting. Every comparator uses the same windows and recorded controls. Fits optimize trajectory squared error over all 24 targets while recomputing Q1-aligned physiological initialization for each trial. The winning fitted trajectories were replayed through the native simulator.

| experiment   |   MAE 30 |   MAE 60 |   MAE 120 |   Low MAE 60 |   Normal MAE 60 |   High MAE 60 |   Balanced MAE 60 |   Accuracy 60 |   Low recall 60 |   High recall 60 |
|:-------------|---------:|---------:|----------:|-------------:|----------------:|--------------:|------------------:|--------------:|----------------:|-----------------:|
| A0           |   20.689 |   29.022 |    31.906 |       30.939 |          27.558 |        30.351 |            29.616 |        49.819 |           7.692 |           42.857 |
| T4           |   20.205 |   28.79  |    31.574 |       30.452 |          27.865 |        29.45  |            29.256 |        50.782 |          10.256 |           46.939 |
| P3           |   20.273 |   28.919 |    32.753 |       34.225 |          28.17  |        27.877 |            30.091 |        47.292 |           7.692 |           47.619 |
| O1_R3        |   20.351 |   29.151 |    32.779 |       33.621 |          28.581 |        28.187 |            30.13  |        46.33  |           7.692 |           44.558 |
| O2           |    4.734 |    5.953 |     6.124 |        6.123 |           5.392 |         6.688 |             6.068 |        98.917 |          64.103 |           76.531 |
| O3           |    4.703 |    5.893 |     6.084 |        5.944 |           5.358 |         6.638 |             5.98  |        98.917 |          64.103 |           76.531 |

Curve-fit errors by the actual +60-minute range, including the full two-hour trajectory for each case.

| experiment   | range_60m   |   windows |   trajectory_mae |   trajectory_rmse |   p90_window_mae |   fraction_window_mae_at_most_10 |
|:-------------|:------------|----------:|-----------------:|------------------:|-----------------:|---------------------------------:|
| O1_R3        | all         |       277 |           24.863 |            33.081 |           44.516 |                            0.09  |
| O1_R3        | high        |        98 |           25.377 |            33.637 |           41.801 |                            0.024 |
| O1_R3        | low         |        39 |           26.941 |            35.361 |           54.003 |                            0.128 |
| O1_R3        | normal      |       140 |           23.924 |            32.014 |           44.354 |                            0.126 |
| O2           | all         |       277 |            5.176 |             7.259 |            9.346 |                            0.924 |
| O2           | high        |        98 |            5.623 |             7.997 |            9.966 |                            0.898 |
| O2           | low         |        39 |            5.201 |             6.946 |            9.446 |                            0.923 |
| O2           | normal      |       140 |            4.856 |             6.787 |            8.206 |                            0.943 |
| O3           | all         |       277 |            5.135 |             7.198 |            9.226 |                            0.931 |
| O3           | high        |        98 |            5.583 |             7.919 |            9.907 |                            0.908 |
| O3           | low         |        39 |            5.125 |             6.848 |            9.422 |                            0.923 |
| O3           | normal      |       140 |            4.824 |             6.749 |            8.185 |                            0.95  |

The original-bounds fitted paths have 60-minute low/high recalls of 64.1% and 76.5%. Two-hour window MAE was at most 10 mg/dL for 92.3% of the 39 +60-minute low cases and 89.8% of the 98 high cases. At a forecast boundary the native endogenous-production term became negative in 113 O2 windows and 116 O3 windows. These are mathematical fits and the sign reversal limits their physiological interpretation.

Optima were checked with independent starts and a tighter restart from the best solution. Attempt agreement includes the verification restart. Some starts reached their evaluation budget. The remaining error reduction at verification measures sensitivity to a tighter local solve.

| experiment   |   solver_starts |   solver_converged_starts |   windows_final_restart_converged |   windows_two_attempts_within_0_1_rmse |   verification_p95_rmse_reduction |   verification_max_rmse_reduction |
|:-------------|----------------:|--------------------------:|----------------------------------:|---------------------------------------:|----------------------------------:|----------------------------------:|
| O2           |            1662 |                       783 |                               178 |                                    277 |                           0.00624 |                           0.06443 |
| O3           |            1939 |                       946 |                               190 |                                    277 |                           0.00028 |                           0.00648 |

## Individual bound restrictions

Each one-at-a-time (OAT) fit widens just one original bound pair and refits all seven parameters, retaining O2 as a feasible start. Negative RMSE deltas indicate better trajectory fit. The expanded oracle is a positive, modest stress test around the current numerical limits. Its bounds are experimental search intervals. [Hovorka model reference](https://pubmed.ncbi.nlm.nih.gov/15382830/)

| parameter   |   fraction_outside_original |   OAT delta trajectory RMSE |
|:------------|----------------------------:|----------------------------:|
| si1         |                      0.4332 |                     -0.0106 |
| si2         |                      0.6426 |                     -0.0133 |
| si3         |                      0.4513 |                     -0.0143 |
| tmax_i      |                      0.2924 |                     -0.016  |
| tmax_g      |                      0.0505 |                     -0.0051 |
| egp0        |                      0.6354 |                     -0.0212 |
| f01         |                      0.444  |                     -0.0116 |

## Isolated forecast sensitivity

The original export and generation audit matched 262,998 validation rows from simglucose 0.2.11. Recorded virtual body masses span 35.21–81.63 kg. Partial ineligible rows excluded from the weight join: 1.

Entries are 60-minute MAE changes in mg/dL relative to the same R3 seed, averaged across seeds. Negative values indicate improvement. Condition columns use known inputs. Recorded future consumption uses retrospective event records and has no deployment row.

| experiment                     |   Known inputs | Deployment proxy   | post meal   | rapid future rise   | post bolus   | rapid future fall   | normal to low   | normal to high   |
|:-------------------------------|---------------:|:-------------------|:------------|:--------------------|:-------------|:--------------------|:----------------|:-----------------|
| S1_recorded_weight             |          0.854 | 1.468              | —           | —                   | —            | —                   | —               | —                |
| S2_consumed_history            |          1.364 | 1.334              | 10.029      | 10.606              | —            | —                   | —               | —                |
| S2_delay_meal                  |          0.211 | 0.037              | 0.509       | 2.498               | —            | —                   | —               | —                |
| S2_recorded_future_consumption |          0.568 | —                  | 3.657       | 3.897               | —            | —                   | —               | —                |
| S2_tmax_g_0.8x                 |         -0.144 | 0.018              | 1.221       | -9.125              | —            | —                   | —               | —                |
| S2_tmax_g_1.2x                 |          1.339 | 0.913              | 6.454       | 12.336              | —            | —                   | —               | —                |
| S3_si1_0.8x                    |          1.551 | 1.504              | —           | —                   | -0.138       | 9.685               | —               | —                |
| S3_si1_1.2x                    |         -0.291 | -0.307             | —           | —                   | 2.384        | -7.05               | —               | —                |
| S3_si2_0.8x                    |          1.052 | 0.954              | —           | —                   | -0.185       | 7.975               | —               | —                |
| S3_si2_1.2x                    |         -0.47  | -0.384             | —           | —                   | 0.503        | -6.818              | —               | —                |
| S3_si3_0.8x                    |          0.479 | 0.382              | —           | —                   | -0.524       | 3.938               | —               | —                |
| S3_si3_1.2x                    |         -0.236 | -0.148             | —           | —                   | 0.782        | -3.815              | —               | —                |
| S3_tmax_i_0.8x                 |         -0.227 | -0.336             | —           | —                   | 2.46         | -5.176              | —               | —                |
| S3_tmax_i_1.2x                 |          1.228 | 1.264              | —           | —                   | -0.411       | 7.827               | —               | —                |
| S4_none                        |         21.489 | 20.093             | —           | —                   | —            | —                   | 69.307          | 2.931            |
| S4_origin_only                 |          4.578 | 4.066              | —           | —                   | —            | —                   | 28.188          | -1.811           |
| S4_partial                     |          0.727 | 0.703              | —           | —                   | —            | —                   | 3.664           | 0.536            |

Initialization checks show the mean absolute Q1-origin error converted to mg/dL and the largest count of invalid glucose paths across one seed and mode. Those rows retain the raw simulator outputs for diagnosis.

| experiment     |   mean_origin_error |   max_nonpositive_windows |
|:---------------|--------------------:|--------------------------:|
| S4_none        |              44.727 |                         0 |
| S4_origin_only |               0     |                         0 |
| S4_partial     |               3.81  |                         0 |

## Findings and next experiment

1. **Simulator capacity.** The bounded simulator reproduced many sampled high and low trajectories under retrospective fitting. Its residual two-hour trajectory MAE was 5.18 mg/dL. The curve-fit table shows the error tail and outcome-specific coverage.
2. **Parameter estimation.** Flexible per-window parameters recovered 19.69 mg/dL (79.2%) of R3's sampled trajectory MAE. That is fitting headroom. The fitted parameters can also absorb input error, initialization error and simulator mismatch, so the gap cannot identify a causal GRU share.
3. **Bounds.** Widening all bounds recovered a further 0.04 mg/dL. The OAT table identifies which single relaxations open a fitting direction. Bound hits in an oracle are distinct from saturation in a GRU forecast.
4. **Weight.** Recorded mass changed pooled 60-minute MAE by +0.85 mg/dL with known inputs and +1.47 mg/dL in deployment. Balanced MAE changed by -2.26 and -1.04 mg/dL, respectively. The one-factor substitution keeps GRU outputs frozen, so it cannot estimate the benefit of retraining with weight.
5. **Initialization.** Removing alignment changed known-input 60-minute MAE by +21.49 mg/dL. Aligning only at origin changed it by +4.58 mg/dL. The difference separates the role of observed origin glucose from the effect of historical corrections on the hidden state.
6. **First priority.** Preserve repeated Q1 alignment and improve forecast-time parameter estimation. A shorter gastric time constant lowered known-input balanced MAE by 3.62 mg/dL and normal-to-high MAE by 9.15 mg/dL, while missing the original guardrails. It identifies meal absorption timing as a candidate for calibration. The negative production term deserves its own structural check.
7. **Next experiment.** Transfer the archived past-only calibration approach to frozen R3, starting with a single bounded gastric timing correction estimated from earlier meals. Select the correction on development, then test both modes against frozen R3 and A0 with the existing low-glucose gates. Keep a separate hepatic-flux validity check.

The maximum original acceptance pass count among isolated sensitivities was 2/3 seeds with known inputs and 2/3 in the deployment proxy. The higher si3 sensitivity reached those counts and increased the number of windows with negative endogenous production. Retain frozen A0 in production.

See [forecast metrics](phase6/forecast_mean_sd.csv), [per-patient forecasts](phase6/forecast_patient_mean_sd.csv), [forecast diagnostics](phase6/forecast_cohorts_mean_sd.csv), [guardrails](phase6/forecast_acceptance.csv), [oracle metrics](phase6/oracle_mean_sd.csv), [per-patient oracle results](phase6/oracle_patient_mean_sd.csv), [oracle diagnostics](phase6/oracle_cohorts_mean_sd.csv), [solver checks](phase6/oracle_optimizer_and_bounds.csv), [stratum counts](phase6/oracle_sample_counts.csv), and [provenance](phase6/provenance.json).

The parameter audit includes [pooled](phase6/parameter_audit_all.csv), [range](phase6/parameter_audit_target_range.csv), [transition](phase6/parameter_audit_transition.csv), and [patient](phase6/parameter_audit_patient.csv) estimates.
