# Phase 29 — Final A0 vs R6 seed 123 evaluation

*Frozen research models · Padova · deployment-proxy forecasts and offline bolus simulation*

## Decision and checkpoint selection

On the common Padova testing cohort, **R6 seed 123 reduces 60-minute MAE from 17.559 to 16.739 mg/dL** (4.67%). Low, normal, high and overall threshold accuracy rise by +3.23, +0.64, +9.29 and +1.60 percentage points (pp). Recall improves and false alarms increase. At six hours, MAE is 40.584 mg/dL and high accuracy is 1.04%.

R6 is the stronger of these two research forecasts through 90 minutes on this cohort. Long-range results are mixed and the original Phase 27 broader recommendation remains S3 under its precommitted criteria. For bolus optimization, the R6 optimized arm has higher time in range (94.258% vs 93.785%) and more severe-low exposure (1.020% vs 0.927%) than A0 optimized. Keep the dosing result exploratory.

Seed 123 ranked first among R6 checkpoints and met the Phase 27 validation eligibility criteria in both modes on **10,881 windows**. Phase 27 gives 30/60/120 minutes weights of 20/60/20%. Each horizon score combines balanced threshold accuracy (65%), overall threshold accuracy (20%) and mean low/high detection F1 (15%). The selection and checkpoint digests were locked in commit `1df77c7dc179` before assembling the Phase 29 testing comparison. A0 is deterministic, with seed 123 used as the comparison key only.

| Forecast mode | R6 score | R6 rank | A0 60-min MAE | R6 60-min MAE | Eligible |
| --- | --- | --- | --- | --- | --- |
| Deployment proxy | 64.907 | 1 | 19.974 | 18.094 | Yes |
| Known inputs | 69.508 | 1 | 17.860 | 15.870 | Yes |

At 60 minutes in deployment validation, R6 versus A0 gained 14.90 pp low, 2.47 pp normal, 8.38 pp high and 3.24 pp overall accuracy. All four gains retained their sign on testing. The high-range gain was largest on testing. Archived seed-123 testing passed the original acceptance and low-detection recovery checks in both modes. This paired comparison leaves Phase 27’s all-checkpoint decision intact.

## Original A0 and the active R6 pipeline

**A0** is a GRU–Hovorka hybrid. The encoder receives 24 hours of five-minute history. It compresses the 288 completed rows into 96 fifteen-minute tokens, with glucose and basal averaged and the legacy bolus and carbohydrate channels summed and divided by three. It appends the current boundary token and normalizes four channels using the frozen checkpoint statistics. A two-layer 64-unit GRU with 0.1 dropout concatenates the last and mean hidden states. A 64-unit SiLU head estimates seven bounded log-space physiological parameters: si1, si2, si3, tmax_i, tmax_g, egp0 and f01. The 70 kg, ten-state Hovorka model uses RK4 with five one-minute substeps per five-minute interval. Six hours of replay repeatedly aligns Q1 to observed glucose before the forecast. The forecast holds the estimated parameters fixed within each simulation.

A0 checkpoint metadata records a 15-epoch fine-tune at 0.00025, batch size 2,048 and 2× high-target weighting. The exact original fine-tune source is unavailable. Phase 21 reconstructed the objective using normalized squared and Smooth L1 error, the existing high weight, a log-parameter prior and AdamW.

| Active component | Verified effect in R6 seed 123 |
| --- | --- |
| **F5 encoder** | Initializes from A0, appends four causal channels (bolus and basal IOB at 55 minutes, COB at 40 and 80 minutes), and zero-initializes the new input connections. Additional feature normalization is development-only. The saved F5 checkpoint used five epochs, 90 updates and a 0.5 penalty on mean squared excess of X3 above 1, the negative-EGP region. |
| **G2 and C4 absorption** | The historical G2 rule adapts tmax_g from completed meals (14 days, minimum four, gain scale 0.25, cap 0.5). C4 adds a 28-day meal-size-matched estimate with 0.5 blend. The frozen pipeline transfers the C4-to-A0 tmax_g ratio to F5 within its original 10–180-minute bounds. |
| **S3 state estimation** | Damped EKF adjusts Q2 and gut D1/D2 during historical replay, with Q1 alignment preserved. The locked rule uses a 15-minute correction cadence, scaled initial/process SD 0.35/0.05, 10 mg/dL observation SD and a 25% relative adjustment cap. |
| **R4 and P15-G5 readout** | Uses a seven-day completed A0+G2 residual ledger, matched on origin trend, with 0.5 mg/dL/min trend threshold and ±8 mg/dL cap. The frozen G5 low and trend gates moderate the residual. |
| **Phase 24 R6 readout** | Adds a bounded velocity correction attenuated by reversal, unstable direction, predicted stabilization and low-glucose risk. Locked strength is 0.5, with an envelope peaking at 30 minutes and reaching zero at 120 minutes. G5 and R6 affect the forecast readout without updating physiological compartments. |

All results use the locked checkpoint identities and no model is retrained. See [implementation audit](phase29/architecture_audit.json) for the full rules and checkpoint digests.

## Deployment-proxy forecast error

Each model uses preceding observed history and the same Phase 27 origin-known inputs. Basal is held at the forecast-origin rate. No new meals or boluses after the origin and no future CGM enter the predictor. The GRU runs at the forecast origin. Both models use **12,870 common six-hour-eligible windows** across six testing patients (2,145 each). The last two origins for each patient lack complete 360-minute targets. No windows were excluded for numerical reasons. R6 inherits exact Phase 27 outputs through 120 minutes. From 125 through 360 minutes, it follows its own physiological simulation with no extrapolation of G5 or R6 offsets. The handoff may retain the bounded G5 seam at 120 minutes.

| Horizon (min) | A0 MAE | R6 MAE | Reduction (mg/dL) | Improvement (%) |
| --- | --- | --- | --- | --- |
| 5 | 3.084 | 2.588 | +0.497 | +16.10 |
| 30 | 12.423 | 11.465 | +0.959 | +7.72 |
| 60 | 17.559 | 16.739 | +0.820 | +4.67 |
| 90 | 21.696 | 21.391 | +0.305 | +1.41 |
| 120 | 25.209 | 25.234 | -0.025 | -0.10 |
| 180 | 32.752 | 33.033 | -0.281 | -0.86 |
| 240 | 35.292 | 35.396 | -0.104 | -0.29 |
| 300 | 40.053 | 40.111 | -0.058 | -0.15 |
| 360 | 40.753 | 40.584 | +0.169 | +0.41 |

The original **12,882-window** cohort gives these short-horizon A0/R6 MAEs in mg/dL: 5 min 3.085/2.588, 30 min 12.429/11.469, 60 min 17.562/16.738, 90 min 21.708/21.396, 120 min 25.216/25.238. All five match the archived individual seed-123 endpoint table to rounding precision. All archived compatible 30/60/120-minute metrics, two-hour trajectory metrics and six-hour seed-123 metrics were also reproduced, pooled and per patient.

## Accuracy and alert trade-offs

Percent threshold accuracy, by range of the actual glucose, on the common 12,870 windows.

| Horizon (min) | Low A0 → R6 | Normal A0 → R6 | High A0 → R6 | Overall A0 → R6 |
| --- | --- | --- | --- | --- |
| 5 | 99.86 → 99.86 | 99.94 → 99.95 | 99.91 → 99.91 | 99.93 → 99.94 |
| 30 | 90.91 → 93.53 | 87.73 → 89.33 | 69.59 → 80.28 | 86.38 → 88.80 |
| 60 | 71.11 → 74.33 | 76.87 → 77.51 | 53.21 → 62.50 | 74.31 → 75.91 |
| 90 | 58.86 → 62.13 | 71.03 → 70.73 | 38.42 → 44.90 | 67.33 → 67.86 |
| 120 | 49.03 → 49.72 | 64.97 → 63.55 | 21.69 → 23.86 | 60.53 → 59.52 |
| 180 | 56.66 → 63.81 | 52.86 → 51.92 | 2.22 → 1.97 | 48.28 → 47.86 |
| 240 | 48.40 → 62.00 | 46.06 → 45.73 | 1.23 → 0.85 | 42.51 → 42.96 |
| 300 | 53.31 → 63.01 | 40.03 → 40.73 | 1.31 → 0.66 | 37.10 → 38.17 |
| 360 | 56.61 → 65.79 | 36.36 → 37.60 | 2.46 → 1.04 | 34.71 → 36.17 |

| Full six-hour trajectory metric | A0 | R6 |
| --- | --- | --- |
| Trajectory MAE (mg/dL) | 29.315 | 29.203 |
| Trajectory RMSE (mg/dL) | 42.068 | 42.298 |
| Trajectory signed bias (mg/dL) | -16.650 | -16.335 |
| Low recall (%) | 31.08 | 40.22 |
| High recall (%) | 18.94 | 21.59 |
| False low / high counts | 78,526 / 9,582 | 87,381 / 11,130 |
| Missed low / high counts | 36,517 / 65,983 | 31,675 / 63,831 |

The trajectory covers 926,640 overlapping forecast points. MAE falls by 0.112 mg/dL (0.38%) while RMSE rises by 0.229 mg/dL. Both models underpredict on average. At 60 minutes R6 raises low/high recall by +3.23/+12.91 pp with +26/+39 false-low/high counts and -23/-157 missed-low/high counts versus A0. The risk of false alarms prevents a strict no-worsening conclusion.

Both models deteriorate after 120 minutes, particularly for high glucose. Held basal and the lack of subsequent meals and boluses make this a difficult deployment proxy. The 360-minute R6 high-range accuracy is lower than A0’s despite slightly lower pooled MAE.

## Patient results and numerical checks

MAE in mg/dL. The [per-patient forecast CSV](phase29/forecast_comparison_by_patient.csv) provides all endpoints, threshold accuracy and detection metrics for each patient.

| Patient | 60-minute A0 → R6 | 360-minute A0 → R6 | Trajectory A0 → R6 |
| --- | --- | --- | --- |
| adolescent#008 | 17.632 → 17.335 | 49.538 → 50.462 | 35.828 → 36.473 |
| adolescent#009 | 14.365 → 14.164 | 44.745 → 44.497 | 29.553 → 29.655 |
| adult#001 | 14.444 → 13.390 | 46.666 → 44.514 | 29.812 → 28.723 |
| adult#002 | 11.651 → 11.314 | 26.652 → 24.723 | 18.168 → 17.062 |
| child#001 | 22.303 → 22.330 | 33.036 → 33.883 | 29.798 → 29.981 |
| child#006 | 24.961 → 21.901 | 43.879 → 45.422 | 32.733 → 33.323 |

No forecast had a non-finite or nonpositive glucose value or invalid state on the common evaluation windows. At 360 minutes, the cumulative negative-EGP boundary frequency is 2.834% for A0 and 1.473% for R6. [Forecast numerical checks](phase29/forecast_numerical_stability.csv)

On **adolescent#008, January 2–5**, the rolling 60-minute plot uses 853 matched five-minute targets with deployment-proxy inputs. MAE is 14.034 mg/dL for A0 and 13.860 mg/dL for R6. The first scorable target is Jan 2 at 01:00 because the first origin needs 24 hours of history. The figure uses five-minute ledger origins. The archived test cohort uses 120-minute origins.

## Bolus outcomes on the Phase 28.1 cohort

Identical **3,949 patient-days across 23 development and validation patients**, weighted equally by patient. All four simulations retain their model-specific initialization, 11 refreshes and observed initial CGM. Each arm then advances using only its own simulated glucose and delivered doses. Recorded CGM defines the common actual column. The 22 missing terminal CGM values are masked in all aligned outcome comparisons, leaving 1,137,290 matched outcome points. All episodes are retained.

| Metric | Actual dataset | A0 recorded | A0 optimized | R6 recorded | R6 optimized |
| --- | --- | --- | --- | --- | --- |
| Time in range 70–180 (%) | 83.809 | 87.042 | 93.785 | 87.700 | 94.258 |
| Below 70 (%) | 9.454 | 8.863 | 4.930 | 7.369 | 4.918 |
| Below 54 (%) | 4.152 | 1.639 | 0.927 | 1.401 | 1.020 |
| Above 180 (%) | 6.737 | 4.095 | 1.285 | 4.931 | 0.824 |
| Above 250 (%) | 0.722 | 0.069 | 0.004 | 0.089 | 0.002 |
| Mean glucose (mg/dL) | 119.381 | 114.183 | 121.280 | 115.859 | 117.961 |
| Daily glucose SD (mg/dL) | 31.050 | 24.085 | 27.239 | 25.183 | 25.846 |
| Daily bolus (U) | 19.912 | 19.912 | 16.034 | 19.912 | 20.599 |
| Trajectory MAE (mg/dL) | — | 20.278 | 24.498 | 19.662 | 25.158 |
| Trajectory RMSE (mg/dL) | — | 25.589 | 30.708 | 24.719 | 31.698 |
| Trajectory bias (mg/dL) | — | -5.198 | 1.900 | -3.522 | -1.420 |
| Negative EGP (%) | — | 8.301 | 6.145 | 4.184 | 5.422 |
| Matched episodes | 3,949 | 3,949 | 3,949 | 3,949 | 3,949 |

The unchanged optimizer searches 41 doses from 0 to 20 U at 0.5 U spacing, with zero insulin penalty, 240-minute simulation horizon, recorded meal schedule, origin-held basal, original glucose penalties, 54 mg/dL hard-minimum rejection, smallest-dose tie rule and zero dose when none are feasible. A0 and R6 each choose and simulate their own doses. For R6, the F5+C4+S3 physical model generates both outcome arms. G5/R6 change the optimized **candidate readout through 120 minutes**. Minutes 125–240 use the same physical rollout. No historical ledger is updated using a hypothetical dose outcome.

The recalculated metrics match every archived episode for the five selected arms. The historical A0 optimized TIR of 93.786% used all simulated boundaries. The observed-CGM-aligned mask gives 93.785%, as in Phase 28.1.

## Optimizer change, fidelity and safety limitations

| Comparison (pp) | TIR | Below 70 | Below 54 | Above 180 | Above 250 |
| --- | --- | --- | --- | --- | --- |
| A0 optimized vs recorded | +6.743 | -3.934 | -0.711 | -2.810 | -0.065 |
| A0 optimized vs actual | +9.976 | -4.524 | -3.225 | -5.452 | -0.718 |
| R6-123 optimized vs recorded | +6.558 | -2.451 | -0.381 | -4.107 | -0.087 |
| R6-123 optimized vs actual | +10.449 | -4.535 | -3.132 | -5.913 | -0.720 |

Under recorded doses, R6 has lower trajectory MAE (19.662 vs 20.278 mg/dL), lower RMSE and less underprediction than A0. Within its own model, A0 predicts a larger TIR gain and larger reduction below 54 mg/dL. R6 optimized predicts the best absolute TIR, with worse severe-low exposure than A0 optimized and 4.565 U more bolus per day. Differences versus actual CGM include simulation fidelity and dose effects together.

| Optimized arm | Decisions | Numerical candidate rejects | Hard-minimum rejects | No feasible |
| --- | --- | --- | --- | --- |
| A0_optimized | 16,032 | 89,497 | 200,147 | 133 |
| R6-123_optimized | 15,557 | 72,571 | 180,267 | 100 |

All 3,949 episodes completed in every arm, with zero numerical outcome failures and zero S3 fallbacks. Candidate rejections follow the original policy. The models score candidate doses and simulate the consequences using their own physiology. Recorded-dose fidelity is observable against actual CGM. Optimized-dose glucose has no recorded counterfactual. These results do not establish clinical benefit or dosing safety. [Per-patient bolus results](phase29/bolus_metrics_by_patient.csv) · [Episode-level results](phase29/bolus_metrics_by_episode.csv) · [Numerical diagnostics](phase29/bolus_numerical_diagnostics.csv)

## Metric definitions and reproducibility

- **MAE, RMSE and bias:** mean absolute error, square root of mean squared error and mean prediction minus observed CGM. Endpoint metrics use the specified forecast step only. Trajectory metrics pool all five-minute steps. MAE reduction is A0 minus R6, and percentage improvement divides that reduction by A0 MAE.
- **Threshold accuracy:** percentage of absolute errors strictly below 22 mg/dL for actual low (<70) and normal (70–180), or 30 mg/dL for high (>180). Overall accuracy pools these criteria. Balanced accuracy in the validation score weights the three ranges equally.
- **Detection:** recall is the fraction of actual low/high points classified into the same range. Precision is the fraction of predicted low/high points confirmed by the target. F1 is the harmonic mean of precision and recall. False alarms count predicted low/high with an actual value outside that class. Misses count actual low/high with a prediction outside that class. Counts are per forecast point, and overlapping windows are dependent.
- **Bolus metrics:** time in range and outside thresholds are fractions of aligned five-minute samples. Below 54 and above 250 are subsets of below 70 and above 180. Mean and population SD summarize each day's glucose, and daily bolus sums all deliveries in that episode. Episode metrics are averaged within each patient before equal-patient averaging. Simulated MAE, RMSE and bias are relative to the matched actual CGM, including for the unobserved optimized-dose counterfactual.
- **Negative EGP:** fraction of simulated boundaries with X3 >1, where the Hovorka EGP term changes sign. The forecast statistic covers boundaries up to each horizon. Bolus statistics use the committed physical outcome steps.

The original Padova testing patients were evaluated in earlier phases. This is an exploratory retest on virtual subjects with prior model and dataset exposure. A0 has earlier development training exposure. Only `model_ready_5min.parquet` was used. Its SHA-256 is `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`, versus expected A0 data digest `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`. The existing research-only hash override applies and production integrity checks remain unchanged.

Run `python run_phase29.py`, `python phase29_architecture.py`, `python plot_phase29.py`, `python report_phase29.py` and `python phase29_pdf.py` from this directory with the existing research dependencies and ReportLab for the PDF. The evaluation verifies the committed selection, checkpoints, dataset and archived metrics. Phase 28.1 local trajectory caches are reused if present. Missing selected arms regenerate using the original simulator. The raw trajectory caches and checkpoints remain local.

## Presentation figures

- Rolling 60-minute forecasts, adolescent#008 — [PNG](phase29/figures/rolling_adolescent008.png) · [PDF](phase29/figures/rolling_adolescent008.pdf)
- Endpoint MAE by horizon — [PNG](phase29/figures/forecast_mae_horizons.png) · [PDF](phase29/figures/forecast_mae_horizons.pdf)
- Threshold accuracy by glucose range — [PNG](phase29/figures/forecast_accuracy_ranges.png) · [PDF](phase29/figures/forecast_accuracy_ranges.pdf)
- Recorded and optimized bolus patient-day — [PNG](phase29/figures/bolus_patient_day.png) · [PDF](phase29/figures/bolus_patient_day.pdf)
- Bolus optimizer outcomes — [PNG](phase29/figures/bolus_outcomes.png) · [PDF](phase29/figures/bolus_outcomes.pdf)
