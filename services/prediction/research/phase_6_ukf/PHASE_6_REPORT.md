# Phase 6 report — UKF physiological-state initialization

## Decision

**Retain P2_fixed with repeated Q1 alignment. Do not advance any UKF
configuration to Phase 7.** The development-selected UKF was numerically stable
but failed every primary accuracy threshold on matched validation. U2 worsened
deployment 120-minute MAE by 4.856 mg/dL and open-loop 24/48-hour trajectory
MAE by 2.166/1.098 mg/dL relative to P2_fixed. Five of six patients worsened at
deployment 120 minutes. Hypoglycemia precision and duration-event performance
also deteriorated.

This conclusion is research-only. No production behavior, checkpoint, dataset,
optimizer, GRU weights, physiological equations, bounds, integration, or
calibration procedure was modified.

## Implementation and boundary contract

The filter includes all implemented Hovorka states: Q1 and Q2; S1 and S2;
plasma insulin I; X1, X2 and X3; and gut compartments D1 and D2. Each interval
uses 21 sigma points and the unchanged five-substep RK4 transition with recorded
basal, bolus and the benchmark's existing carbohydrate input. Parameters remain
fixed and are not part of the UKF state.

The pre-replay equilibrium state is identical to the existing initializer. The
first CGM boundary sets Q1 before interval zero and is not counted as a UKF
update. The 72 completed five-minute intervals are propagated and updated; the
last observation, CGM[72], performs the final measurement update exactly at the
forecast origin. No hard Q1 replacement occurs inside UKF replay. Measurement
updates stop at the origin, and the posterior mean enters the unchanged
deterministic simulator. The filter API has no future-CGM argument.

The measurement function is `Q1/(0.16*70)*18.01559` mg/dL. Sigma points and
covariances use float64; simulation outputs return to float32. Covariance is
symmetrized and eigenvalue-clipped when needed, Cholesky receives a documented
jitter fallback, and nonphysical sigma points are projected to the nonnegative
state domain. Missing/nonpositive observations skip only that measurement
update. Transition failure retains the corresponding predicted sigma point and
is recorded. No such transition or Cholesky fallback occurred in the
experiments.

## Development-only configuration selection

Eight origins from each of all 17 development patients were used. Validation
was excluded from the configuration screen.

| Configuration | P0 multiplier | Q multiplier | R SD (mg/dL) | Alpha | Deployment 120m MAE | Innovation bias | Mean NIS |
|---|---:|---:|---:|---:|---:|---:|---:|
| C1 conservative | 0.25 | 0.002 | 20 | 1.0 | 25.449 | -6.988 | 2.509 |
| C2 balanced | 0.50 | 0.005 | 15 | 1.0 | 23.498 | -6.391 | 3.037 |
| **C3 adaptive** | **0.50** | **0.010** | **15** | **0.7** | **23.040** | **-6.376** | **2.870** |
| C4 sensor robust | 0.50 | 0.005 | 25 | 1.0 | 24.526 | -6.922 | 1.335 |

C3 was locked by the predeclared rule: lowest eligible development
patient-macro deployment 120-minute MAE. Its P0 standard deviations are the
state scales multiplied by 0.5; per-interval Q standard deviations use 0.01.
Thus P0 SDs are `[6,6,60,60,4,.002,.006,.04,4,4]` in each state's units, and Q
SDs are `[.12,.12,1.2,1.2,.08,.00004,.00012,.0008,.08,.08]`. R SD is 15
mg/dL. All screen configurations were finite and free of transition,
covariance, and Cholesky failure.

## Reference reproduction and benchmark integrity

The six validation patients, 288 forecast origins, and 42 long episodes exactly
match Phase 5.1. Test patients were not loaded. A0 and P2_fixed reproduce their
rounded references within 0.0005 mg/dL:

| Outcome | Expected | Reproduced |
|---|---:|---:|
| A0 known 120 min | 28.085 | 28.0848 |
| P2_fixed known 120 min | 23.945 | 23.9454 |
| A0 deployment 120 min | 33.297 | 33.2970 |
| P2_fixed deployment 120 min | 31.009 | 31.0089 |
| A0 open 24 h | 44.550 | 44.5496 |
| P2_fixed open 24 h | 39.954 | 39.9543 |
| A0 open 48 h | 47.771 | 47.7711 |
| P2_fixed open 48 h | 43.309 | 43.3093 |

The original GRU checkpoint SHA-256 remains
`0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac`.
The authorized dataset-hash override is unchanged. U2 reuses the exact frozen
Phase 5.1 patient corrections.

## Forecast accuracy

Patient-macro endpoint MAE (mg/dL), known future inputs:

| Model | 5 min | 30 min | 60 min | 120 min | 240 min |
|---|---:|---:|---:|---:|---:|
| A0 | 3.863 | 15.018 | 17.512 | 28.085 | 38.431 |
| P2_fixed | 3.674 | 14.270 | 15.555 | 23.945 | 34.252 |
| U1 | 32.916 | 32.969 | 29.966 | 34.619 | 41.750 |
| U2 | 28.660 | 28.375 | 25.516 | 29.550 | 37.605 |

Patient-macro endpoint MAE (mg/dL), deployment/no-new-events:

| Model | 5 min | 30 min | 60 min | 120 min | 240 min |
|---|---:|---:|---:|---:|---:|
| A0 | 3.863 | 14.671 | 19.079 | 33.297 | 47.393 |
| P2_fixed | 3.674 | 13.923 | 17.383 | 31.009 | 45.905 |
| U1 | 32.916 | 32.561 | 30.930 | 38.892 | 49.771 |
| U2 | 28.660 | 27.903 | 26.697 | 35.864 | 48.183 |

At deployment 120 minutes, MAE/RMSE/bias is
`31.009/42.283/-15.604` for P2_fixed and `35.864/47.472/-12.895` for U2.
The less-negative U2 bias does not represent improved accuracy: absolute and
root-mean-square errors both worsen. The U2-minus-P2_fixed paired
patient-bootstrap difference is 4.856 mg/dL, 95% CI `[2.414,6.990]`.

At 120 minutes U2 improves error only above 250 mg/dL (194.70 versus 215.46)
but substantially worsens low-range performance: MAE below 54 rises from 38.69
to 53.93, and MAE from 54–70 rises from 21.49 to 33.29 mg/dL.

## Open-loop performance

Patient-macro trajectory MAE (mg/dL):

| Model | 2 h | 4 h | 6 h | 12 h | 24 h | 48 h |
|---|---:|---:|---:|---:|---:|---:|
| A0 | 18.890 | 23.399 | 29.917 | 35.805 | 44.550 | 47.771 |
| P2_fixed | 16.440 | 20.017 | 25.094 | 31.229 | 39.954 | 43.309 |
| U1 | 33.490 | 32.676 | 36.445 | 39.279 | 46.547 | 48.785 |
| U2 | 28.819 | 28.596 | 31.801 | 35.084 | 42.121 | 44.407 |

U2-minus-P2_fixed is 2.166 mg/dL at 24 hours, 95% CI `[0.731,3.431]`, and
1.098 mg/dL at 48 hours, CI `[0.373,1.739]`. Five patients worsen and one
improves at each primary horizon. At 24 hours U2 MAE/RMSE/bias is
`42.121/52.365/-6.044`; at 48 hours it is `44.407/54.659/-6.770`. UKF reduces
negative drift bias but increases absolute trajectory error, so it does not
provide convincing drift control.

## Patient-level changes

Differences are UKF minus its matched Q1-alignment control; positive is worse.

| Patient | U1−A0 deployment 120m | U2−P2 deployment 120m | U2−P2 open 24h | U2−P2 open 48h |
|---|---:|---:|---:|---:|
| adolescent#003 | +5.837 | +5.968 | +3.889 | +1.995 |
| adolescent#006 | +2.236 | +2.540 | +2.266 | +1.155 |
| adult#003 | +5.266 | +5.266 | -0.573 | -0.286 |
| adult#010 | +8.562 | +8.365 | +0.501 | +0.249 |
| child#003 | +12.585 | +7.152 | +3.654 | +1.827 |
| child#010 | -0.917 | -0.157 | +3.261 | +1.646 |

Using the predeclared 0.001 mg/dL unchanged tolerance, U2 improves one patient,
worsens five, and leaves none unchanged at deployment 120 minutes.

## Events

Pooled deployment 120-minute results:

| Model | Hypo precision | Hypo recall | Hypo F1 | Hyper precision | Hyper recall | Hyper F1 |
|---|---:|---:|---:|---:|---:|---:|
| A0 | 0.000 | 0.000 | 0.000 | 0.200 | 0.100 | 0.133 |
| P2_fixed | 0.111 | 0.067 | 0.083 | 0.182 | 0.100 | 0.129 |
| U1 | 0.000 | 0.000 | 0.000 | 0.111 | 0.100 | 0.105 |
| U2 | 0.056 | 0.067 | 0.061 | 0.133 | 0.100 | 0.114 |

Duration-event recall/false alerts per evaluated patient-day is
`0.583/0.083` for A0, `0.667/0.125` for P2_fixed, `0/0.500` for U1, and
`0.083/0.667` for U2. U2's median matched warning lead is 2.5 minutes, but the
very low event recall makes this unpersuasive.

## Numerical stability and state plausibility

| Model/benchmark | Episodes | Runtime | ms/episode | Failures | PSD repairs | Cholesky repairs | State projections | Mean innovation | Mean NIS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| U1 forecast | 288 | 1.308 s | 4.54 | 0 | 0 | 0 | 20,722 | -4.575 | 4.457 |
| U2 forecast | 288 | 1.233 s | 4.28 | 0 | 0 | 0 | 20,863 | -4.198 | 3.470 |
| U1 open | 42 | 0.240 s | 5.73 | 0 | 0 | 0 | 2,862 | -8.402 | 5.755 |
| U2 open | 42 | 0.233 s | 5.54 | 0 | 0 | 0 | 2,923 | -8.615 | 4.807 |

Projection counts are component-level corrections across 21 sigma points and
72 boundaries—about 0.5% of propagated state components—not episode failures.
No covariance, Cholesky, transition, missing-reading, or fallback event
occurred. Nevertheless, NIS materially exceeds the ideal value near one and
innovations are negatively biased, especially in open-loop replay.

For U2 open-loop origins, the UKF posterior differs from Q1 alignment by a mean
absolute 21.58 mmol in Q1 and 16.76 mmol in Q2. Q1's difference corresponds to
about 34.7 mg/dL. Other mean absolute state differences are 5.89/25.79 mU for
S1/S2, 0.240 mU/L for I, 0.00206/0.000099/0.00983 for X1/X2/X3, and
0.069/0.196 mmol for D1/D2. These are plausibility diagnostics only: the
benchmark has no independent hidden-state ground truth, so no claim about
hidden-state accuracy is possible.

## Tests, limitations, and acceptance

All 13 regression checks pass: sigma-point mean/covariance reconstruction,
weight normalization, measurement conversion, deterministic transition parity,
physical initial state, finite/PSD filtering, innovation shape, no transition
fallback, missing-reading handling, and absence of a future-CGM interface.

U2 fails the meaningful 120-minute and 24/48-hour improvement thresholds,
short-horizon deterioration threshold, hypoglycemia-precision threshold, and
false-alert threshold. It passes only numerical stability and hypoglycemia-F1
deterioration limits. The selected covariance family is intentionally small;
the result does not prove that every possible UKF is ineffective. In
particular, posterior Q1 remained far from the origin CGM, and the elevated NIS
shows model/noise mismatch. Expanding or retuning the filter after observing
validation would invalidate the locked comparison and was not done.

The data contain six simulated validation patients and sparse low-glucose
events. Recorded therapy/carbohydrate replay does not establish treatment
counterfactual accuracy. Figures are generated from the committed tables and
kept Git-ignored with caches and logs.
