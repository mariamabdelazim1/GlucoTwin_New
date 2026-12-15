# Phase 5.1 report — calibration best-iterate correction

## Decision

**Adopt `P2_fixed`, with A0 retained as the mandatory control, as the Phase 6
research baseline.** Do not use the previously saved P2 corrections. The bug
changed one patient materially (`adult#003`) but had little aggregate impact:
all predeclared Phase 5 acceptance criteria still pass. This is a research-only
decision; no production code, retraining, UKF, or Phase 6 work is included.

## Bug and correction

The Phase 5 loop computed the objective at `delta[k]`, called `optimizer.step()`,
then saved `delta[k+1]` with the loss from `delta[k]`. Consequently, a reported
best loss could be paired with a correction that had never achieved it. For
`adult#003`, the reported best loss equaled the zero-correction initial loss,
but the saved factors were `1.051/0.951/1.051`.

The corrected loop treats zero as candidate 0, evaluates every post-update
state (including update 30), retains only the best finite evaluated state,
keeps zero on a numerical tie or no improvement, and independently recomputes
the selected objective. The recomputed losses match exactly at float precision.
Nonfinite later states now retain the prior best finite candidate.

Regression checks cover exact loss/delta association, the zero candidate,
no-improvement ties, final-update evaluation, independent recomputation, and
the `adult#003` reproduction. All 15 checks pass. For `adult#003`, all 30
updates were evaluated, candidate 0 remained best, and the selected delta is
exactly `[0,0,0]`.

## Integrity and reproducibility

The original checkpoint hash remains
`0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac`.
The four GRU inputs, seven outputs, parameter bounds, Hovorka equations,
six-hour replay, Q1 alignment, dataset-hash authorization, and frozen weights
are unchanged. P2 retains seven historical days, 30 Adam updates at `0.05`, 28
episodes, `lambda_c=1`, `lambda_p=0.001`, and correction bounds `±log(2)`.

All 288 forecast origins (48 per patient) and 42 open-loop episodes exactly
match Phase 5. Every calibration target ends no later than its calibration
origin, and every forecast/open-loop origin is at or after the frozen
correction's calibration origin. Forecast and open-loop APIs receive no future
CGM. Test patients were not loaded.

## Calibration confirmation

| Patient | Initial | Selected | Recomputed | Best update | `tmax_i` factor | `tmax_g` factor | `egp0` factor |
|---|---:|---:|---:|---:|---:|---:|---:|
| adolescent#003 | 0.129882 | 0.121035 | 0.121035 | 1 | 0.951 | 1.051 | 0.951 |
| adolescent#006 | 0.227153 | 0.179987 | 0.179987 | 3 | 0.873 | 1.146 | 1.150 |
| adult#003 | 0.170135 | 0.170135 | 0.170135 | 0 | 1.000 | 1.000 | 1.000 |
| adult#010 | 0.125970 | 0.121749 | 0.121749 | 7 | 0.958 | 0.977 | 0.984 |
| child#003 | 0.421817 | 0.330762 | 0.330762 | 30 | 1.186 | 0.980 | 0.785 |
| child#010 | 0.285376 | 0.183412 | 0.183412 | 17 | 1.040 | 0.675 | 1.068 |

All calibrations succeeded, all 30 optimizer updates were evaluated, and no
correction or final parameter saturated a bound. Mean runtime was 9.23 seconds
per patient (55.35 seconds total). The additional exact post-update objective
evaluations explain the increase from Phase 5's 5.73 seconds per patient.

## Forecast accuracy

Patient-macro endpoint MAE (mg/dL), known future inputs:

| Model | 5 min | 30 min | 60 min | 120 min | 240 min |
|---|---:|---:|---:|---:|---:|
| A0 | 3.863 | 15.018 | 17.512 | 28.085 | 38.431 |
| P2_old | 3.674 | 14.343 | 15.843 | 24.031 | 33.865 |
| P2_fixed | 3.674 | 14.270 | 15.555 | 23.945 | 34.252 |
| P5 | 3.713 | 15.732 | 19.941 | 30.809 | 36.932 |

Patient-macro endpoint MAE (mg/dL), deployment/no-new-events:

| Model | 5 min | 30 min | 60 min | 120 min | 240 min |
|---|---:|---:|---:|---:|---:|
| A0 | 3.863 | 14.671 | 19.079 | 33.297 | 47.393 |
| P2_old | 3.674 | 13.995 | 17.601 | 30.917 | 46.005 |
| P2_fixed | 3.674 | 13.923 | 17.383 | 31.009 | 45.905 |
| P5 | 3.713 | 15.418 | 21.773 | 35.822 | 48.176 |

At deployment 120 minutes, P2_fixed has MAE/RMSE/bias
`31.009/42.283/-15.604`, versus A0's `33.297/44.624/-11.452` mg/dL.
P2_fixed improves A0 by 2.288 mg/dL (five of six patients), paired
patient-bootstrap 95% CI `[-4.245,-0.592]`. Relative to P2_old it is 0.092
mg/dL worse, CI `[-0.324,0.572]`.

## Open-loop accuracy

Patient-macro trajectory MAE (mg/dL):

| Model | 2 h | 4 h | 6 h | 12 h | 24 h | 48 h |
|---|---:|---:|---:|---:|---:|---:|
| A0 | 18.890 | 23.399 | 29.917 | 35.805 | 44.550 | 47.771 |
| P2_old | 16.601 | 20.351 | 25.362 | 31.311 | 39.977 | 43.346 |
| P2_fixed | 16.440 | 20.017 | 25.094 | 31.229 | 39.954 | 43.309 |
| P5 | 22.432 | 28.350 | 33.615 | 38.012 | 41.278 | 43.193 |

At 24/48 hours P2_fixed improves A0 by 4.595/4.462 mg/dL, with paired
95% CIs `[-10.322,-0.246]` and `[-10.076,-0.352]`. Relative to P2_old it
improves by 0.023/0.037 mg/dL. At 24 hours MAE/RMSE/bias is
`39.954/50.293/-10.526`; at 48 hours it is `43.309/53.660/-9.029` mg/dL.

## Patient-level primary outcomes

Values are P2_fixed MAE; parentheses show P2_fixed minus A0, so negative is
better.

| Patient | Deployment 120 min | Open 24 h | Open 48 h |
|---|---:|---:|---:|
| adolescent#003 | 25.929 (-0.377) | 42.481 (-0.474) | 52.073 (-0.829) |
| adolescent#006 | 22.612 (-6.151) | 38.231 (-1.941) | 41.855 (-1.569) |
| adult#003 | 31.643 (-0.000) | 45.629 (-0.000) | 46.210 (-0.000) |
| adult#010 | 26.878 (+0.074) | 39.570 (+0.470) | 41.190 (+0.285) |
| child#003 | 40.473 (-3.954) | 39.986 (-17.915) | 40.428 (-17.485) |
| child#010 | 38.519 (-3.320) | 33.830 (-7.712) | 38.101 (-7.173) |

## Events and acceptance

At deployment 120 minutes, pooled hypoglycemia precision/recall/F1 is
`0.111/0.067/0.083` for P2_fixed, versus `0/0/0` for A0 and
`0.125/0.067/0.087` for P2_old. Hyperglycemia is
`0.182/0.100/0.129`, versus A0's `0.200/0.100/0.133`.

P2_fixed duration-event recall is `0.667`, and false alerts are `0.125` per
evaluated patient-day—identical to P2_old and within the predeclared limits.
It passes the deployment 120-minute, 24/48-hour open-loop, 30/60-minute
short-horizon, hypoglycemia precision/F1, false-alert, calibration-failure,
and bound-saturation criteria.

## Artifacts

`results/` contains the combined A0/P2_old/P2_fixed/P5 forecast, open-loop,
classification, duration-event, per-patient, calibration, temporal-integrity,
and 10,000-draw paired-bootstrap tables. Phase 5's original committed tables
remain unchanged and are the immutable source for the old results.
