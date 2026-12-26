# Phase 15.5 — frozen Padova retest

## Locked cohort and models

Commit this protocol and its machine-readable lock before opening testing outcomes. Use only the original `model_ready_5min.parquet` under the established exact-pair research hash exception, with the six original checkpoint-registered Padova testing patients. Use the Phase 10.5 12,882-window benchmark and check that history, origin, target and both control digests match. The testing patients were evaluated in earlier phases. Treat these results as an exploratory retest.

Evaluate A0, the exact Phase 11 A0+G2, the Phase 14 trend-based R4, and the Phase 15 P15-G5 gate. Preserve the archived R4 seven-day recipe and P15-G5 rule `P15-G5.G1+G2.v2`, including both component settings. Do not fit or choose configurations again. The original A0/A1 guardrail checks use the three frozen A1 seeds as comparators only. Preserve the physiological model, gastric personalization, preprocessing and dose optimizers. Compare A0 and A0+G2 against their saved Phase 11 test results, including per-patient results, before interpreting the new forecasts.

## Forecast-time information

Match both frozen forecast modes. The known-input forecast supplies recorded future therapy to the simulator only. Gate decisions and residual feedback use the same origin-causal A0+G2 trajectory in both modes. The Padova deployment proxy equals origin-held basal with no post-origin meals or boluses. Reuse the Phase 7/9 historical meal availability rules. R4 and P15-G5 update only with each patient's completed 120-minute causal forecast outcomes, released when the last reading is present. Keep the original bounds, insufficient-history fallbacks and P15-G5 low-risk block.

The retest runner verifies the testing split and window digests first. The previously frozen Phase 14 and 15 routines use an internal validation-role label to scope the patient ledger. The runner adapts only this label after verifying the testing windows and never mixes in validation patient records. Output and provenance retain the testing cohort identity. Archived Phase 15 validation aggregates are used only for comparison.

## Metrics and decision

Report 30-, 60- and 120-minute overall and range MAE, accuracy, recall, false alerts and misses, and pooled, per-patient and equal-weight patient summaries. Accuracy requires absolute error strictly below 22 mg/dL in actual low or normal glucose, and below 30 mg/dL in actual high glucose. Report paired percentage-point changes and MAE reductions versus A0 and A0+G2, plus R4 retention for the gated correction. Use matched cohort-specific deltas versus A0+G2 to assess whether validation improvements transferred.

Evaluate original A0/A1 guardrails and low recovery separately from the Phase 11 strict no-worsening objective and the Phase 15 joint goal. The joint goal requires matching A0+G2 low accuracy and recall while retaining R4's MAE and high accuracy, with high accuracy improving on A0+G2. Report detection trade-offs even when original margins pass. Preserve the exact dataset hash disclosure. A retest of previously exposed patients alone cannot justify a production change.
