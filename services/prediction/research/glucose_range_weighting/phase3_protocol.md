# Phase 3 protocol

Compare four independent objectives with the same A0 initialization, development windows, natural batch order, GRU–Hovorka architecture, input features, simulator, AdamW settings, scheduler and validation checkpoint rule used for A1. No sampling or extra Phase 1 range weighting is applied. Each +5 to +120 minute target retains A1's 2× weight when it is high. The physiological parameter prior stays unchanged. The additional target information enters only the objective, after prediction.

## Frozen objectives

- **T1** applies a 2× multiplier to the existing pointwise weight when origin CGM is 70–180 mg/dL (inclusive) and the actual target at that individual step is below 70 or above 180. Effective weights for a normal-origin crossing are 2× on low and 4× on high. Normalize by the sum of effective pointwise weights.
- **T2** adds Huber loss with delta 1 on consecutive predicted and actual glucose changes scaled by 10 mg/dL. The first difference starts at the observed origin CGM for both paths.
- **T3** ignores actual changes smaller than 3 mg/dL per five minutes. On the remaining steps use `0.5 × relu(−sign(actual change) × predicted change / 10)²` averaged over eligible steps. Opposite directions receive a penalty. Exact flat predictions receive zero penalty during training. The objective returns zero if the batch has no eligible steps.
- **T4** uses Huber loss with delta 1 on the error in net change over rolling 15-, 30- and 60-minute intervals, including intervals starting at the origin. Divide changes by 25, 35 and 50 mg/dL respectively. Give the three interval lengths equal weight.

The calibration rule fixes each additive coefficient at `0.20 × A1 forecast loss / raw auxiliary loss`, measured once on 2,048 evenly spaced development windows using frozen A0 and known inputs. Numeric coefficients and their inputs were written to [phase3_calibration.json](phase3_calibration.json) before any candidate training. Validation and test data were excluded from calibration.

## Budget and evaluation

Each candidate uses seeds 42, 123 and 2026 and trains for 11, 14 and 12 epochs, respectively, matching the same-seed A1's realized optimizer update count (198/252/216). Validation-based checkpoint selection and scheduling remain as in A1. The control's early-stopping epoch fixes each candidate's training budget. Selected epochs may differ.

Rank new candidates by mean pooled known-input 60-minute balanced MAE. Apply the Phase 1 guardrails per seed against A0 and same-seed A1 under both known-input and deployment modes. Include W1 and S2 as historical references. Report transition and true range results at 30, 60 and 120 minutes with seed mean and sample SD.

The five transition groups compare origin with actual endpoint. Recent rise/fall use the Phase 0 15-minute slope strata (>+1 or ≤−1 mg/dL/min). Future rise/fall use the same thresholds on actual origin-to-endpoint slope for evaluation. Post-meal and post-bolus use the last recorded event at most 30 minutes before or at the origin. The slope metric averages absolute error in consecutive five-minute changes through each horizon, divided by five. Direction statistics condition on actual steps with at least 3 mg/dL change. Direction error counts flat and opposite-sign predictions as errors. The strict opposite-only rate is also reported.
