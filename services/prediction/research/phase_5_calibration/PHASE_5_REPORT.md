# Phase 5 report — frozen-GRU patient-specific calibration

## Decision

**Adopt P2 as the next research baseline, with A0 retained as its mandatory control.** P2 freezes the original GRU and applies one persistent seven-day patient correction to `tmax_i`, `tmax_g`, and `egp0`. It materially improved matched deployment 120-minute and open-loop performance without bound saturation, numerical failure, or material short-horizon deterioration. It does not modify production behavior and is not a clinical calibration claim.

Phase 6 should carry the unchanged A0 checkpoint plus this P2 procedure: seven-day history, `lambda_c=1.0`, `lambda_p=0.001`, initial calibration followed by frozen corrections, Adam learning rate 0.05, correction bounds ±`log(2)`, full ceiling 30 iterations, and up to 28 historical episodes. Corrections must be regenerated from each patient's past data; there is no universal P2 checkpoint.

## Integrity and design

The checkpoint `services/prediction/baseline/model.pt` remained unchanged (SHA-256 `0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac`). All 47,111 GRU weights were frozen. Four inputs, seven independent outputs, parameter transformations and bounds, Hovorka equations, six-hour consumed-input replay, Q1 boundary alignment, and preprocessing were preserved. No Phase 2–4 architecture/loss, UKF, time feature, calibration of production artifacts, or time-varying rollout parameter was introduced. Test rows were not loaded.

For every historical episode, the 24-hour GRU history and calibration target ended at or before the forecast origin. Corrected parameters recomputed the six-hour replay state. During optimization the recomputed replay state is a stop-gradient boundary for efficiency; gradients traverse the full subsequent historical prediction rollout. Final forecasts and open loops use the standard inherited replay implementation. No rollout receives future CGM correction.

The smoke test confirmed exact zero-correction equivalence, finite gradients/corrections, hard-bound compliance, zero trainable GRU parameters, unchanged hashes, and `test_rows_loaded=false`.

## Development screening

The patient-disjoint inner-development selection used four patients. Staged screening first compared P1 windows, selecting seven days over 24 hours, three days, and 14 days. Families and `lambda_c` were then compared only at seven days, avoiding an unnecessary exhaustive grid. P5 separately selected three days. Frequency screening selected persistent frozen corrections for P1/P2 and daily recalibration for P3/P4/P5.

| Model | Corrected quantities | Window | `lambda_c` | Frequency |
|---|---|---:|---:|---|
| P1 | `tmax_i`, `tmax_g` | 7 days | 0.1 | Initial/frozen |
| P2 | `tmax_i`, `tmax_g`, `egp0` | 7 days | 1.0 | Initial/frozen |
| P3 | Shared SI factor + `tmax_i`, `tmax_g` | 7 days | 1.0 | Rolling 24 h |
| P4 | All seven parameters | 7 days | 1.0 | Rolling 24 h |
| P5 | Historical parameter medians | 3 days | — | Rolling 24 h |

A representative P1 subset also compared 2-hour versus 6-hour calibration objectives. The longer objective did not justify replacing the 30/60/120-minute objective under the bounded compute budget.

## Matched validation benchmark

Validation used 288 chronologically spread origins—48 per patient—eligible for every seven-day candidate, and recalculated A0 on exactly those origins. Long-loop evaluation retained the compatible Phase 1 episodes with sufficient prior history. The smaller matched-origin A0 numbers therefore differ from Phase 4's 1,425-origin benchmark and must not be compared across phases.

The broad rolling comparisons used an eight-iteration bounded screen for computational feasibility. Before selection, P2 alone was rerun with the full locked 30-iteration ceiling and 28 historical episodes, and all P2 outputs were replaced. This staged limitation is explicit; P3/P4 are screening-quality comparisons rather than equally optimized promotion candidates.

## Forecast accuracy

Patient-macro endpoint MAE on matched origins (mg/dL):

### Known future inputs

| Model | 5 min | 30 min | 60 min | 120 min | 240 min |
|---|---:|---:|---:|---:|---:|
| A0 | 3.863 | 15.018 | 17.512 | 28.085 | 38.431 |
| P1 | 3.943 | 15.162 | 18.067 | 28.068 | 37.843 |
| P2 | 3.674 | 14.343 | 15.843 | 24.031 | 33.865 |
| P3 | 3.540 | 13.410 | 17.290 | 27.928 | 42.109 |
| P4 | 3.713 | 13.908 | 18.160 | 29.532 | 44.690 |
| P5 | 3.713 | 15.732 | 19.941 | 30.809 | 36.932 |

### Deployment no-new-events

| Model | 5 min | 30 min | 60 min | 120 min | 240 min |
|---|---:|---:|---:|---:|---:|
| A0 | 3.863 | 14.671 | 19.079 | 33.297 | 47.393 |
| P1 | 3.943 | 14.769 | 19.483 | 33.076 | 47.062 |
| P2 | 3.674 | 13.995 | 17.601 | 30.917 | 46.005 |
| P3 | 3.540 | 13.090 | 18.830 | 33.878 | 46.439 |
| P4 | 3.713 | 13.586 | 19.611 | 34.671 | 49.510 |
| P5 | 3.713 | 15.418 | 21.773 | 35.822 | 48.176 |

P2 improves deployment 120-minute MAE over A0 by **2.380 mg/dL (7.15%)**, 95% patient-bootstrap CI `[-4.792,-0.335]`; four patients improve and two worsen. Every leave-one-patient-out mean remains favorable (`-3.001` to `-1.402`). P2 improves P5 by 4.905 mg/dL at 120 minutes.

## Open-loop recorded-input replay

Patient-macro trajectory MAE:

| Model | 2 h | 4 h | 6 h | 12 h | 24 h | 48 h |
|---|---:|---:|---:|---:|---:|---:|
| A0 | 18.890 | 23.399 | 29.917 | 35.805 | 44.550 | 47.771 |
| P1 | 18.299 | 23.343 | 29.860 | 35.720 | 44.515 | 47.800 |
| P2 | 16.601 | 20.351 | 25.362 | 31.311 | 39.977 | 43.346 |
| P3 | 18.444 | 23.247 | 29.531 | 37.184 | 46.564 | 49.289 |
| P4 | 19.454 | 26.396 | 33.831 | 41.680 | 47.345 | 49.945 |
| P5 | 22.432 | 28.350 | 33.615 | 38.012 | 41.278 | 43.193 |

P2 improves A0 by **4.572 mg/dL at 24 hours** and **4.425 mg/dL at 48 hours**, improving four of six patients. Bootstrap intervals are `[-10.576,-0.096]` and `[-10.292,-0.196]`; all leave-one-out means remain favorable. P2 beats P5 by 1.301 mg/dL at 24 hours; P5 is only 0.153 mg/dL better at 48 hours, with wide uncertainty. Recorded-input replay is not evidence of counterfactual treatment accuracy.

## Events and ranges

At deployment 120 minutes, pooled hypoglycemia precision/recall/F1 is `0/0/0` for A0 and `0.125/0.067/0.087` for P2. The patient-level F1 gain is 0.100 but is concentrated in one of four eligible patients; its bootstrap interval `[0,0.300]` reflects sparse events. Hyperglycemia precision/recall/F1 is unchanged in aggregate at `0.200/0.100/0.133`.

Duration events require 15 continuous minutes below 70 mg/dL, 30-minute separation, and one-to-one onset matching from 60 minutes before through 30 minutes after the actual onset. P2 event recall is 0.667 versus A0's 0.583; false alerts are 0.125 versus 0.083 per evaluated patient-day. The patient-macro recall gain is 0.049 and false-alert increase 0.042, both below rejection thresholds. Median matched warning lead is zero minutes. Coverage is 24 sampled evaluated patient-days, not continuous monitoring.

## Corrections, runtime, and overfitting

Full-budget P2 multiplicative factors `exp(delta)` were:

| Patient | `tmax_i` | `tmax_g` | `egp0` |
|---|---:|---:|---:|
| adolescent#003 | 0.906 | 1.103 | 0.922 |
| adolescent#006 | 0.853 | 1.176 | 1.185 |
| adult#003 | 1.051 | 0.951 | 1.051 |
| adult#010 | 0.959 | 0.984 | 0.970 |
| child#003 | 1.197 | 0.985 | 0.777 |
| child#010 | 1.020 | 0.689 | 1.065 |

No correction or final parameter saturated a bound. Full P2 calibration averaged **5.73 seconds per patient** on CPU (34.39 seconds total). All six calibrations completed without fallback or nonfinite values. The best historical iteration ranged from 1 to 27. None triggered the strict five-step early-convergence rule before the 30-iteration ceiling; best finite states were retained.

P2's historical multi-horizon calibration MAE averaged 17.93 mg/dL, while subsequent unseen deployment 120-minute absolute error averaged 30.92 mg/dL. The metrics differ in horizon composition, so the gap is not a pure generalization estimate, but it demonstrates that calibration fit is substantially more optimistic than future error. P4 fits history better yet performs worse on future forecasts, directly showing overfitting from excess flexibility.

## Stability and identifiability

Mean adjacent absolute log-parameter change is 0.10812 for A0 and P2, because P2's correction is persistent and therefore does not introduce origin-to-origin variation. Rolling P3/P4 increase it to 0.14482/0.15579. P5 reduces variation by replacing contextual outputs with medians but degrades most forecasting outcomes.

At 48 hours, A0/P2/P5 all have numerical rank seven. Entropy effective rank is 1.968/1.954/1.822; condition number is 40.32/38.32/47.11; maximum VIF is 190.78/172.87/234.83. P2 modestly improves conditioning/VIF but does not increase effective information dimensionality. Simulator-response checks remain finite and directionally consistent.

## Limitations

- Only six previously exposed simulated validation patients are available; four improve and two worsen under P2.
- Calibration uses recorded historical therapy and carbohydrates and does not validate treatment counterfactuals.
- The replay state is recomputed for each correction but treated as a stop-gradient boundary during optimization; future historical rollout remains differentiable.
- Rolling P3/P4 validation comparisons use an eight-iteration bounded screen; only promoted P2 received the full locked optimizer budget.
- Strict early convergence was not reached for P2, so best finite iterates were selected within the ceiling.
- Hypoglycemia and duration-event evidence is sparse and concentrated in few patients.
- The calibration-period and unseen-error metrics are not identically distributed.
- P2 must be regenerated per patient and cannot be represented as a single portable checkpoint.

## Final integrity and Git status

Production code, dataset, original checkpoint, optimizer modules, physiological equations, bounds, replay, and Q1 alignment remain unchanged. Test rows were never loaded. All work is isolated under `services/prediction/research/phase_5_calibration/`. Phase 5 was executed from commit `4234e66`; compact artifacts are intended to be committed and pushed to `onboarding-redesign` at the user's request, while caches, figures, and logs remain local.
