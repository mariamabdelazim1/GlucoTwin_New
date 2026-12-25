# Phases 8 and 9 protocol

## Patient-disjoint retraining

The archived Phase 8 confirmation at [0b603e7](https://github.com/mariamabdelazim1/GlucoTwin_New/blob/0b603e7/services/prediction/research/phase_8_final_validation/PHASE_8_REPORT.md) used frozen models. Its leave-one-patient-out summary is an aggregation sensitivity. The earlier local gated residual cross-validation likewise did not retrain the R3 physiology model. Neither supplies the required out-of-fold R3 fits.

Partition the 17 development virtual patients into three age-stratified folds with seed 42. Train the full-resolution R3 recipe on the two other folds. Initialize each GRU anew at seeds 42, 123 and 2026 with nominal physiological outputs. Fit feature normalization and calibrate the T4 coefficient at nominal physiology using only training-fold windows. Use the original R3 pointwise weights, T4 trajectory shape and physiological prior. Train for 15 fixed epochs with the original AdamW learning rate and take the final epoch. The held-out fold is used for inference only and never supplies monitor, scheduler or checkpoint-selection data. Reserve all six original validation patients for the existing benchmark. The research loader continues to exclude testing rows.

## Adaptive rules

G0 reproduces Phase 7, with the original 14-day patient history and quarter strength. G1 gives the same correction when past evidence passes a binary gate. G2 uses a bounded strength that varies with the past advantage, fraction of past improvements and number of completed responses. Both fall back exactly to frozen R3 when the gate is closed. Only the gastric absorption time can change.

For every eligible historical meal, compute the base correction from responses completed by that meal origin using the Phase 7 procedure. Compare R3 and this prequential G0 on the same later observed CGM response. Score 30-, 60- and 120-minute endpoint absolute errors with weights 0.25, 0.5 and 0.25, doubling the weight for an actual low or high endpoint. The historical prediction uses the basal rate at meal origin held constant plus origin carbohydrate and bolus. No later therapy is supplied to this prediction. A score becomes available at the completed 120-minute CGM boundary. Gate evidence considers only completed same-patient meals with a nonzero correction in the same direction as the current proposed correction.

G1 requires a strictly positive mean improvement above its candidate floor, at least half of historical responses improving, and sufficient response count. G2 scales the positive gain, agreement and support into a strength capped at 0.25 or 0.5. Its confidence weight is a descriptive shrinkage factor, not an independent-meal confidence interval. Lack of evidence yields zero strength.

## Lock and validation

Screen 12 configurations per adaptive variant on the 17 Phase 8 out-of-fold development patients. Baseline forecasts, historical meal forecasts and corrections for every development patient use their disjoint fold model. First rank by the number of matched seed-and-mode checks passed against G0, then by normal accuracy preservation, improvement in equal-patient balanced accuracy and improvement in pooled balanced MAE. The lock records the complete screen hashes and fold provenance. Fixed G0, frozen mature R3 and A0 are reproduced on the same original six validation patients before reporting G1 and G2.

Use the original known-input and deployment-proxy controls and existing strict accuracy thresholds. Run original A0/A1 acceptance and the Phase 5.5 low-detection check. Count the additional 60-minute targets explicitly. Equal-weight metrics average patients within each supported glucose range, with balanced metrics averaging those range estimates. Leave-one-patient-out sensitivity removes one subject from fixed predictions. Phase 8 is the analysis that retrains rather than reaggregates. Negative endogenous glucose production and invalid glucose curves are tracked independently of accuracy.
