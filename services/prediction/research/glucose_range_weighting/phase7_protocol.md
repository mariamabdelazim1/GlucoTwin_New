# Phase 7 protocol

## Frozen benchmark

Use the three saved R3 checkpoints. Reproduce the frozen A0 and R3 metrics on the same Phase 5.5 and Phase 6 validation cohort of six virtual patients and 10,881 windows. The loader verifies the original checkpoint and authorizes only the existing exploratory dataset hash mismatch for development and validation. Testing rows are excluded.

Every P7 window retains the R3 encoder, its other six parameters, its original parameter bounds, the six-hour physiological replay with repeated Q1 alignment, and the same 70 kg simulator. The only change is a bounded scalar correction of the R3 \`tmax_g\` output. Known-input forecasts use the recorded future input series. The deployment proxy retains scheduled basal and the origin's announced carbohydrate and delivered bolus, with subsequent meal and bolus inputs suppressed.

## Past-only meal calibration

Eligible episodes start at an announced meal of at least 15 g, with no other meal in the preceding 90 minutes or the next 120 minutes. Each episode has a complete 24-hour R3 history, 24 historical response targets and the corresponding recorded therapy inputs. The CGM measurement timestamps must be available by their associated boundaries. An episode contributes only after its observed 120-minute response ends, including an observation already available at the forecast origin.

For each seed and meal, evaluate 13 log-spaced multipliers between 0.65 and its reciprocal and score the mean absolute error over the 24 observed response points. Recomputation of the native replay updates the initial compartments at every trial. Finite positive curves share a common score denominator with invalid curves, which receive a fixed numerical penalty. The per-origin objective averages eligible meal scores and adds an 8 mg/dL quadratic penalty in log-factor space. With fewer than three available meals, the correction is the identity. Scale the fitted log-factor by the locked strength and clip the resulting gastric time to the original bounds.

The fit uses only meals from the matching patient and split, with meal starts within the lookback and response ends at or before the origin. Historical recorded controls help isolate gastric timing once their response is available. Forecast-time treatment or glucose after origin cannot enter that fit. Every forecast uses the same fitted policy in both modes.

## Locked development screen

Cross 3-, 7- and 14-day lookbacks with strengths of 0.25, 0.5 and 1.0. Screen every configuration against R3 on all 36,499 development windows over three seeds and both modes. Each seed and mode requires high and low 60-minute accuracy at least equal to R3, normal accuracy within 0.5 pp, low recall within 1 pp, low and high false-positive rates within 1 pp, lower balanced MAE, overall MAE within 0.25 mg/dL, and 30- and 120-minute MAE within 2%. Invalid paths fail the screen. Sort by screen passes, normal accuracy preservation, mean balanced accuracy improvement and then mean balanced MAE. Ties favor shorter lookback and weaker strength. Freeze the winner and both screen file hashes before evaluating validation.

Validation uses the original A0/A1 guardrails and the Phase 5.5 A0-relative low-detection assessment. Report both separately from physiology. Count negative endogenous glucose production at forecast boundaries, where the native x3 exceeds one. The insulin subsystem is independent of gastric timing, so each R3 and P7 window should have the same negative-production count for the same inputs. The fast calibration kernel is the parity-checked Phase 6 implementation and final accuracy metrics use native Torch replay.
