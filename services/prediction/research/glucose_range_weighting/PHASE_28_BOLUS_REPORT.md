# Phase 28 — Frozen R6 bolus optimizer evaluation

**Recommendation: A0 is the strongest safety-prioritized research candidate in the common simulated outcome evaluator.** S3 has the highest mean time in range. The outcome comparator is the original A0 Hovorka model, so the results are exploratory simulations with a shared model-based evaluator and potential A0 self-evaluation advantage. They do not establish dosing safety or clinical benefit.

## Matched results

The original daily inventory contains 3,950 attempted episodes from 17 development and six validation patients. 3,949 complete episode pairs are shared by every arm and every seed in the final comparison. Metrics average the 288 completed five-minute outcomes within each episode, then average episodes per patient and weight the 23 patients equally. R6 averages the three frozen seed results without selecting a seed. Pooled episode means are also saved. All percentage changes are percentage points.

### A0

| Metric | Recorded-bolus baseline | Optimizer | Change |
| --- | ---: | ---: | ---: |
| Time in range (70–180 mg/dL) | 87.042% | 93.786% | +6.743 pp |
| Below 70 mg/dL | 8.863% | 4.930% | -3.934 pp |
| Below 54 mg/dL | 1.639% | 0.927% | -0.712 pp |
| Above 180 mg/dL | 4.095% | 1.285% | -2.810 pp |
| Above 250 mg/dL | 0.069% | 0.004% | -0.065 pp |
| Mean glucose | 114.183 mg/dL | 121.280 mg/dL | +7.098 mg/dL |
| Mean bolus per episode | 19.912 U | 16.034 U | -3.878 U |

### S3

| Metric | Recorded-bolus baseline | Optimizer | Change |
| --- | ---: | ---: | ---: |
| Time in range (70–180 mg/dL) | 87.042% | 93.893% | +6.851 pp |
| Below 70 mg/dL | 8.863% | 5.310% | -3.553 pp |
| Below 54 mg/dL | 1.639% | 0.950% | -0.689 pp |
| Above 180 mg/dL | 4.095% | 0.797% | -3.298 pp |
| Above 250 mg/dL | 0.069% | 0.002% | -0.067 pp |
| Mean glucose | 114.183 mg/dL | 117.599 mg/dL | +3.416 mg/dL |
| Mean bolus per episode | 19.912 U | 19.824 U | -0.088 U |

### R6 (3-seed mean)

| Metric | Recorded-bolus baseline | Optimizer | Change |
| --- | ---: | ---: | ---: |
| Time in range (70–180 mg/dL) | 87.042% | 93.891% | +6.849 pp |
| Below 70 mg/dL | 8.863% | 5.370% | -3.493 pp |
| Below 54 mg/dL | 1.639% | 0.991% | -0.648 pp |
| Above 180 mg/dL | 4.095% | 0.739% | -3.355 pp |
| Above 250 mg/dL | 0.069% | 0.002% | -0.067 pp |
| Mean glucose | 114.183 mg/dL | 117.051 mg/dL | +2.868 mg/dL |
| Mean bolus per episode | 19.912 U | 20.311 U | +0.399 U |

### Final side-by-side

| Metric | Recorded baseline | A0 optimizer | S3 optimizer | R6 optimizer |
| --- | ---: | ---: | ---: | ---: |
| Time in range (70–180 mg/dL) | 87.042% | 93.786% | 93.893% | 93.891% |
| Below 70 mg/dL | 8.863% | 4.930% | 5.310% | 5.370% |
| Below 54 mg/dL | 1.639% | 0.927% | 0.950% | 0.991% |
| Above 180 mg/dL | 4.095% | 1.285% | 0.797% | 0.739% |
| Above 250 mg/dL | 0.069% | 0.004% | 0.002% | 0.002% |
| Mean glucose | 114.183 mg/dL | 121.280 mg/dL | 117.599 mg/dL | 117.051 mg/dL |
| Mean bolus per episode | 19.912 U | 16.034 U | 19.824 U | 20.311 U |

### R6 seed robustness

| Metric | Seed 42 | Seed 123 | Seed 2026 | Mean ± SD |
| --- | ---: | ---: | ---: | ---: |
| Time in range (70–180 mg/dL) | 93.837% | 93.881% | 93.954% | 93.891 ± 0.059 |
| Below 70 mg/dL | 5.452% | 5.403% | 5.255% | 5.370 ± 0.103 |
| Below 54 mg/dL | 1.007% | 0.996% | 0.970% | 0.991 ± 0.019 |
| Above 180 mg/dL | 0.711% | 0.716% | 0.791% | 0.739 ± 0.045 |
| Above 250 mg/dL | 0.001% | 0.002% | 0.002% | 0.002 ± 0.001 |
| Mean glucose | 116.413 mg/dL | 116.851 mg/dL | 117.888 mg/dL | 117.051 ± 0.758 |
| Mean bolus per episode | 21.236 U | 20.455 U | 19.243 U | 20.311 ± 1.004 |
| Outcome negative EGP | 9.018% | 8.775% | 8.217% | 8.670 ± 0.411 |

### R6 and S3 versus A0

| Metric | S3 − A0 | R6 − A0 |
| --- | ---: | ---: |
| Time in range (70–180 mg/dL) | +0.107 pp | +0.105 pp |
| Below 70 mg/dL | +0.381 pp | +0.440 pp |
| Below 54 mg/dL | +0.023 pp | +0.063 pp |
| Above 180 mg/dL | -0.488 pp | -0.546 pp |
| Above 250 mg/dL | -0.002 pp | -0.002 pp |
| Mean glucose | -3.681 mg/dL | -4.230 mg/dL |
| Mean bolus per episode | +3.790 U | +4.277 U |
| Outcome negative EGP | +2.257 pp | +2.525 pp |

### Per-patient transfer versus A0

| Model | Patients with higher TIR | Patients with less time <70 | Patients with less time <54 |
| --- | ---: | ---: | ---: |
| R6 | 17/23 | 2/23 | 1/23 |
| R6-123 | 15/23 | 1/23 | 0/23 |
| R6-2026 | 16/23 | 2/23 | 2/23 |
| R6-42 | 14/23 | 1/23 | 0/23 |
| S3 | 15/23 | 2/23 | 1/23 |

All per-patient results, including R6 seed means, are saved in the CSV linked below.

## Reproduction of the original A0 results

The baseline stage independently recomputed each archived episode from committed glucose trajectories and applied interval inputs, then replayed all 3,950 eligible episodes in a batched equivalent RK4 solver. The archived table uses equal-weight patient means, so the episode-pooled rates differ. All five threshold metrics and total optimized dose match every archived complete episode. The delivered bolus at every five-minute boundary exactly reproduces the archived action in float32 for both arms, including all 3,950 completed A0 optimizer episodes. The largest pointwise glucose difference is 0.000414 mg/dL and episode mean differences are below 0.00015 mg/dL due to floating-point arithmetic. The original child#009 episode_003705 recorded arm failed at interval 267; it remains outside the matched population. The reference values reproduce at displayed precision.

| Metric | Historical recorded | Historical A0 | Current recorded | Current A0 |
| --- | ---: | ---: | ---: | ---: |
| Time in range (70–180 mg/dL) | 87.042% | 93.786% | 87.042% | 93.786% |
| Below 70 mg/dL | 8.863% | 4.930% | 8.863% | 4.930% |
| Below 54 mg/dL | 1.639% | 0.927% | 1.639% | 0.927% |
| Above 180 mg/dL | 4.095% | 1.285% | 4.095% | 1.285% |
| Above 250 mg/dL | 0.069% | 0.004% | 0.069% | 0.004% |

## Frozen configuration and outcome evaluation

The Phase 27 report selected S3 on forecast guardrails and R6 had the highest unconstrained forecast composite. The Phase 24 R6 rule and the Phase 21 F5 checkpoints for seeds 42, 123 and 2026 are verified against their archived hashes. All arms use the original 41 candidate doses (0–20 U by 0.5 U), 240-minute horizon, zero insulin-score weight, 4× low, 1× high and 10× severe-low glucose costs, terminal 30-minute penalty, hard minimum 54 mg/dL, minimum-dose tie rule, 15-minute persistent-high trigger at 180 mg/dL, 120-minute high reassessment and GRU refresh, uniform 15-minute assumed consumption, actual recorded consumed carbohydrate and basal for outcome steps, 70 kg and five RK4 substeps. Candidates only know outstanding announced meal mass and origin-held basal. A no-feasible selection retains the historical zero-dose fallback. The numerical 20 U bound is part of the archived experiment.

A0 is the common outcome evaluator for the recorded and all optimizer arms, with identical starting state and parameters per episode. Each arm receives only its own simulated glucose and applied inputs after initialization. A0 parameters refresh every 120 minutes from that arm's causally available history; evaluator state is carried continuously. S3/R6 candidate estimates are separate from outcome-state propagation. Their own active parameters refresh on the same schedule. Their candidate snapshot uses the frozen S3 Q2/gut EKF and repeated Q1 alignment with the latest available six-hour replay, driven by actual completed consumption rather than announced carbohydrate mass. Candidate states and postprocessing never modify the evaluator state. A0 candidates use the native continuing A0 simulator state as in the original optimizer.

The original local simglucose minute export contains CGM, simulated glucose and administered inputs, but no complete native joint physiology/sensor/pump state snapshots at all 3,950 matched daily boundaries. A few unrelated state-copy demonstrations do not cover this cohort. A verified independent native outcome simulator initialized identically for every archived episode was therefore unavailable. Reconstructing the original minute simulator with unknown state at each boundary would change the original evaluation conditions. This common A0 outcome study is useful for comparative policy behavior within one model, with self-evaluation bias for A0 and no independent physiological truth for counterfactual doses.

## Causal transfer of the forecasting components

Historical meal-response profiles, G2 timing evidence, C4 meal-size profiles, R4 residual samples and G5 gate feedback are cut off at each episode's original recorded start. Only previously completed original forecast/meal responses are eligible. The source dataset has constant basal within each patient at simulator precision and no recorded midnight boluses. The original G2 multiplier is frozen for the episode; C4's size-specific profile is chosen at each scheduled parameter refresh from currently available announced meal context. P15-G5 uses the frozen recorded residual evidence for the current simulated trend and the unchanged low/trend gates and historical confidence weights. Its proxy uses each candidate's known-now insulin and assumed meal inputs, with frozen A0+G2 parameters. R6 applies the original confidence-gated velocity rule to the same causal first 120-minute F5+S3 candidate trajectory. No ledger receives counterfactual prediction outcomes, no future true glucose is passed into candidate selection, and no original model was retrained. A preliminary implementation check froze the entire start-time correction; it was superseded to retain current meal and trend gating while keeping the historical evidence frozen. The final results exclusively use the revised causal-context transfer and the same frozen model rules, without adjusting coefficients or optimizer settings.

The inherited P15-G5 and R6 output corrections apply only to steps 1–24 (through 120 minutes); the remaining 24 steps are raw four-hour physical rollouts at the same fixed candidate parameter vector. R6's own envelope is exactly zero at 120 minutes. The P15 offset may remain nonzero there, so the handoff can cause a readout seam of at most the locked R4 cap (8 mg/dL). The offset is not extrapolated, re-injected into hidden states or carried into the terminal penalty after 120 minutes. Simulation-invalid candidates remain invalid. The unchanged hard minimum and score see the whole adapted candidate path. The correction-change counter measures how often this limited-horizon candidate score chooses a different dose from the same uncorrected physiological candidate grid at the same decision; it is a within-decision sensitivity diagnostic rather than a full independent policy rollout.

## Numerical validity and candidate diagnostics

| Model | Evaluations | Numerical rejections | Hard-minimum rejections | No feasible | 20 U selections | S3 fallback | Correction changed dose | Candidate negative EGP % |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A0 | 16,032 | 89,497 | 200,147 | 133 | 236 | 0 | 0 | 37.823 |
| S3 | 15,524 | 82,016 | 176,235 | 90 | 692 | 0 | 3,679 | 33.770 |
| R6-42 | 15,458 | 72,764 | 168,266 | 89 | 853 | 0 | 3,666 | 26.559 |
| R6-123 | 15,460 | 70,463 | 176,496 | 87 | 745 | 0 | 3,715 | 27.859 |
| R6-2026 | 15,542 | 77,285 | 182,764 | 96 | 615 | 0 | 3,676 | 29.407 |

| Model | Outcome negative EGP % |
| --- | ---: |
| recorded | 8.301 |
| A0 | 6.145 |
| S3 | 8.402 |
| R6-42 | 9.018 |
| R6-123 | 8.775 |
| R6-2026 | 8.217 |

The common outcome propagation rejects negative or nonfinite states and excludes incomplete episode pairs. 1 failed arm/episode record(s) are listed in the failures CSV. Candidate EGP frequency is calculated over finite candidate steps, including valid prefixes of subsequently rejected candidates. Outcome EGP is measured on the committed states (X3 > 1). The two metrics describe different models and denominators.

## Limitations and recommendation

R6 reduced candidate-model negative EGP frequency, while the common evaluator experienced more negative EGP than with A0. This illustrates why candidate-model physiological validity and the outcome evaluator must be reported separately. All three R6 seeds improved TIR and hyperglycemia relative to A0 but had higher time below 70 and 54 mg/dL. S3 has the highest three-model mean TIR by a very small margin, while A0 provides the lowest hypoglycemia and mean insulin exposure. The differences do not justify changing the dosing research reference on this dataset.

Relative to A0, the R6 seed mean changes TIR by +0.105 pp, below-70 by +0.440 pp, and below-54 by +0.063 pp. Ranking prioritizes the lower severe-low and low rates, then higher TIR. No candidate should replace a production or clinical dosing policy on these results. All patients are previously exposed development/validation virtual patients, including A0 training exposure. Testing patients are excluded. The exact authorized Padova hash mismatch (expected `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`, actual `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`) remains disclosed. The independent original physiology and sensor states needed for external outcome verification are unavailable for these paired starts.

## Reproduce and deliverables

Run `python run_phase28.py --stage baseline`, then `python run_phase28.py --stage research`, followed by `python report_phase28.py` in the existing research environment. The full archive replay was done before S3 and R6 evaluation. The original optimizer code and model source are unchanged. The research batch kernel uses the same equations, five one-minute substeps, negativity criteria and score formula, with native parity tests and whole-cohort A0 reproduction. The full prediction and research pytest suite passed 293 tests. The separately saved all-attempt diagnostic includes the excluded recorded-arm failure day and reproduces the original A0 16,040 evaluations and 236 upper-bound selections.

[Comparison tables](phase28/tables/) · [Equal-patient summary](phase28/summary_with_r6_mean.csv) · [Pooled summary](phase28/pooled_summary.csv) · [Per-patient metrics](phase28/per_patient_with_r6_mean.csv) · [Patient changes versus A0](phase28/per_patient_changes_vs_a0.csv) · [Matched episode metrics](phase28/matched_episode_metrics.csv) · [Seed mean/SD](phase28/r6_seed_mean_sd.csv) · [Candidate diagnostics](phase28/candidate_diagnostics.csv) · [All-attempt diagnostics](phase28/all_attempt_candidate_diagnostics.csv) · [Effective configuration](phase28/effective_configuration.json) · [Verification](phase28/verification.json) · [Failed arms](phase28/failures.csv) · [Archived A0 reproduction](phase28/archived_a0_reproduction.csv) · [A0 replay difference audit](phase28/baseline_replay_differences.csv) · [Interval parity](phase28/baseline_interval_parity.csv) · [Provenance](phase28/provenance.json).
