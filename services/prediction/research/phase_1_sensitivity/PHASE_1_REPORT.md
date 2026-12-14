# Phase 1 — Sensitivity and Practical Identifiability

## Decision summary

The present evidence does **not** justify deleting or fixing any of the seven GRU outputs. All seven have measurable influence, and fixing any one to its physiological nominal value degraded validation performance. At the same time, the model does not extract seven equally independent directions from the glucose trajectory: the pooled Jacobian is numerically full rank, but its entropy effective rank falls from about 2.8 at 2 hours to about 2.0 at 48 hours. In particular, `si1` and `si2` are individually influential but poorly separable.

The safest Phase 2 baseline is therefore to retain all seven outputs, add regularization aimed at weak/collinear directions, and prototype a shared insulin-sensitivity multiplier with small parameter-specific residuals. `tmax_i` and `tmax_g` should remain independent. No production change is made by this phase.

## Scope and integrity

- Repository state at execution: branch `onboarding-redesign`, base commit `afc4e3f`.
- Frozen checkpoint: `services/prediction/baseline/model.pt`, SHA-256 `0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac`.
- Dataset actual SHA-256: `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`; expected historical SHA-256: `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`.
- The exact Phase 0.5 restricted dataset-hash override and all remaining compatibility checks were reused.
- Development was exploratory (17 patients, 136 episodes); validation was confirmatory (6 patients, 48 episodes); test was not loaded for selection or analysis.
- Seed was 42. Each selected episode has 24 hours of GRU history, six hours of physiological replay, Q1 alignment, and 48 hours of future recorded basal, bolus, and consumed carbohydrate inputs. No future CGM correction or parameter refresh was used.
- Production code, checkpoint, dataset, physiological equations, parameter bounds, inference behavior, and bolus/basal optimizers were not modified.

## Reproduction gate

The unmodified research path was compared to the native stateful prediction path before perturbation. Maximum and mean absolute differences were both `0.0 mg/dL`. Repeated zero-perturbation trajectories also differed by `0.0 mg/dL`, within the predeclared `1e-4 mg/dL` tolerance. The gate passed.

## Episode sampling and conditions

A deterministic, patient-balanced selection chose at most eight eligible origins per patient and deliberately covered available physiological conditions. Eligibility required uninterrupted five-minute source coverage for the 24-hour history and 48-hour future.

Conditions were defined at the forecast origin:

- fasting: no consumed carbohydrate and no bolus in the preceding four hours;
- overnight: origin hour 00:00–05:59;
- post-meal: consumed carbohydrate in the preceding two hours;
- recent bolus: bolus insulin in the preceding two hours;
- basal-dominated: the fasting definition (no meal or bolus in four hours);
- starting low/normal/high: CGM `<70`, `70–180`, or `>180 mg/dL`;
- basal low/middle/high: global development/validation basal-rate tertiles.

Categories overlap by design. Counts and patient coverage are in `results/condition_sample_counts.csv`; all exclusions and chosen origins are retained in `results/eligible_episode_candidates.parquet` and `results/selected_episodes.csv`.

## Local and normalized sensitivity

The table reports mean absolute central log sensitivity, `|dG/dlog(theta)|`, using recomputed initialization. These are sensitivity magnitudes, not evidence that changing the parameter improves CGM agreement.

| Parameter | Development 120 min | Validation 120 min | Development 48 h | Validation 48 h |
|---|---:|---:|---:|---:|
| si1 | 25.40 | 25.42 | 75.75 | 80.82 |
| tmax_i | 22.06 | 27.08 | 30.61 | 34.29 |
| tmax_g | 22.87 | 24.16 | 33.71 | 35.52 |
| f01 | 19.02 | 23.44 | 60.61 | 80.27 |
| si3 | 19.25 | 21.08 | 60.42 | 71.13 |
| si2 | 19.06 | 19.94 | 68.94 | 72.93 |
| egp0 | 14.21 | 19.09 | 47.10 | 67.21 |

Thus, `si1`, `tmax_i`, and `tmax_g` lead at two hours. At 48 hours the insulin sensitivities and `f01` dominate, with `egp0` also material; the absorption timing parameters remain influential but are no longer dominant.

All requested ±1%, ±5%, ±10%, and ±20% OAT perturbations remained within the existing bounds. The CSV records requested and actual changes explicitly. Central ±1% versus ±5% estimates differed by roughly 0.06–0.37% in median relative terms. Selected autograd comparisons differed from finite differences by less than 0.03% mean relative error for every parameter.

Dimensionless elasticity uses `max(|G|, 20 mg/dL)` in the denominator. Simulation used float32 and the production constraints, which explains the remaining small finite-difference/autograd discrepancies.

## Initialization versus direct forecast effects

At 120 minutes, recomputing the replay/aligned state amplified development sensitivity for `si1`, `si2`, and `si3` by factors 1.32, 1.57, and 1.60 relative to cloning the original state. It reduced `tmax_i` sensitivity to 0.62 of the fixed-state value. `egp0` and `f01` were nearly unchanged. By 48 hours, ratios were near one for every parameter except `tmax_i` (0.78). Historical replay and Q1 alignment therefore matter principally to short-horizon SI and insulin-timing interpretations.

## Condition-specific findings

- In development fasting/overnight episodes (n=53), the 120-minute leaders were `egp0` (21.12), `f01` (19.02), and `tmax_g` (16.10). Validation (n=24) confirmed `egp0` (26.72) and `f01` (23.49).
- Post-meal development episodes (n=53) were led by `si1` (39.83), `tmax_i` (39.12), and `tmax_g` (31.67). Validation (n=14) put `tmax_i` first (61.46), then `si1` (50.63).
- Recent-bolus results were almost identical: validation `tmax_i` 64.00 and `si1` 52.73.
- Basal-dominated validation episodes (n=19) were led by `egp0` (30.26) and `f01` (24.74).
- High-start validation episodes (n=6) were especially sensitive to `tmax_i` (74.00) and `si1` (63.95). The low/high strata are small and should be treated as directional evidence only.

## GRU-output correlation versus sensitivity similarity

Strong GRU output correlations persisted after patient centering. Examples include development centered `f01`–`si1` Pearson 0.957, `si3`–`tmax_i` -0.948, and `f01`–`si3` 0.922; validation showed the same broad pattern. Pearson, Spearman, all-observation, within-patient, between-patient, and patient-centered results are all saved.

The physiological sensitivity vectors are a different object. At 24 hours, development cosine similarities included `si1`–`si2` 0.974, `f01`–`si3` 0.948, and `egp0`–`f01` -0.938. These aligned or opposing model effects, together with SVD and compensation experiments, support practical non-separability more directly than GRU-output correlation alone.

## Practical identifiability

The Jacobian columns are derivatives with respect to shared log-multiplicative corrections. For pooled analyses, each episode retains its own absolute GRU output; only the proposed correction is shared. The information matrix is `JᵀWJ` with a reference independent noise standard deviation of `10 mg/dL`, normalized by observation count. This is a sensitivity-based information matrix, not calibrated statistical uncertainty. Overlapping windows and temporal correlation make raw observation counts optimistic, so conclusions emphasize spectra and cross-split stability.

| Horizon | Dev rank at 1e-2 | Val rank at 1e-2 | Dev entropy rank | Val entropy rank | Dev condition | Val condition |
|---:|---:|---:|---:|---:|---:|---:|
| 2 h | 7 | 7 | 2.82 | 2.84 | 21.63 | 21.24 |
| 4 h | 7 | 7 | 2.82 | 2.89 | 20.00 | 22.52 |
| 6 h | 7 | 7 | 2.67 | 2.73 | 20.59 | 25.16 |
| 12 h | 7 | 7 | 2.38 | 2.32 | 24.83 | 31.33 |
| 24 h | 7 | 7 | 2.16 | 2.10 | 28.35 | 36.98 |
| 48 h | 7 | 7 | 2.05 | 2.01 | 30.73 | 40.97 |

The pooled matrix is numerically rank seven at all tested thresholds (`1e-2`, `1e-3`, and `1e-4`), but information is concentrated in only about two to three effective directions. Individual episodes are much weaker: median development rank at `1e-2` rises from 3 at 2 hours to 5.5 at 48 hours and has very large early condition numbers. Patient-shared analyses reach median rank 6 at two hours and 7 thereafter.

At 24 hours, development variance-inflation factors were about 107 (`si1`), 103 (`si2`), 26 (`f01`), 16 (`si3`), 12 (`egp0`), 3.7 (`tmax_i`), and 3.6 (`tmax_g`). Validation is consistent. `tmax_i` and `tmax_g` are the best independently distinguishable. `si1` and `si2` are the least, despite their high sensitivity. The weakest long-horizon singular direction is dominated by opposing `si1` and `si2` changes. This is practical, not structural, identifiability evidence.

## Compensation experiments

Five-by-five bounded grids were run for the six requested pairs plus the discovered `si1`–`si2` pair, using representative development and validation episodes.

| Pair and nonzero perturbation | Dev 48-h mean absolute trajectory change | Val 48-h change |
|---|---:|---:|
| si1 +10%, si2 -10% | 1.40 mg/dL | 1.50 mg/dL |
| f01 +10%, si3 -10% | 1.69 | 2.86 |
| si2 +10%, si3 -10% | 2.89 | 2.98 |
| f01 -10%, si2 +10% | 3.18 | 3.62 |
| egp0 +10%, si2 +10% | 3.95 | 4.99 |
| f01 +10%, tmax_i +10% | 6.01 | 7.44 |
| si1 +10%, tmax_i +10% | 6.82 | 8.18 |

The strongest reproducible flat direction is `si1` versus `si2`, followed by `f01` versus `si3`.

## Global screening

A Morris-style one-at-a-time screening used one deterministic base point per patient. The local design sampled a ±20% log neighborhood with an approximately 10% step. At 24 hours, development `mu*` ranked `si1` 73.53, `si3` 65.28, `si2` 64.17, `f01` 59.84, `egp0` 49.35, `tmax_i` 16.47, and `tmax_g` 10.78; validation broadly confirmed the separation between long-horizon metabolic and timing parameters.

The originally attempted independent log-uniform full-hard-bound design produced invalid physiological trajectories and was rejected explicitly. Its replacement sampled independently over the development 5th–95th log-percentile range expanded by 25% and clipped to hard bounds. Even then, broad validation had as few as 4/6 valid trajectories for some effects (development minimum 14/17). Results and failed-candidate counts are reported, but broad-range rankings are less reliable. Sobol indices were not run because the representative Morris analysis already encountered substantial invalid regions and the priority experiments were completed.

## Parameter fixing ablations

Values below are changes in trajectory MAE relative to the original model; positive is worse. Population medians were selected from development only. Patient medians use at least ten strictly earlier parameter estimates (46/48 validation episodes eligible).

| Parameter | Nominal: val 120m / 48h | Dev-population median: val 120m / 48h | Historical median: val 120m / 48h |
|---|---:|---:|---:|
| si1 | +2.304 / +10.623 | +1.523 / +8.421 | +0.412 / -2.788 |
| si2 | +10.424 / +20.268 | +3.137 / +20.336 | +0.869 / -3.991 |
| si3 | +5.464 / +4.852 | +2.737 / +9.867 | +0.661 / -2.397 |
| tmax_i | +2.601 / +0.363 | +1.081 / -1.886 | +0.363 / -0.387 |
| tmax_g | +2.170 / +1.509 | +1.715 / +2.591 | -0.422 / +0.248 |
| egp0 | +3.880 / +14.473 | -0.875 / -0.738 | -0.088 / +1.137 |
| f01 | +5.522 / +13.352 | +4.171 / +11.941 | +0.786 / -3.666 |

No parameter met the development rule of at most `0.5 mg/dL` degradation at 120 minutes and `1.0 mg/dL` at 24 hours, so no simultaneous fixed subset was selected. Population-median `egp0` improved validation but worsened development (+1.046 at 120 minutes, +3.981 at 48 hours), so it is not a robust fixing decision. Historical medians show calibration promise, particularly at long horizons, but short-horizon tradeoffs and inference-time-ablation limitations prevent an architectural conclusion.

## Grouping experiment

Projecting the three current SI outputs onto one common multiplier relative to a development reference changed validation MAE by +0.284 mg/dL at 120 minutes, +0.399 at 4 hours, +0.177 at 24 hours, and +0.423 at 48 hours. Development changes were +0.149, +0.374, +0.852, and +0.915. This is promising compression evidence, but the multiplier was derived from all three current outputs and does not show that a retrained single-output head would retain performance. Using `si2` alone as the anchor was materially worse. A patient-historical multiplier improved long-horizon MAE but worsened short-horizon MAE by about 3 mg/dL.

## Final answers and Phase 2 recommendations

1. **Do we need all seven independent outputs now?** Keep all seven for the production baseline. Evidence supports investigating fewer effective SI degrees of freedom, but does not support deleting an output or fixing one yet.
2. **How many directions are supported?** Seven pooled numerical directions are detectable; only about 2.0–2.9 are information-dominant, depending on horizon. Individual episodes support roughly 3–5.5 directions at the `1e-2` threshold.
3. **Most identifiable:** `tmax_g` and `tmax_i`; then `egp0`/`si3` depending on horizon. **Least identifiable:** `si1` and `si2`, followed by `f01`.
4. **Most important at 120 minutes:** `si1`, `tmax_i`, and `tmax_g`, with the ordering condition-dependent. **At 48 hours:** `si1`, `f01`, `si2`, and `si3`, followed by `egp0`.
5. **Phase 5 calibration priorities:** bounded corrections for the SI group, then `f01`/`si3` and `egp0`; retain strong priors because these are compensating directions. Timing parameters are lower priority but more independently observable.
6. **Phase 2 experiments:** retain the seven-output baseline; add population-prior/weak-direction regularization; prototype a shared SI multiplier plus small regularized SI-specific residuals; compare against a pure shared multiplier and independent heads; keep `tmax_i` and `tmax_g` independent; evaluate condition- and horizon-stratified losses; require development selection and untouched validation confirmation. Do not fix `egp0` based on its validation-only gain.

The full classification is in `results/parameter_recommendations.csv`.

## Limitations and incomplete experiments

- The broad full-bound global design failed because many sampled combinations produced invalid trajectories; the narrowed empirical design still had explicit failures, especially in validation.
- Sobol analysis was not run; Morris-style screening was completed instead.
- Compensation grids used a representative episode per patient, not every selected episode.
- Global screening used one base episode per patient.
- Low- and high-start strata are small.
- Information weighting ignores temporal correlation; overlapping episodes also reduce effective independent information.
- The physiological simulator uses fixed 70 kg weight as inherited by this pipeline.
- Parameter-fixing and grouping studies are inference-time ablations, not substitutes for retraining.
- Recorded-input long replay measures sensitivity under observed basal/bolus/carbohydrate inputs; it cannot establish counterfactual treatment accuracy and makes no insulin recommendation.

## Reproduction

From the repository root:

```bash
/opt/anaconda3/bin/python services/prediction/research/phase_1_sensitivity/scripts/smoke_test.py
/opt/anaconda3/bin/python services/prediction/research/phase_1_sensitivity/scripts/run_phase1.py
```

The final full run took 208.38 seconds. Configuration, environment, hashes, selected episodes, numerical outputs, figure source data, and logs are stored in this directory. Large caches, Jacobians, logs, and figures are intentionally Git-ignored according to `.gitignore`; compact result tables and the report remain suitable for version control.
