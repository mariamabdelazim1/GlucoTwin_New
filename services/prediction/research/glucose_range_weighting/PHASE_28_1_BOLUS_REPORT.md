# Phase 28.1 — Comprehensive bolus optimizer evaluation

**Recorded-dose fidelity by MAE: R6.** Highest within-model time-in-range improvement: **R6**. Highest optimized TIR: **R6**. Safety-prioritized simulated outcome ranking: **A0**, using less severe-low time, then less low time and higher TIR. These model-generated outcomes are self-evaluations and cannot establish clinical benefit.

## Comprehensive result table

The original Phase 28 cohort comprises 3,949 matched 24-hour episodes from 23 Padova development/validation patients. All ten model/arm combinations (A0 and S3 recorded/optimized plus three R6 seeds recorded/optimized) were attempted on the exact same episode IDs. There are 3,949 common-complete episodes across every arm and seed, with 23 patients. Equal-patient weighting averages each episode's metrics within patient, then weights each patient equally. R6 averages the three seeds after patient-level evaluation.

The actual dataset column is computed directly from original recorded CGM and recorded bolus, without physiological simulation. Each glucose comparison uses the original Phase 28 post-interval timestamps, t+5 through t+1440. The Padova export lacks the t+1440 closing CGM on 22 final patient-days. No value was imputed; all available timestamps are scored identically in every compared arm (287 target observations on those days). All daily dose totals and physiological diagnostics still cover 288 intervals. The independent full-288-step simulation reproduction is below. Daily variability is the population standard deviation of the available glucose points, with CV = 100 × SD / daily mean.

| Metric | Actual dataset | A0 recorded | A0 optimized | S3 recorded | S3 optimized | R6 recorded | R6 optimized |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Time in range (70–180 mg/dL) | 83.809% | 87.042% | 93.785% | 86.814% | 93.719% | 86.923% | 94.017% |
| Below 70 mg/dL | 9.454% | 8.863% | 4.930% | 8.902% | 5.449% | 8.074% | 5.084% |
| Below 54 mg/dL | 4.152% | 1.639% | 0.927% | 1.662% | 0.969% | 1.731% | 1.038% |
| Above 180 mg/dL | 6.737% | 4.095% | 1.285% | 4.284% | 0.832% | 5.004% | 0.899% |
| Above 250 mg/dL | 0.722% | 0.069% | 0.004% | 0.062% | 0.002% | 0.095% | 0.002% |
| Mean glucose | 119.381 mg/dL | 114.183 mg/dL | 121.280 mg/dL | 113.965 mg/dL | 117.550 mg/dL | 115.640 mg/dL | 117.924 mg/dL |
| Mean daily bolus | 19.912 U | 19.912 U | 16.034 U | 19.912 U | 19.746 U | 19.912 U | 20.450 U |
| Within-day glucose SD | 31.050 mg/dL | 24.085 mg/dL | 27.239 mg/dL | 24.412 mg/dL | 25.830 mg/dL | 25.174 mg/dL | 25.893 mg/dL |
| Within-day glucose CV | 26.120% | 20.863% | 22.703% | 21.201% | 22.323% | 21.511% | 22.339% |
| Matched episodes | 3,949 | 3,949 | 3,949 | 3,949 | 3,949 | 3,949 | 3,949 |

Actual dataset fixed original-cohort baseline (3,949 episodes) is available in `actual_dataset_summary.csv`. The aligned analysis uses 1,137,290 observed CGM timestamps in the common-complete population. The actual CGM trajectory is loaded only by the post-simulation scoring/plotting stage; it never enters the simulation executor.

## 1. Physiological simulation fidelity

Recorded-dose physiologic simulations are compared at identical timestamps with actual CGM. MAE, RMSE and bias are computed per day, then averaged within patient and across patients; positive bias denotes simulated overprediction. The R6 row averages seed-specific metrics and does not evaluate a seed-averaged trajectory.

| Recorded-dose trajectory metric | A0 | S3 | R6 |
| --- | ---: | ---: | ---: |
| Trajectory MAE | 20.278 mg/dL | 20.144 mg/dL | 19.777 mg/dL |
| Trajectory RMSE | 25.589 mg/dL | 25.376 mg/dL | 24.884 mg/dL |
| Trajectory bias | -5.198 mg/dL | -5.416 mg/dL | -3.741 mg/dL |
| Time in range (70–180 mg/dL) Δ vs actual | +3.233 pp | +3.005 pp | +3.113 pp |
| Below 70 mg/dL Δ vs actual | -0.590 pp | -0.551 pp | -1.380 pp |
| Below 54 mg/dL Δ vs actual | -2.513 pp | -2.490 pp | -2.421 pp |
| Above 180 mg/dL Δ vs actual | -2.643 pp | -2.454 pp | -1.734 pp |
| Above 250 mg/dL Δ vs actual | -0.653 pp | -0.660 pp | -0.627 pp |

R6 had the lowest recorded-dose trajectory MAE; R6 had the lowest recorded-dose RMSE. The complete fidelity CSV also reports glucose mean, daily bolus and variability changes versus actual CGM.

## 2. Optimizer effectiveness within each simulator

This comparison isolates the dose-policy change under the same model and original prehistory. Values are optimized minus recorded simulation. They quantify simulated optimizer benefit within that physiology and can be inflated by the model's own scoring assumptions.

| Metric | A0 | S3 | R6 |
| --- | ---: | ---: | ---: |
| Time in range (70–180 mg/dL) | +6.743 pp | +6.905 pp | +7.094 pp |
| Below 70 mg/dL | -3.934 pp | -3.454 pp | -2.990 pp |
| Below 54 mg/dL | -0.711 pp | -0.693 pp | -0.693 pp |
| Above 180 mg/dL | -2.810 pp | -3.452 pp | -4.104 pp |
| Above 250 mg/dL | -0.065 pp | -0.060 pp | -0.092 pp |
| Mean glucose | +7.097 mg/dL | +3.585 mg/dL | +2.284 mg/dL |
| Mean daily bolus | -3.878 U | -0.166 U | +0.538 U |
| Within-day glucose SD | +3.154 mg/dL | +1.418 mg/dL | +0.719 mg/dL |
| Within-day glucose CV | +1.841 pp | +1.122 pp | +0.828 pp |

R6 had the largest TIR gain. A0 achieved the largest reduction in time below 70 mg/dL and A0 the largest reduction below 54 mg/dL. The comparison evaluates each model on its own restarted daily simulation and the same exogenous events.

## 3. Optimized simulations compared with actual dataset

These differences combine recorded-dose simulation error and modeled dose-policy change. They are not a measured treatment effect. The actual baseline is fixed for all models at the same observation timestamps.

| Metric | A0 | S3 | R6 |
| --- | ---: | ---: | ---: |
| Time in range (70–180 mg/dL) | +9.976 pp | +9.910 pp | +10.208 pp |
| Below 70 mg/dL | -4.524 pp | -4.005 pp | -4.370 pp |
| Below 54 mg/dL | -3.225 pp | -3.183 pp | -3.114 pp |
| Above 180 mg/dL | -5.452 pp | -5.905 pp | -5.838 pp |
| Above 250 mg/dL | -0.718 pp | -0.720 pp | -0.720 pp |
| Mean glucose | +1.900 mg/dL | -1.831 mg/dL | -1.457 mg/dL |
| Mean daily bolus | -3.878 U | -0.166 U | +0.538 U |
| Within-day glucose SD | -3.811 mg/dL | -5.220 mg/dL | -5.157 mg/dL |
| Within-day glucose CV | -3.417 pp | -3.797 pp | -3.781 pp |

## 4. R6 seed robustness

| Seed | Dose mode | TIR | Below 70 | Below 54 | Above 180 | Mean daily bolus | Trajectory MAE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 42 | recorded | 86.985% | 7.632% | 1.666% | 5.384% | 19.912 U | 19.578 mg/dL |
| 42 | optimized | 94.158% | 4.862% | 0.992% | 0.981% | 21.493 U | 24.953 mg/dL |
| 123 | recorded | 87.700% | 7.369% | 1.401% | 4.931% | 19.912 U | 19.662 mg/dL |
| 123 | optimized | 94.258% | 4.918% | 1.020% | 0.824% | 20.599 U | 25.158 mg/dL |
| 2026 | recorded | 86.083% | 9.220% | 2.126% | 4.696% | 19.912 U | 20.091 mg/dL |
| 2026 | optimized | 93.636% | 5.471% | 1.102% | 0.893% | 19.258 U | 24.976 mg/dL |

Optimized trajectory MAE against actual CGM is descriptive and is not a measure of counterfactual forecast accuracy. See `r6_seed_mean_sd.csv` for means, sample SD and paired changes across seeds.

## Original A0 reproduction

Before the new simulations the shared batched solver replayed all original matched A0 recorded and optimized days. Every interval dose exactly reproduced the historical archived dose in float32 and every episode reproduced all five original range percentages on the full 288-step grid. The aligned table may differ in the last decimal from historical A0 because it omits the 22 unavailable observed CGM endpoints for every compared arm. The following table restores the complete 288 simulated boundaries and reproduces the Phase 28 reference.

| Metric | Historical A0 recorded | Current A0 recorded | Historical A0 optimized | Current A0 optimized |
| --- | ---: | ---: | ---: | ---: |
| Time in range (70–180 mg/dL) | 87.042% | 87.042% | 93.786% | 93.786% |
| Below 70 mg/dL | 8.863% | 8.863% | 4.930% | 4.930% |
| Below 54 mg/dL | 1.639% | 1.639% | 0.927% | 0.927% |
| Above 180 mg/dL | 4.095% | 4.095% | 1.285% | 1.285% |
| Above 250 mg/dL | 0.069% | 0.069% | 0.004% | 0.004% |
| Mean glucose | 114.183 mg/dL | 114.183 mg/dL | 121.280 mg/dL | 121.280 mg/dL |
| Mean daily bolus | 19.912 U | 19.912 U | 16.034 U | 16.034 U |

## Model-specific outcome simulation and unchanged optimizer

All models start from identical recorded 24-hour prehistory and the observed origin CGM. Within a model the recorded and optimized arms have bitwise identical initial states and parameter vectors (verified for each episode). A0 uses the native six-hour replay with repeated Q1 alignment. S3 and the F5-based R6 variants derive their own C4 gastric time, initialize their hidden Q2/gut states with the locked S3 EKF, and carry their own physiological state continuously. At each original 120-minute refresh the active parameters are estimated from the arm's own generated glucose and applied doses, with causal meal context updating the frozen C4 multiplier. The refresh updates parameters without resetting the physical state. No observed CGM enters either arm after initialization. Future recorded bolus inputs are zeroed for optimized arms; only the recorded arm sees its scheduled original bolus. Both receive recorded basal and consumed carbohydrate at the current interval. There are 288 five-minute opportunities for decision evaluation, with the same meal and 15-minute persistent-high trigger and 120-minute reassessment logic. Realized high-glucose events can occur at different boundaries in different simulated arms.

The exact original 41-dose search, 0–20 U in 0.5 U ticks, 240-minute horizon, zero insulin-score penalty, low/high/severe-low cost, terminal window, hard 54 mg/dL feasibility rejection, smallest-dose tie rule, origin-held basal, uniform assumed 15-minute meal consumption and no-feasible zero-dose fallback are preserved. Model-specific S3 candidate snapshots use the latest available simulated six-hour replay at each decision, with no change to the physical outcome state. Historical gastric profiles, R4 residual evidence and G5 feedback are frozen at each original episode origin, and gates use only current simulated history and the candidate's known inputs. No ledger learns from hypothetical outcomes. The P15-G5 and R6 prediction-layer corrections are applied to the candidate readout only through 120 minutes. The remaining 125–240 minute candidate values come from the same physical rollout. R6's own envelope is exactly zero at 120 minutes; the inherited P15 offset can create the same bounded handoff as Phase 28. Neither correction updates physical compartments or acts as a generated CGM observation. R6 recorded outcomes are its frozen F5+C4+S3 physiological backbone; R6 optimized outcomes use that same backbone and the frozen R6/G5 candidate readout. This preserves the supported physiological components without creating a new feedback dynamics equation.

No common A0 outcome simulator is used for S3 or R6. A0 inference is still required by the transferred historical G2/G5 candidate reference, which contributes no committed outcome glucose or state for S3 or R6. The actual dataset outcomes were fixed separately from these counterfactual daily simulations. The original Padova source has constant known basal at simulator precision and no midnight recorded boluses; the exact original dataset hash disclosure is preserved (checkpoint expects `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`; local dataset `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`).

## Numerical validity, per-patient results, and limitations

| Arm | Attempted | Completed | Numerical candidate rejections | Hard-minimum rejections | No feasible | Initial S3 fallbacks | Candidate S3 fallbacks | Outcome negative EGP % |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A0_recorded | 3,949 | 3,949 | 0 | 0 | 0 | 0 | 0 | 8.301 |
| A0_optimized | 3,949 | 3,949 | 89,497 | 200,147 | 133 | 0 | 0 | 6.145 |
| S3_recorded | 3,949 | 3,949 | 0 | 0 | 0 | 0 | 0 | 8.296 |
| S3_optimized | 3,949 | 3,949 | 83,938 | 176,575 | 103 | 0 | 0 | 8.340 |
| R6-42_recorded | 3,949 | 3,949 | 0 | 0 | 0 | 0 | 0 | 4.249 |
| R6-42_optimized | 3,949 | 3,949 | 77,217 | 175,374 | 104 | 0 | 0 | 5.521 |
| R6-123_recorded | 3,949 | 3,949 | 0 | 0 | 0 | 0 | 0 | 4.184 |
| R6-123_optimized | 3,949 | 3,949 | 72,571 | 180,267 | 100 | 0 | 0 | 5.422 |
| R6-2026_recorded | 3,949 | 3,949 | 0 | 0 | 0 | 0 | 0 | 4.883 |
| R6-2026_optimized | 3,949 | 3,949 | 81,247 | 181,716 | 111 | 0 | 0 | 5.262 |

There are 0 numerical failure records; complete episodes are required for all paired results. Outcome negative EGP is X3 > 1 over the 288 committed physical steps; invalid/nonfinite or negative states cause numerical failure, not forced valid output. Candidate numerical and hard-minimum rejects, no-feasible fallbacks, dose-grid boundary selections and candidate-model negative EGP are saved in the diagnostics CSV. Patient-level metrics and paired changes, including all seeds, are saved separately. The original cohort was used for development and validation in earlier phases; final testing patients were excluded. A0 prior training exposure, repeated development/validation use and the authorized research-only dataset hash mismatch remain limitations. The actual observed CGM can establish recorded-dose fidelity but gives no ground-truth glucose under a hypothetical optimized dose. Each model chooses doses using its own forecast, then simulates their effects using the same physiological model. This self-evaluation bias means cross-model counterfactual outcomes are not independent evidence of safety or clinical benefit.

The primary safety-oriented simulated ranking is A0, while R6 has the highest optimized TIR and R6 best matches the measured recorded-dose trajectory by MAE. These distinct objectives select different models. Compared with A0 optimized, R6 raises simulated TIR by 0.232 pp while increasing time below 70 by 0.154 pp and time below 54 by 0.111 pp. All three physiological models understate actual severe-low exposure under recorded doses, particularly the 4.152% observed versus roughly 1.6–1.7% simulated. This recorded-dose fidelity gap matters when interpreting apparently favorable optimized outcomes. The offline results do not support integrating a dosing model into production on this evidence.

## Example patient-days

Examples were chosen by fixed patient/date (January 8, 2027, one validation patient per age group), with seed 42 predeclared for the R6 trace; if an episode was unavailable the closest complete day was used. All plots use identical timestamps, actual CGM, recorded-dose and optimized glucose, and their corresponding bolus deliveries.

- adolescent#003: [PNG](phase28_1/figures/adolescent_003_20270108.png) · [PDF](phase28_1/figures/adolescent_003_20270108.pdf)
- adult#003: [PNG](phase28_1/figures/adult_003_20270108.png) · [PDF](phase28_1/figures/adult_003_20270108.pdf)
- child#003: [PNG](phase28_1/figures/child_003_20270108.png) · [PDF](phase28_1/figures/child_003_20270108.pdf)

## Deliverables and reproducibility

Run `python run_phase28_1.py` followed by `python report_phase28_1.py` in the original research environment. The shared offline Phase 28 runner retains its legacy defaults; Phase 28.1 explicitly requests model-specific outcome propagation. Original optimizer configuration, model checkpoints, production behavior and dataset are untouched. Detailed local raw trajectories are regenerated under the ignored `outputs/phase28_1` directory. All 295 automated prediction and research tests passed. Paired initialization, origin Q1 and all 11 scheduled refreshes were verified on the entire matched population.

[Comprehensive CSV](phase28_1/comprehensive_comparison.csv) · [Actual dataset baseline](phase28_1/actual_dataset_summary.csv) · [Fidelity](phase28_1/recorded_simulation_fidelity.csv) · [Within-model optimizer change](phase28_1/optimizer_effectiveness.csv) · [Optimized minus actual](phase28_1/optimized_vs_actual_dataset.csv) · [Matched episode results](phase28_1/matched_episode_metrics.csv) · [Patient results](phase28_1/per_patient_results.csv) · [Patient changes](phase28_1/per_patient_changes.csv) · [Seed variability](phase28_1/r6_seed_mean_sd.csv) · [A0 reproduction](phase28_1/a0_reproduction.csv) · [Failures](phase28_1/failures.csv) · [Candidate diagnostics](phase28_1/candidate_diagnostics.csv) · [Initialization audit](phase28_1/initialization_checks.csv) · [Verification](phase28_1/verification.json) · [Frozen configuration](phase28_1/effective_configuration.json) · [Provenance](phase28_1/provenance.json).
