# Predeclared Phase 3 model-selection protocol

This protocol is saved before opening Phase 3 validation results.

- Development-only inner split: the same 13 training and four patient-disjoint selection patients as Phase 2.
- Common budgets: 4, 8, 12, and 20 epochs for A1, T1, and T2. Select the shortest budget whose mean normalized development-selection forecast loss across the three models is within `0.0005` of the best common-budget mean.
- Final seeds: 42, 123, and 456 for every trained model, with identical windows, data ordering, optimizer, loss, batch size, dropout seed, and epoch budget.
- Primary validation outcomes: patient-macro known-input 120-minute endpoint MAE, deployment 120-minute endpoint MAE, and 24/48-hour open-loop trajectory MAE.
- Engineering research thresholds, not clinical thresholds: call a primary MAE improvement meaningful at `>=0.5 mg/dL` for 120 minutes and `>=1.0 mg/dL` for 24/48 hours; flag deterioration at the same magnitudes. These are deliberately smaller than Phase 1/2 development between-patient dispersion but larger than numerical/run noise.
- T1 is promoted only if it improves meaningfully over paired A1 on at least one primary outcome, does not materially worsen another, does not materially reduce hypoglycemia metrics, is reasonably consistent across seeds/patients, and outperforms randomized-clock T2.
- Clock ablations must show model dependence compatible with accurate alignment. Lower error alone is insufficient.
- The six validation patients are evaluated only after the budget and thresholds are locked. They were exposed in original checkpoint selection and are not described as completely unseen.
- Test patients remain unused. If evidence is inconclusive, retain the four-feature A0/A1 architecture.
