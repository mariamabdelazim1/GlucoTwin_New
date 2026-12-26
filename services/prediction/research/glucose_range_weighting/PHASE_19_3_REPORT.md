# Phase 19.3 — Constrained physiological state estimation

## What went wrong in the earlier UKF

The [archived UKF experiment](https://github.com/mariamabdelazim1/GlucoTwin_New/blob/139521d/services/prediction/research/phase_6_ukf/PHASE_6_REPORT.md) used a different comparator, P2_fixed, and 288 validation origins. U2's deployment patient-macro MAE rose from 31.009 to 35.864 mg/dL at 120 minutes, and from 3.674 to 28.660 mg/dL at five minutes. Five of six patients worsened at 120 minutes. The archived code jointly updated all ten states from a single CGM channel and replaced hard Q1 alignment with a soft update. On open-loop origins, the mean absolute Q1 difference versus alignment was 21.58 mmol, equivalent to about 34.7 mg/dL. Forecast innovations averaged −4.20 mg/dL and mean normalized innovation squared (NIS) was 3.47, compared with the idealized scalar expectation of one. The runs recorded zero transition failures and covariance or Cholesky repairs. Origin glucose displacement and inconsistent innovations were better-supported explanations than numerical failure. The archive cannot identify how much error arose from each hidden state.

Phase 19.1 showed large retrospective headroom from fitting hidden states with Q1 fixed. Those fits used future outcomes. Phase 19.2's C4 improved high accuracy in both modes and left the known-input median CGM peak delay at 15 minutes. This phase tests whether observed history can support useful hidden-state corrections on top of frozen C4.

## Replay and selection protocol

S1 and S2 estimate Q2 with an EKF and UKF, respectively. S3 and S4 extend those filters to Q2, D1 and D2. The EKF uses the local finite-difference Jacobian of the original RK4 transition. The UKF propagates symmetric, positively weighted points and contracts pairs at the nonnegative boundary to avoid shifting their initial center. S5 is eligible to add the insulin-action state X1 only if it contributes distinguishable CGM information and improves the development parent. S2 and plasma insulin were also included in the observability probes. The physiological equations, the insulin parameters, C4 tmax_g and the frozen residual ledger are unchanged.

Each of 72 historical five-minute intervals starts with the observed preceding Q1. Before the next observation is used to align Q1, the filter predicts it from that interval's original therapy inputs and the conditional hidden-state estimate. Every third boundary supplies one innovation to the selected hidden states. Consecutive scored endpoint pairs are disjoint. Q1 itself has no filter covariance and receives no Kalman gain. Repeated Q1 alignment happens once at every boundary, including origin, and filtering ends there. The innovation noise includes replay error and uncertainty in the preceding CGM used as a boundary condition. Conditional replay innovations can still be correlated.

State updates stay within the predeclared envelopes around deterministic C4 replay and remain nonnegative. Estimated D1+D2 cannot exceed total carbohydrate delivered during replay. Input grams are unchanged. A gut-state update changes the estimated amount still present, and CGM alone does not establish that the estimate is the true remaining meal mass.

The original three disjoint folds cover 17 development patients and 36,499 windows. A0 had prior training exposure to these patients. Candidate covariance, innovation noise, update cadence and state envelope were specified before screening. Selection used the same development risk margins as Phase 19.2, followed by 60-minute high accuracy and MAE. Locked candidates use the same six validation patients, 10,881 forecast origins and both Phase 19.2 forecast modes. Raw forecasts and forecasts with the exact frozen P15-G5 offset are evaluated separately. The baseline and offsets are identical across candidates. Testing patients stayed unopened.

The research-only dataset override compares manifest SHA-256 `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d` with local parquet SHA-256 `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`. Production integrity checks, weights and dose optimizers were unchanged.

### Development observability and S5 decision

We perturbed one state at the beginning of a 120-minute replay segment and measured the response of eight one-step CGM predictions, with repeated alignment and no filtering during the probe. The probe used 1,088 development origins (64 per patient). The normalized signal is RMS divided by 10 mg/dL. The incremental signal removes the signatures of the earlier candidate states, ordered Q2, D1 and D2. Values are medians across origins.

| State perturbed | Probe size | Normalized CGM signal | Incremental signal |
| --- | ---: | ---: | ---: |
| Q2 | 10 mmol | 0.0817 | 0.0817 |
| D1 | 25 mmol | 0.0839 | 0.0795 |
| D2 | 25 mmol | 0.1348 | 0.0256 |
| S2 | 300 mU | 0.0453 | 0.0028 |
| Plasma insulin | 3 mU/L | 0.0089 | 0.0008 |
| X1 | 0.006 min⁻¹ | 0.0533 | 0.0062 |

The median condition number of the scaled Q2/gut signatures was 10.74. Most of the D2 signal overlapped Q2 and D1. After accounting for those three components, X1's median independent signal was about 0.06 mg/dL per scored boundary. All three folds fell below the predeclared 0.25 mg/dL equivalent threshold. S5 did not advance to validation.

The four damped settings were locked at commit `0ea91a1`. They used a 10 mg/dL innovation SD, prior SD of 0.35 and process SD of 0.05 in normalized state units, with a ±25% state envelope. The stronger Q2/gut settings lost 2.56 pp (EKF) and 2.17 pp (UKF) of 60-minute high accuracy on the average held fold and mode. The selected Q2-only methods showed nearly identical development changes, including −0.12 pp high accuracy and −0.002 mg/dL overall MAE at 60 minutes.

## Validation results

S3 had the best pooled 60-minute MAE and high accuracy in both modes. The improvements were small and added false alerts. All four candidates cleared the original guardrails and low detection recovery in all six A1-seed and mode comparisons. None cleared the stricter joint objective against C4. S5 was screened by observability only.

MAE is in mg/dL. Accuracy is percent with strict error below 22 mg/dL for low (<70) and normal (70–180), and below 30 mg/dL for high (>180). The S1–S4 rows include the frozen P15-G5 residual correction.

### Known inputs

| Model | 30m MAE | 30m overall % | 60m MAE | 60m low % | 60m normal % | 60m high % | 60m overall % | 120m MAE | 120m high % | 120m overall % | Trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 13.78 | 82.94 | 17.86 | 62.35 | 75.15 | 46.55 | 72.53 | 22.80 | 40.23 | 59.01 | 16.65 |
| P15-G5 | 12.61 | 85.67 | 16.41 | 73.33 | 77.07 | 53.00 | 75.03 | 21.57 | 52.47 | 61.95 | 15.38 |
| C4 | 12.44 | 85.79 | 16.15 | 73.33 | 77.36 | 54.02 | 75.37 | 21.40 | 53.52 | 62.31 | 15.19 |
| S1 | 12.41 | 85.93 | 16.13 | 73.33 | 77.38 | 54.36 | 75.42 | 21.40 | 53.39 | 62.31 | 15.17 |
| S2 | 12.41 | 85.93 | 16.13 | 73.33 | 77.38 | 54.36 | 75.42 | 21.40 | 53.39 | 62.31 | 15.17 |
| S3 | 12.30 | 86.19 | 16.04 | 74.51 | 77.73 | 54.81 | 75.79 | 21.33 | 53.52 | 62.49 | 15.07 |
| S4 | 12.31 | 86.18 | 16.04 | 74.12 | 77.68 | 54.47 | 75.71 | 21.33 | 53.52 | 62.36 | 15.08 |

### Deployment proxy

| Model | 30m MAE | 30m overall % | 60m MAE | 60m low % | 60m normal % | 60m high % | 60m overall % | 120m MAE | 120m high % | 120m overall % | Trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 13.84 | 82.84 | 19.97 | 63.14 | 71.50 | 41.45 | 68.86 | 29.21 | 13.28 | 50.87 | 19.25 |
| P15-G5 | 12.63 | 85.55 | 18.63 | 74.90 | 73.36 | 45.41 | 71.12 | 28.03 | 16.93 | 53.87 | 18.03 |
| C4 | 12.46 | 85.66 | 18.37 | 74.90 | 73.63 | 46.77 | 71.48 | 27.88 | 17.58 | 54.28 | 17.84 |
| S1 | 12.43 | 85.81 | 18.36 | 74.90 | 73.67 | 47.11 | 71.55 | 27.88 | 17.58 | 54.27 | 17.82 |
| S2 | 12.43 | 85.81 | 18.36 | 74.90 | 73.67 | 47.11 | 71.55 | 27.88 | 17.58 | 54.27 | 17.82 |
| S3 | 12.33 | 86.08 | 18.28 | 76.08 | 74.00 | 47.45 | 71.90 | 27.86 | 17.71 | 54.29 | 17.75 |
| S4 | 12.34 | 86.07 | 18.28 | 75.69 | 73.97 | 47.23 | 71.84 | 27.87 | 17.71 | 54.26 | 17.76 |

### Contribution before and after residual correction

Cells give the change in 60-minute MAE (mg/dL) and high accuracy (pp). Raw variants are paired with C4-raw. Corrected variants are paired with C4.

| Model | Known raw | Known corrected | Proxy raw | Proxy corrected |
| --- | --- | --- | --- | --- |
| S1 | -0.024 / +0.11 | -0.014 / +0.34 | -0.023 / +0.11 | -0.014 / +0.34 |
| S2 | -0.024 / +0.11 | -0.014 / +0.34 | -0.023 / +0.11 | -0.014 / +0.34 |
| S3 | -0.139 / +0.57 | -0.110 / +0.79 | -0.123 / +0.57 | -0.095 / +0.68 |
| S4 | -0.124 / +0.11 | -0.104 / +0.45 | -0.112 / +0.11 | -0.092 / +0.45 |

### Detection and cohort results

| 60m mode | Low recall % | False / missed lows | High recall % | False / missed highs |
| --- | --- | --- | --- | --- |
| Known inputs | 37.65 → 40.78 | 58 / 159 → 65 / 151 | 60.59 → 60.59 | 280 / 348 → 294 / 348 |
| Deployment proxy | 38.43 → 41.96 | 76 / 157 → 84 / 148 | 54.36 → 54.47 | 250 / 403 → 263 / 402 |

Cohort MAE from C4 to S3, in mg/dL.

| Cohort | Known 60m | Proxy 60m | Known 120m | Proxy 120m |
| --- | --- | --- | --- | --- |
| Rapid rise | 36.92 → 37.15 | 52.63 → 52.89 | 60.62 → 60.98 | 150.13 → 150.57 |
| Rapid fall | 24.05 → 24.50 | 23.99 → 24.43 | 18.37 → 19.02 | 18.84 → 19.55 |
| Normal → high | 34.73 → 34.81 | 46.86 → 46.94 | 33.66 → 33.71 | 86.61 → 86.79 |
| Normal → low | 17.38 → 16.68 | 17.10 → 16.39 | 22.63 → 21.98 | 22.24 → 21.60 |

S3 increased 60-minute low, normal, high and overall accuracy by **1.18, 0.37, 0.79 and 0.42 pp** with known inputs and **1.18, 0.37, 0.68 and 0.41 pp** in the proxy versus C4. That is seven and six additional high forecasts inside the accuracy threshold. Versus P15-G5, high accuracy rose by 1.81 and 2.04 pp, respectively. S3 lowered full trajectory MAE by 0.11 and 0.09 mg/dL versus C4. At 120 minutes, it lowered overall MAE in both modes while high-range MAE rose by 0.04 and 0.15 mg/dL, respectively. S3 worsened rapid-rise and rapid-fall MAE in both modes, despite improving normal-to-low transitions. S4 added fewer false alerts at 60 minutes, along with smaller pooled gains. The Q2-only EKF and UKF gave effectively the same forecast results.

S3 improved 60-minute MAE in four of six patients in both modes. The equal-patient MAE reduction was 0.08 mg/dL with known inputs and 0.06 mg/dL in the proxy. Equal-patient high accuracy changed by +0.19 pp and −0.07 pp, respectively. This makes the pooled high-accuracy gain sensitive to the patient mix. The six validation patients are the same patients used in earlier phases.

### Peak timing, uncertainty and physiological validity

All four variants retained C4's known-input median CGM peak delay of 15 minutes on common interior peak pairs. In the 979 early-meal windows, S3 changed known-input peak magnitude MAE from 24.93 to 24.91 mg/dL, and proxy peak magnitude MAE from 68.25 to 68.37 mg/dL. On the common interior pairs, the known-input mean absolute delay increased by 0.01 minutes for S3, and the proxy increased by 0.19 minutes.

The replay produced finite, positive glucose and nonnegative hidden states, with no covariance failures. Negative endogenous glucose production remained at 1,222 validation windows and 16,851 forecast boundaries with known inputs, and 1,040 windows and 15,737 boundaries in the proxy. The filters did not change the insulin action state that drives EGP.

| Model | Mean NIS | Mean normalized posterior covariance trace | Replay ms/window | Forecast ms/window |
| --- | ---: | ---: | ---: | ---: |
| C4 | — | — | 0.017 | 0.006 |
| S1 | 0.406 | 0.0053 | 0.114 | 0.006 |
| S2 | 0.406 | 0.0053 | 0.165 | 0.006 |
| S3 | 0.394 | 0.0475 | 0.185 | 0.006 |
| S4 | 0.400 | 0.0283 | 0.294 | 0.006 |

Timings are steady-state CPU measurements on Apple M5, with JIT compilation, GRU inference and the shared calibration and residual ledger excluded. Mean NIS below one and roughly 1.1% of values above the nominal 95% reference are consistent with conservative innovation variance. The posterior covariance remains an internal approximation under state constraints. For S3, the median modeled posterior SD was 2.92 mmol for Q2, 8.01 for D1 and 9.54 for D2, above the corresponding mean absolute updates of 0.18, 0.31 and 1.13 mmol. S3 recorded 300,213 bound projections, and S4 contracted about 44% of its sigma point pairs. This indicates how often the constraints shape the gut-state estimates.

A +20% initial Q2 perturbation averaged 7.75 mmol on 192 validation origins. After six hours of replay its 95th-percentile effect at forecast origin was below 0.002 mmol in every estimated compartment. This measures insensitivity to the initialization after long replay. It does not validate the hidden states, and deterministic compartment decay also removes initial-state perturbations.

## Recommendation

Keep C4 as the primary research baseline and A0 in production. S3 is the most promising filter if sensitivity is worth the additional alerts, but its pooled improvement is small, the equal-patient proxy high accuracy did not improve, and the peak delay remains. The UKF offered no clear advantage over the EKF for Q2 and had higher replay cost. Advance frozen C4 to independent validation before adding a filter. For the timing problem, focus on effective meal appearance and future-event availability rather than estimating more hidden states from CGM alone.

## Reproduction and results

Run `python run_phase19_3.py validate` with the committed validation lock and the existing local research assets. For development reproduction, run `python run_phase19_3.py develop` from plan commit `9d7f05c` in a separate worktree with the same assets. All 223 research and prediction tests passed.

- [Locked settings](phase19_3/validation_lock.json), [development scores](phase19_3/development_fold_scores.csv), [ranking](phase19_3/development_ranking.csv) and [observability probes](phase19_3/development_observability.csv)
- [30/60/120-minute range MAE, accuracy and detection, trajectory and patient metrics](phase19_3/validation_metrics.csv), [paired changes versus C4 and P15-G5](phase19_3/validation_changes.csv) and [equal-patient metrics](phase19_3/validation_equal_patient.csv)
- [Cohorts](phase19_3/validation_cohorts.csv), [peak magnitude and timing](phase19_3/validation_peaks.csv), [common-peak timing](phase19_3/validation_paired_peak_timing.csv) and [physiology](phase19_3/validation_physiology.csv)
- [Filter quality](phase19_3/validation_filter_quality.csv), [state changes and uncertainty](phase19_3/validation_state_changes.csv), [convergence](phase19_3/validation_convergence.csv) and [runtime](phase19_3/validation_runtime.csv)
- [Original guardrails](phase19_3/validation_guardrails.csv), [strict objective](phase19_3/validation_strict_objective.csv) and [provenance](phase19_3/validation_audit.json)
