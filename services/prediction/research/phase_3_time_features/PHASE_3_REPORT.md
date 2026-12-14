# Phase 3 report — cyclical time-of-day features

## Decision

**Retain the original four-feature, seven-output architecture.** T1 learned and used aligned clock inputs, but its gains over matched A1 were below the predeclared practical thresholds, confidence intervals crossed zero, randomized-clock T2 was often similar, and T1 slightly worsened the 24-hour open-loop result. Phase 4 should therefore carry forward the original four-input architecture and frozen checkpoint `services/prediction/baseline/model.pt` (SHA-256 `0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac`). No Phase 3 checkpoint is promoted.

This is a research conclusion on six simulator validation patients, not a clinical claim.

## Integrity and architecture

The original 24-hour history, 289 five-minute rows, 96 aggregated historical steps plus one boundary step, two 64-unit GRU layers, dense head, seven physiological outputs, transforms, bounds, Hovorka equations, numerical integration, six-hour replay, state initialization, and Q1 alignment were preserved. Shared sensitivity, residual parameter models, weak-direction/population regularization, and all other unsuccessful Phase 2 changes were excluded.

The only T1/T2 architectural change was `(batch, 97, 4) → (batch, 97, 6)`, appending `time_sin,time_cos`. Trainable parameters increased from **47,111 to 47,495**: exactly 384 parameters (`3 gates × 64 hidden units × 2 inputs`) in the first GRU input matrix.

The original four input columns and every other compatible tensor were copied exactly from A0; the two new columns were initialized to zero. The smoke test found maximum absolute differences of **0.0** for parameters, initialized state, short forecast, and 48-hour trajectory (tolerance `1e-4`). Original-column transfer error and reload error were also 0.0. Clock-column gradients were finite and nonzero, bounds were respected, and source hashes remained unchanged.

## Timestamp audit and feature construction

The dataset has naive `datetime64[us]` simulator-local timestamps from 2027-01-01 00:00 through 2027-06-29 23:55. Per-patient spacing is uniformly five minutes, with no duplicate timestamps. Of 1,455,319 rows, 1,455,318 have complete five-minute source coverage; the single terminal partial row is excluded by window validation. Daylight-saving correction is neither present nor applicable to these simulator-local timestamps.

Each source row represents `[t,t+5 minutes)`. Each three-row aggregate uses its interval midpoint `t+7.5 minutes`; the unaggregated current boundary row uses its exact timestamp. Time features are calculated after temporal aggregation and are never summed. `23:55` and `00:00` have Euclidean clock-encoding distance 0.021816, confirming midnight continuity.

Preserved generator configuration contains scheduled breakfast/lunch/dinner and bolus/basal behavior. Preserved simglucose sources and the Phase 0 audit show no explicit circadian insulin sensitivity, dawn phenomenon, or time-varying endogenous glucose production. Any clock benefit is therefore best interpreted as schedule/behavior information, not evidence of genuine circadian physiology.

## Training and evaluation

The development benchmark contained 2,176 windows from 17 patients. Budget search used 1,664 windows from 13 inner-training patients and 512 windows from four patient-disjoint selection patients. Mean normalized selection loss across A1/T1/T2 was 0.076762, 0.079840, 0.081903, and 0.087861 at 4, 8, 12, and 20 epochs, respectively. The predeclared rule selected **four epochs** before validation was evaluated.

A1, T1, and T2 used AdamW (`lr=0.00025`, weight decay `0.00001`), batch size 256, gradient clipping 1.0, and the verified Phase 2 matched objective: equal-weight normalized MSE and SmoothL1 forecast losses plus a `1e-4` nominal log-parameter prior. Final paired seeds were 42, 123, and 456. Budget search plus final training took 450.7 seconds; the nine final runs took about 194.96 seconds. There were no numerical failures. A representative 10-repetition batch benchmark took 1.462 s on CPU and 4.647 s on MPS, so deterministic one-thread CPU execution was retained.

Validation used the locked six patients, 1,425 identical forecast origins, and 48 identical open-loop episodes. Test patients were not used. A0 exactly reproduced the Phase 2 references within 0.001 mg/dL.

## Forecast results

Values are mean patient-macro endpoint MAE across seeds in mg/dL; A0 has one frozen run.

### Known future inputs

| Model | 5 min | 30 min | 60 min | 120 min | 240 min |
|---|---:|---:|---:|---:|---:|
| A0 | 3.779 | 15.009 | 19.420 | 26.965 | 36.322 |
| A1 | 3.762 | 14.920 | 19.290 | 26.688 | 35.881 |
| T1 | 3.743 | 14.905 | 19.200 | 26.518 | 35.818 |
| T2 | 3.754 | 14.911 | 19.276 | 26.658 | 35.832 |

### Deployment no-new-events

| Model | 5 min | 30 min | 60 min | 120 min | 240 min |
|---|---:|---:|---:|---:|---:|
| A0 | 3.779 | 14.837 | 21.335 | 32.823 | 44.655 |
| A1 | 3.762 | 14.742 | 21.166 | 32.502 | 44.577 |
| T1 | 3.743 | 14.735 | 21.115 | 32.414 | 44.561 |
| T2 | 3.754 | 14.736 | 21.156 | 32.471 | 44.484 |

### Recorded-input open loop

Values are patient-macro cumulative trajectory MAE.

| Model | 12 h | 24 h | 48 h |
|---|---:|---:|---:|
| A0 | 36.406 | 44.344 | 47.392 |
| A1 | 36.362 | 43.957 | 46.897 |
| T1 | 36.635 | 44.078 | 46.848 |
| T2 | 36.351 | 44.016 | 46.928 |

T1 improved over A1 by 0.170 mg/dL (0.64%) at known-input 120 minutes and 0.087 mg/dL (0.27%) at deployment 120 minutes. It worsened 24-hour trajectory MAE by 0.121 mg/dL (0.28%) and improved 48-hour MAE by 0.049 mg/dL (0.10%). All are smaller than the predeclared meaningful thresholds (0.5 mg/dL at 120 minutes; 1.0 mg/dL at 24/48 hours).

## Range, event, and time-of-day results

At known-input 120 minutes:

| Model | Hypo precision | Hypo recall | Hypo F1 | Hyper precision | Hyper recall | Hyper F1 |
|---|---:|---:|---:|---:|---:|---:|
| A0 | 0.263 | 0.089 | 0.133 | 0.396 | 0.360 | 0.377 |
| A1 | 0.279 | 0.119 | 0.166 | 0.461 | 0.345 | 0.394 |
| T1 | 0.283 | 0.119 | 0.167 | 0.453 | 0.330 | 0.381 |
| T2 | 0.264 | 0.107 | 0.152 | 0.458 | 0.345 | 0.393 |

T1 did not materially harm hypoglycemia performance relative to A1, but it reduced hyperglycemia recall from 0.345 to 0.330. Event counts are limited and results are descriptive.

Known-input 120-minute target-time MAE by block:

| Model | 00–05:59 | 06–11:59 | 12–17:59 | 18–23:59 |
|---|---:|---:|---:|---:|
| A0 | 24.928 | 23.355 | 24.538 | 28.774 |
| A1 | 24.766 | 22.533 | 24.548 | 28.643 |
| T1 | 24.857 | 22.262 | 24.572 | 28.426 |
| T2 | 24.805 | 22.502 | 24.585 | 28.560 |

The largest T1 advantage over A1 was in the morning and evening blocks, but overnight and midday were slightly worse. Origin-time, hourly, fasting, post-meal, recent-bolus, and no-recent-event breakdowns are retained in the result tables; they do not show a broad, condition-independent advantage.

## Clock use, parameters, and identifiability

T1 genuinely responds to its clock features. Final clock-weight norms were 0.06354, 0.06343, and 0.06246 across seeds, versus zero at initialization; mean absolute input gradients were approximately `2.1e-4`. At known-input 120 minutes, aligned T1 MAE was 26.518 versus 26.910 with the invalid zero pair, 26.832 after +3 h, 27.161 after +6 h, 27.292 after +12 h, and 26.815 with episode-randomized clocks. The controlled 24-hour sweep also changed parameters, initialized state norms, and 30/60/120-minute predictions. These are model-behavior diagnostics, not physiological counterfactuals.

Meaningful alignment beat T2 by only 0.140 mg/dL at known-input 120 minutes and 0.056 mg/dL in deployment. At 24 hours T1 was 0.062 mg/dL worse than T2; at 48 hours it was 0.080 mg/dL better. Thus accurate clock alignment has detectable value inside T1, but it does not establish a practically meaningful advantage over extra dimensions/randomized time.

Mean adjacent absolute log-parameter change was 0.10737 for A0, 0.10226 for A1, 0.10338 for T1, and 0.10201 for T2. T1 was slightly less stable than matched A1/T2, though more stable than A0. Representative 24-hour effective rank remained seven; condition numbers were 18.93 (A0), 19.51 (A1), 19.10 (T1), and 19.87 (T2). At 48 hours T1 had condition number 21.57 and maximum VIF 69.57 versus A1's 21.20 and 67.59. There is no identifiability improvement attributable to clock features.

## Paired statistics

For the primary T1–A1 comparison, patient-level mean differences (candidate minus reference) and 10,000-draw bootstrap 95% intervals were:

| Outcome | Difference | 95% CI | Patients improved/worsened |
|---|---:|---:|---:|
| Known 120 min | -0.170 | [-0.528, 0.075] | 4 / 2 |
| Deployment 120 min | -0.087 | [-0.210, 0.027] | 3 / 3 |
| Open loop 24 h | +0.121 | [-0.202, 0.448] | 3 / 3 |
| Open loop 48 h | -0.049 | [-0.392, 0.286] | 4 / 2 |

All intervals cross zero. Leave-one-patient-out means retain the favorable sign for both 120-minute outcomes, but effects remain tiny; the 48-hour sign is not robust. Six patients provide low statistical power, and overlapping origins/seeds were not treated as independent patients.

## Limitations and final integrity statement

The simulator has scheduled behaviors but no verified explicit circadian physiology; validation contains only six simulated patients; training uses the verified matched Phase 2 objective rather than the unknown original fine-tuning objective; event strata are sparse; zero-clock and shifted-clock tests are out-of-distribution diagnostics; and no counterfactual basal optimization is validated. Parameter patterns cannot be interpreted as true circadian physiology.

The original checkpoint, authorized source dataset, production code, physiological equations, seven outputs, bounds, replay, Q1 alignment, and production optimizers remain unchanged. All work is isolated in this directory. Phase 3 was executed from starting commit `59adf44`; its compact artifacts were subsequently committed and pushed to `onboarding-redesign` at the user's request. Git-ignored checkpoints, caches, figures, and logs remain local.
