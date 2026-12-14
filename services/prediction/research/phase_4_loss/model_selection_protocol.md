# Predeclared Phase 4 selection protocol

Saved before inspecting Phase 4 validation outcomes.

- All models preserve the original `(97,4)` GRU and seven-output Hovorka parameterization, initialized from frozen A0.
- Development-only screening uses the Phase 2/3 patient-disjoint split: 13 inner-training patients (1,664 windows) and four inner-selection patients (512 windows).
- Stage 1 screens moderate component strengths for L1, L2, and L3 for two epochs with seed 42. Stage 2 evaluates L4/L5 using only the selected component strengths. Zero-weight equivalence is required before training.
- Common budgets 4, 8, 12, and 20 are compared with seed 42. Select the shortest common budget within 0.0005 of the best mean normalized development-selection base forecast loss, provided its low-target recall/F1 trade-off is not dominated. No model receives a larger final budget.
- Final A1/L1/L2/L3/L4/L5 runs use paired seeds 42, 123, and 456 and all 17 development patients.
- Primary selection outcomes are deployment 30/60/120-minute hypoglycemia recall and count-derived F1, deployment false-alert rate, patient-macro 120-minute MAE, and 24/48-hour open-loop trajectory MAE.
- Practical thresholds: require at least +0.05 absolute hypoglycemia recall or F1 at a primary horizon to call an event benefit meaningful; flag precision loss greater than 0.05, false-alert increase greater than 0.25 alerts/patient-day, 120-minute MAE deterioration of 0.5 mg/dL, or 24/48-hour deterioration of 1.0 mg/dL. These are engineering thresholds, not clinical thresholds.
- Reject models whose apparent recall gain is driven by mean bias below -2 mg/dL, excessive false alerts, material long-term deterioration, numerical failure, bound collapse, or instability.
- Validation contains six previously exposed simulator patients and is opened only after loss coefficients, epoch budget, and shortlist are locked. Test patients are never loaded or evaluated. If evidence is inconclusive, retain A0.
