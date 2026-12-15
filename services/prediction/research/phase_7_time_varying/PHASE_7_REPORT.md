# Phase 7 report — time-varying physiological parameters

## Decision

**Retain P2_fixed unchanged for Phase 8. Do not promote a temporal profile.**
Development selected V1/R2: one smooth, shared insulin-sensitivity multiplier
with `lambda_unity=0.5`, `lambda_smooth=0.25`, Adam learning rate 0.05 and 20
updates. On validation, V1 improved deployment 120-minute MAE by 0.909 mg/dL
and 48-hour open-loop MAE by 1.070 mg/dL, but its 24-hour improvement was
0.976 mg/dL—below the predeclared 1 mg/dL threshold. All three paired
confidence intervals cross zero and gains are concentrated in two patients.

V3 produced larger validation improvements, but it lost the development screen
and cannot be promoted post hoc. Aligned V1 outperformed randomized-clock V4,
yet uncertainty remains large. The results justify retaining time-varying
profiles as a research hypothesis, not adopting them or claiming biological
circadian identification.

## Integrity and implementation

The frozen original checkpoint, four GRU inputs, seven outputs, P2_fixed
corrections, physiological equations/bounds, integration, six-hour replay and
Q1 alignment are unchanged. No UKF, retraining, added GRU inputs, production
change, dataset/checkpoint/optimizer change, or test patient is included.

Simulator-local time is divided into four blocks centered at 03:00, 09:00,
15:00 and 21:00. A raised-cosine periodic interpolation joins adjacent centers,
including midnight. Four unconstrained values map to positive multipliers in
`[0.8,1.2]` with exact time-weighted daily mean one. V1 applies one shared
multiplier to si1/si2/si3, preserving their ratios. V2 applies its profile to
EGP0 after P2 calibration. V3 applies both. tmax_i, tmax_g and f01 remain fixed.
The resulting parameters are clipped to the inherited physiological bounds.

Profiles are fitted from seven historical days with multi-horizon 30/60/120
minute error, unity regularization and circular neighbor smoothness. Unity is
candidate zero; every post-update state, including update 20, is evaluated;
the best finite candidate is retained and independently recomputed. Every
historical target ends at or before the frozen profile cutoff. No future CGM,
state reset, recalibration or GRU refresh occurs during evaluation.

Unity multipliers exactly reproduce P2_fixed (`0.0 mg/dL` maximum error).
All 11 temporal regression tests pass, including bounds, daily mean, midnight
continuity, finite gradients, SI-ratio preservation, physiological bounds,
unity parity, deterministic nonzero random offsets and absence of a future-CGM
interface.

## Development-only selection

Eight matched origins from each of 17 development patients were used. The
development P2 corrections and temporal profiles were fitted before validation
was opened.

| Family/config | Deployment 120m | Known 120m | Mean selected loss | Runtime |
|---|---:|---:|---:|---:|
| **V1/R2** | **23.635** | **15.033** | 0.06345 | 212.4 s |
| V2/R2 | 23.668 | 15.105 | 0.06662 | 205.2 s |
| V1/R1 | 23.695 | 15.096 | 0.06123 | 249.6 s |
| V2/R1 | 23.741 | 15.115 | 0.06591 | 259.8 s |
| V3/R2 | 23.839 | 15.259 | 0.06174 | 213.9 s |
| V3/R1 | 23.880 | 15.349 | 0.05944 | 228.8 s |

V1/R2 was locked by the predeclared deployment-120 criterion. Lower historical
fit did not select V3/R1 because the screen explicitly prioritized subsequent
development generalization over calibration reconstruction.

## Reference reproduction

Validation uses the identical six patients, 288 forecast origins and 42
open-loop episodes. P2_fixed reproduces the Phase 5.1 rounded references within
0.0005 mg/dL: known 120 `23.9454`, deployment 120 `31.0089`, open 24 hours
`39.9543`, and open 48 hours `43.3093`. Test patients were not loaded.

## Forecast accuracy

Patient-macro endpoint MAE (mg/dL), known future inputs:

| Model | 5 min | 30 min | 60 min | 120 min | 240 min |
|---|---:|---:|---:|---:|---:|
| A0 | 3.863 | 15.018 | 17.512 | 28.085 | 38.431 |
| P2_fixed | 3.674 | 14.270 | 15.555 | 23.945 | 34.252 |
| V1 | 3.692 | 14.261 | 15.285 | 23.034 | 33.362 |
| V2 | 3.663 | 14.167 | 15.286 | 23.595 | 33.680 |
| V3 | 3.683 | 14.143 | 15.085 | 22.597 | 32.681 |
| V4 | 3.752 | 14.362 | 16.033 | 24.126 | 35.558 |

Patient-macro endpoint MAE (mg/dL), deployment/no-new-events:

| Model | 5 min | 30 min | 60 min | 120 min | 240 min |
|---|---:|---:|---:|---:|---:|
| A0 | 3.863 | 14.671 | 19.079 | 33.297 | 47.393 |
| P2_fixed | 3.674 | 13.923 | 17.383 | 31.009 | 45.905 |
| V1 | 3.692 | 13.884 | 17.127 | 30.100 | 45.100 |
| V2 | 3.663 | 13.788 | 17.091 | 30.500 | 45.123 |
| V3 | 3.683 | 13.745 | 16.883 | 29.552 | 44.373 |
| V4 | 3.752 | 14.014 | 17.989 | 31.302 | 46.653 |

V1-minus-P2_fixed at deployment 120 minutes is `-0.909 mg/dL`, 95% paired
patient-bootstrap CI `[-2.239,0.040]`; four patients improve and two worsen.
V4 is 1.202 mg/dL worse than aligned V1, CI `[-0.007,2.607]`. This direction
supports clock alignment, but the interval narrowly includes zero.

At deployment 120 minutes V1 improves fasting MAE from 36.507 to 35.882,
overnight from 21.611 to 21.037, and post-meal from 26.059 to 24.592 mg/dL.
The largest conditional change is post-meal, consistent with learning meal and
insulin schedules rather than identifying intrinsic circadian physiology.

## Open-loop accuracy and drift

Patient-macro trajectory MAE (mg/dL):

| Model | 2 h | 4 h | 6 h | 12 h | 24 h | 48 h |
|---|---:|---:|---:|---:|---:|---:|
| A0 | 18.890 | 23.399 | 29.917 | 35.805 | 44.550 | 47.771 |
| P2_fixed | 16.440 | 20.017 | 25.094 | 31.229 | 39.954 | 43.309 |
| V1 | 16.093 | 20.279 | 24.581 | 31.040 | 38.978 | 42.239 |
| V2 | 16.069 | 19.376 | 24.132 | 30.583 | 38.916 | 42.445 |
| V3 | 15.788 | 19.865 | 23.838 | 30.531 | 38.125 | 41.538 |
| V4 | 16.356 | 20.124 | 25.704 | 32.221 | 41.068 | 43.991 |

V1-minus-P2_fixed is `-0.976 mg/dL` at 24 hours, CI `[-2.550,0.466]`, and
`-1.070 mg/dL` at 48 hours, CI `[-2.498,0.302]`. Three patients improve and
three worsen at each horizon. V4 is 2.089/1.753 mg/dL worse than aligned V1 at
24/48 hours, but its CIs `[-0.701,5.122]` and `[-0.563,4.429]` cross zero.

Mean open-loop block MAE for P2_fixed versus V1 is respectively 43.160/42.413
(00–06), 44.390/43.431 (06–12), 42.336/41.925 (12–18), and 44.926/43.930
(18–24). V1 improves every block. Bias shifts are not uniformly favorable:
the 12–18 bias moves from -3.785 to -0.066 mg/dL, while 00–06 becomes more
negative (-9.649 to -12.684). Recorded-input replay cannot establish
counterfactual basal accuracy.

## Learned validation profiles

V1 shared-SI block multipliers:

| Patient | 00–06 | 06–12 | 12–18 | 18–24 |
|---|---:|---:|---:|---:|
| adolescent#003 | 0.922 | 0.938 | 1.023 | 1.117 |
| adolescent#006 | 1.005 | 1.020 | 0.971 | 1.004 |
| adult#003 | 0.979 | 1.001 | 0.995 | 1.024 |
| adult#010 | 1.041 | 0.914 | 1.037 | 1.008 |
| child#003 | 1.150 | 0.936 | 0.915 | 1.000 |
| child#010 | 1.019 | 0.998 | 0.963 | 1.020 |

V2 EGP0 profiles are generally smaller except child#003
(`0.831/0.987/1.105/1.077`). All V1/V2/V3 profiles, losses and correction
terms are in `results/learned_profiles.csv`. Every profile has exact arithmetic
mean one, stays within 0.8–1.2, and produces zero inherited-bound saturation.
No patient retained unity, although several selected deviations are small.

## Patient-level primary results

V1 minus P2_fixed; negative is better:

| Patient | Deployment 120m | Open 24h | Open 48h |
|---|---:|---:|---:|
| adolescent#003 | -1.440 | -4.005 | -3.476 |
| adolescent#006 | -0.176 | +0.003 | +0.050 |
| adult#003 | +0.042 | -0.173 | -0.094 |
| adult#010 | -0.359 | +0.819 | +0.654 |
| child#003 | -3.953 | -3.215 | -3.871 |
| child#010 | +0.429 | +0.717 | +0.313 |

The 24/48-hour gain is concentrated in adolescent#003 and child#003. Removing
either materially reduces the mean, so the reliability criterion is not met.

## Events, stability, and runtime

Pooled deployment 120-minute hypoglycemia precision/recall/F1:

| Model | Precision | Recall | F1 |
|---|---:|---:|---:|
| A0 | 0.000 | 0.000 | 0.000 |
| P2_fixed | 0.111 | 0.067 | 0.083 |
| V1 | 0.273 | 0.200 | 0.231 |
| V2 | 0.300 | 0.200 | 0.240 |
| V3 | 0.500 | 0.533 | 0.516 |
| V4 | 0.100 | 0.067 | 0.080 |

Duration-event recall/false alerts per evaluated patient-day is `0.583/0.083`
for A0, `0.667/0.125` for P2_fixed, `0.708/0.083` for V1,
`0.708/0.125` for V2, `0.750/0.250` for V3, and `0.625/0.167` for V4.
All median matched warning leads are zero.

All forecasts are finite, with zero physiological-bound saturation and no
numerical failure. Validation profile calibration totals 74.14/73.18/75.55
seconds for V1/V2/V3, or 12.36/12.20/12.59 seconds per patient. One V1 pass
over 288 forecast origins takes 0.190 seconds; 42 48-hour episodes take 0.823
seconds on the recorded CPU environment.

## Limitations and Phase 8 recommendation

The generator has scheduled meals and therapy but no verified explicit
circadian physiology. Profiles may encode those schedules. Only six simulated
validation patients and sparse hypoglycemia events are available. Patient
profiles are practically non-identifiable mixtures of physiology, behavior,
model error and recorded-input timing. V3's favorable validation result is
post-selection evidence only. Open-loop replay uses recorded therapy and cannot
validate counterfactual treatment.

All 18 artifact checks pass: exact benchmark sizes, temporal/source integrity, finite
bounded mean-one profiles, reference reproduction, zero saturation, locked
V1/R2 selection, no test/future-CGM use and the predeclared rejection outcome.

**Phase 8 should use P2_fixed with constant parameters.** No Phase 7 temporal
configuration should proceed as the baseline. If revisited later, V1 is the
only development-selected candidate, but it needs new patients and an explicit
schedule-versus-physiology identification design.
