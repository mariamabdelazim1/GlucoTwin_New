# Phase 2B–2D — Regularization, SI Reparameterization, and Comparative Evaluation

## Executive summary

All required model families trained successfully, but no experimental architecture provides convincing evidence for replacing the current production checkpoint. The matched seven-output training control (A1) improved slightly over the frozen A0 reference. Development-selected weak-direction regularization (B2, `lambda=1e-4`) was numerically indistinguishable from A1 on validation. Population-only B1 and combined B3 produced small single-seed improvements, but were not the locked development winner and lack the required three-seed confirmation. They remain follow-up hypotheses, not selected models.

Reducing the head to five coordinates with a shared insulin-sensitivity multiplier (C) improved numerical conditioning by construction but degraded mean 120-minute validation MAE by 2.68% relative to A1, 24-hour open-loop MAE by 3.20%, and 48-hour MAE by 3.02%. It also reduced 120-minute hypoglycemia recall from 11.9% to 3.6%. Adding two zero-sum SI residual coordinates (D1) did not recover A1 performance. Consequently, production should retain A0 unchanged, and the seven-output architecture should remain the research baseline.

## Motivation and Phase 1 evidence

Phase 1 found high 24-hour validation VIFs for `si1` (129.79) and `si2` (120.76), an effective information rank of about 2.01 at 48 hours, and strong `si1`/`si2` compensation. It also showed that projecting current SI outputs onto one multiplier changed validation MAE only modestly. Those results motivated, but did not prove, that regularization or shared SI would help after retraining.

The Phase 1 `parameter_recommendations.csv` prose gives an approximately 19.7 VIF for `si3`. The authoritative raw `parameter_identifiability.csv` validation 24-hour value is **16.022572**. Phase 1 artifacts were not edited.

## Existing pipeline audit

The inherited network is a two-layer 64-unit GRU over four inputs (`cgm_mg_dl`, basal U/hour, bolus U/interval, and announced carbohydrate g/interval). Twenty-four hours are pooled into 15-minute bins, the current observation is appended, and final/mean GRU encodings feed a 64-unit SiLU head. Seven logits map differentiably into fixed log-space hard bounds.

The simulator is a ten-state, float32 RK4 implementation with five substeps per five-minute interval. The verified parent objective is:

`L_original = 0.5 mean(((Ghat-G)/50)^2) + 0.5 Huber(Ghat/50,G/50) + 1e-4 mean(log(theta/nominal)^2)`.

Existing regularization is GRU dropout 0.1, AdamW weight decay `1e-5`, and the nominal prior above. Phase 2 retains all three. The exact current high-glucose fine-tuning implementation is missing: checkpoint metadata says `high_weight=2.0`, while the source header says 1.25×. Therefore Phase 2 uses the independently verified parent objective consistently for A1 and every candidate; it does not claim exact reproduction of that missing training loop.

No detach, NumPy conversion, hard clipping, or `no_grad` context breaks training gradients. All trainable heads had finite gradients through the simulator. The finite-difference/autograd relative discrepancy was 0.022% on the checked output bias.

## Data, leakage controls, and references

- Development: 17 patients, 2,176 patient-balanced training windows (128 each).
- Inner development selection: four patient-disjoint patients and 512 windows; 13 patients and 1,664 windows for screening training.
- Locked validation: six patients, 1,425 forecast origins (256 for five patients and all 145 eligible origins for `child#003`), and 48 matched 48-hour episodes (eight each). Patient-macro metrics prevent the shorter patient from being underweighted in primary comparisons.
- Test: zero patients, episodes, or windows loaded.

The original patient split, features, units, preprocessing, 289-row input history, five-minute step, replay initialization, and future-input semantics are preserved. References, scales, covariance, and weak directions use development only. The current checkpoint was previously selected using the six validation patients, so they are confirmatory but not completely unseen.

Patient-balanced empirical log references range from geometric means 0.003214 (`si1`), 0.000284 (`si2`), and 0.027812 (`si3`) to 102.46 minutes (`tmax_i`). They describe the existing GRU distribution, not physiological ground truth. Statistics include median, geometric mean, MAD, log SD/IQR, covariance, and within/between-patient variation.

## Experimental architectures and penalties

### A0 and A1

A0 is the untouched production checkpoint. A1 preserves its seven-output architecture and the verified original objective, warm-started from A0 under the matched Phase 2 protocol.

### Population regularization (B1)

For development reference center `mu` and robust scale `sigma=max(IQR/1.349,0.05)`:

`z_j = (log(theta_j)-mu_j)/sigma_j`, and `L_population = mean(z_j^2)`.

The inherited `1e-4` nominal prior remains present and is reported separately; B1 is an additional empirical population term, not an accidental duplicate.

### Weak-direction regularization (B2/B3)

Development Jacobians use equal episode weighting and fixed 2/4/6/12/24/48-hour endpoints so longer horizons do not dominate by row count. With `F=J^T J / (10 mg/dL)^2`, eigenvalue ratios `q_k`, bounded weak weights are `w_k=clip((0.25-q_k)/0.25,0,1)`. Then:

`L_weak = mean(delta^T V diag(w) V^T delta)`, where `delta=log(theta)-mu`.

No unstable inverse eigenvalue is used. B3 combines B1 and B2. Observation-only conditioning and penalty conditioning are kept conceptually separate.

### Shared SI (C)

C predicts five independent quantities: one bounded multiplier plus `tmax_i`, `tmax_g`, `egp0`, and `f01`. It reconstructs `si_j=reference_j*m`. The multiplier range is the nonempty intersection of all three individual hard-bound-derived ranges, and a sigmoid maps directly into its log interval. No independent clipping can break the shared relationship.

### Shared SI with residuals (D0/D1/D2)

Two orthonormal contrasts produce three exactly zero-sum residuals:

`log(si_j)=log(reference_j)+s+r_j`, with `r1+r2+r3=0`.

Residual logits are bounded; their realized values determine a feasible shared interval, and a sigmoid maps `s` inside that interval. Thus every SI remains within its original bound without an unconstrained eighth output. `L_residual=mean(r1^2+r2^2+r3^2)`. D0 has zero added penalty, D1 adds the selected residual penalty, and D2 also adds selected Phase 2B regularization in physical log coordinates.

## Tests, hardware, and training

All A1/B1/B2/B3/C/D0/D1/D2 architectures passed shape, ordering, units, hard bounds, finite output, shared-multiplier, zero-sum residual, finite-gradient, simulator differentiation, checkpoint reload, and small-subset loss-reduction tests. No output head was dead. No validation simulation was invalid or nonfinite, and no parameter was within 1% of a hard bound.

MPS was available but slower for a matched differentiable batch (1.32 seconds versus CPU 0.49 seconds). CUDA was unavailable. Runs used CPU, one PyTorch thread, batch 256, AdamW at `2.5e-4`, weight decay `1e-5`, and gradient clipping at 1.0. Screening used 113.1 seconds; final runs used 339.0 seconds (452.1 seconds total training).

The development-only logarithmic search tested `1e-4`, `1e-3`, and `1e-2`. The smallest value was selected for every penalty; stronger values worsened inner selection loss. B2 and D1 were the locked winners of their families. A1/B2/C/D1 used seeds 42/123/456; other required controls used seed 42. Four final epochs were locked before validation.

## Baseline reproduction

The Phase 1 exact reproduction gate was reused and rechecked: native versus stateful and repeated zero-perturbation differences were both 0.0 mg/dL, within `1e-4 mg/dL`. The original checkpoint and dataset hashes remain exact. A0 is never trained or overwritten.

## Comparative accuracy

Values are patient-macro validation endpoint forecast MAE for 30 minutes through four hours and patient-macro cumulative open-loop trajectory MAE thereafter. Multi-seed models show their seed mean.

| Model | Seeds | Forecast 30m | Forecast 60m | Forecast 120m | Forecast 4h | Open 12h | Open 24h | Open 48h |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A0 | 1 | 15.009 | 19.420 | 26.965 | 36.322 | 36.406 | 44.344 | 47.392 |
| A1 | 3 | 14.998 | 19.400 | 26.905 | 35.960 | 36.276 | 43.816 | 46.767 |
| B1 | 1 | 14.996 | 19.372 | 26.732 | 35.860 | 36.029 | 43.604 | 46.578 |
| B2 | 3 | 14.997 | 19.398 | 26.904 | 35.959 | 36.280 | 43.821 | 46.771 |
| B3 | 1 | 14.995 | 19.370 | 26.730 | 35.858 | 36.028 | 43.604 | 46.577 |
| C | 3 | 15.367 | 20.236 | 27.626 | 36.912 | 37.188 | 45.217 | 48.180 |
| D0 | 1 | 15.426 | 20.320 | 27.956 | 37.447 | 36.937 | 44.944 | 47.787 |
| D1 | 3 | 15.350 | 20.252 | 27.633 | 37.097 | 37.213 | 45.191 | 48.176 |
| D2 | 1 | 15.425 | 20.319 | 27.954 | 37.445 | 36.934 | 44.941 | 47.785 |

A1 versus A0 changes are -0.22% at 120 minutes, -1.19% at 24 hours, and -1.32% at 48 hours. B2 versus A1 changes are -0.007%, +0.011%, and +0.009%: practically identical. C versus A1 degrades those outcomes by 2.68%, 3.20%, and 3.02%; D1 degrades them by 2.71%, 3.14%, and 3.01%.

Under deployment/no-new-events, patient-macro A0/A1/B2/C/D1 120-minute MAE is 32.823/32.623/32.623/32.954/32.997 mg/dL. The architecture ordering does not depend on using recorded future events.

## Patient consistency and uncertainty

Against A0, B2 improves three of six patients and worsens three at 120 minutes, then improves five of six at 24 and 48 hours. Its mean changes are -0.062, -0.523, and -0.621 mg/dL; patient-bootstrap intervals are respectively [-0.885, 0.733], [-1.223, 0.228], and [-1.516, 0.382]. These overlap zero and largely reproduce A1's additional-training effect.

Against A1, B2 is -0.002, +0.005, and +0.004 mg/dL. C and D1 each improve only three of six patients at 120 and 24 hours; D1 improves two of six at 48 hours. Their bootstrap intervals are wide. Leave-one-patient-out results change sign for several comparisons, and six patient units are insufficient for strong significance claims.

Across seeds, 120-minute MAE SD is 0.125 (A1/B2), 0.190 (C), and 0.176 (D1). At 48 hours it is 0.205, 0.210, 1.393, and 1.198 respectively. Reparameterized models are less seed-stable.

## Glucose ranges and events

At 120 minutes with known future inputs:

| Model | Hypo precision | Hypo recall | Hypo F1 | Hyper precision | Hyper recall | Hyper F1 |
|---|---:|---:|---:|---:|---:|---:|
| A0 | 0.263 | 0.089 | 0.133 | 0.396 | 0.360 | 0.377 |
| A1 | 0.277 | 0.119 | 0.166 | 0.451 | 0.351 | 0.394 |
| B2 | 0.277 | 0.119 | 0.166 | 0.451 | 0.351 | 0.394 |
| C | 0.226 | 0.036 | 0.061 | 0.424 | 0.342 | 0.378 |
| D1 | 0.234 | 0.036 | 0.062 | 0.423 | 0.351 | 0.383 |

C and D1 materially worsen low-glucose recall, a rejection flag. Full tables cover severe low, low, normal, high, and severe high targets and origins, both scenarios, all horizons, with counts. Phase 0.5 defines pointwise threshold detection rather than duration-based event matching; event timing error is therefore not defined and is not fabricated. Small extreme strata limit interpretation.

## Parameter stability and personalization

A1 modestly lowers adjacent log changes versus A0. B2 is almost identical to A1 for every parameter, so the selected weak penalty produces no measurable extra stabilization. C forces identical relative SI variation: adjacent log changes become 0.0938 for all three SIs, but it also increases `tmax_i`/`tmax_g` within-patient and between-patient variability. D1 behaves similarly. No model saturates or collapses all patients to one value, but reduced SI2 variation in C is architectural dependence, not proof of physiological accuracy.

Model C's SI variation is 100% shared by construction. D1 retains small nonzero residuals but the tested residual penalties produce virtually indistinguishable screening loss; the four-epoch experiment does not establish useful residual learning.

## Identifiability and compensation

Observation-only intrinsic-coordinate results at 48 hours are:

| Model | Coordinates | Numerical rank | Entropy effective rank | Condition number | Maximum VIF |
|---|---:|---:|---:|---:|---:|
| A0 | 7 | 7 | 2.011 | 40.97 | 176.44 |
| A1 | 7 | 7 | 2.002 | 43.12 | 190.19 |
| B2 | 7 | 7 | 2.002 | 43.13 | 190.22 |
| C | 5 | 5 | 1.525 | 16.29 | 23.61 |
| D1 | 7 | 7 | 1.590 | 66.63 | 27.72 |

C has a lower condition number and VIF because it removes two SI directions; it does not add glucose information, and its effective information remains concentrated in about 1.5 directions. B2 regularization cannot improve the observation-only Jacobian and empirically does not. D1's contrast scaling lowers VIF while worsening its condition number; raw condition numbers across coordinate systems are not directly interchangeable.

In common physical space, the A0 `si1 +10% / si2 -10%` perturbation changes 48-hour trajectories by 1.503 mg/dL; A1/B2 remain 1.473 mg/dL. C makes this opposing perturbation impossible, but the same weak physical direction still exists in the simulator. It is restricted, not disproved. D1 permits it and changes trajectories by 1.555 mg/dL. `f01`/`si3` and other Phase 1 relationships persist. Feasible shared and residual coordinate perturbations are reported separately.

## Simulator response checks

Increasing recorded basal by 10% lowers mean 120-minute glucose for every episode in every representative model. Increasing bolus or carbohydrate inputs produces the expected mean direction when such events are present; many two-hour windows have zero carbohydrate/bolus, so direction fractions include unchanged episodes. All responses are finite. C/D have slightly larger insulin responses, consistent with their reconstructed SI distribution. These are qualitative simulator checks, not real-world counterfactual or treatment evidence.

## What helped and what did not

- **Population regularization:** B1's single seed is slightly better than A1, but development selection preferred the smallest penalty and did not select B1. Evidence is insufficient.
- **Weak-direction regularization:** B2 does not materially change accuracy, stability, compensation, or observation-only identifiability versus A1.
- **Combined regularization:** B3 mirrors the small B1 single-seed gain; complexity is not justified without matched three-seed confirmation.
- **Five-output shared SI:** not non-inferior; reject for now.
- **SI residuals:** necessary if the shared concept is revisited, but D1 did not recover the seven-output baseline in this experiment.
- **Long replay:** A1 improves modestly from additional training. Regularization adds no confirmed improvement; C/D worsen it.
- **Patient personalization:** A1/B2 preserve it. C imposes SI dependence and D retains limited residual variation, but neither improves outcomes.

## Failures, limitations, and uncertainty

- The first reload smoke-test attempt ran with dropout active and was invalid; deterministic evaluation corrected it, and all reload tests then passed exactly.
- MPS was slower, so CPU was used. No training run failed and no simulation was invalid.
- Exact current fine-tune source and original checkpoint-recorded dataset bytes remain unavailable.
- Training was deliberately bounded to a development-locked four-epoch warm-start budget. C/D may need a larger from-scratch or architecture-specific budget, but granting only those models more optimization would violate the matched protocol; this is future work.
- B1/B3 have only one final seed because development selected B2 as the regularization shortlist. Their favorable validation result cannot be promoted post hoc.
- Validation has six previously exposed synthetic patients; confidence intervals are wide and not clinical evidence.
- Windows overlap within patients; patient—not window—is treated as the independent statistical unit.
- Information weighting uses a reference 10 mg/dL independent noise scale and does not model temporal correlation.
- The model uses fixed 70 kg and announced carbohydrate for native forecasting versus consumed carbohydrate for stateful replay, as inherited.
- No event-duration/timing benchmark exists in Phase 0.5.
- Simulator input perturbations do not establish real-world counterfactual safety or treatment effectiveness.

## Decision and Phase 3 recommendation

Retain the untouched A0 production checkpoint. Continue using seven independently reconstructed parameters as the research baseline. Do not reduce the GRU to five outputs, and do not carry D1 forward as a replacement. If Phase 3 needs a matched retrained control, use A1; B2 may accompany it as a negative/equivalence control. A separate, predeclared follow-up could confirm B1/B3 with three seeds, but Phase 2 does not justify promotion.

Subsequent Phase 3 work should address its own planned features/objectives without bundling the failed shared-SI change, retain patient-level evaluation, and preserve A0/A1 controls. No Phase 3 implementation is included here.

## Integrity statement

All code, configurations, checkpoints, results, and figures are isolated under `services/prediction/research/phase_2_regularization/`. Production inference, `baseline/model.pt`, `model_ready_5min.parquet`, physiological equations, parameter hard bounds, bolus optimizer, and basal optimizer remain unchanged. Nothing in Phase 2 is committed or pushed.
