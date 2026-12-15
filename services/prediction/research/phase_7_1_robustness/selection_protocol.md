# Phase 7.1 locked selection protocol

This is exploratory follow-up because Phase 7 validation has already been
examined. Configuration selection nevertheless uses development data only.

All six V1/V2/V3 × R1/R2 configurations use identical patient cutoffs,
historical episodes, 20-update optimizer budgets, 136 forecast origins, and
eligible 48-hour open-loop episodes. Seventeen patients are assigned in sorted
order to five deterministic patient-disjoint folds. Each fold reports metrics
only for its held patients; profiles remain patient-specific and are fitted
strictly before each patient's evaluation targets.

For each fold and configuration, relative improvement over matched P2_fixed is
`(P2 - candidate) / P2`. The fixed score is:

- deployment 120-minute endpoint MAE: 30%;
- open-loop 24-hour trajectory MAE: 30%;
- open-loop 48-hour trajectory MAE: 30%;
- known-input 120-minute endpoint MAE: 10%.

The highest mean fold score is selected. If scores are within 0.001 absolute
(0.1 percentage point), prefer the simpler one-profile family. No validation
result may break a tie.

Development acceptance constraints are fixed before comparison:

- positive mean weighted score and positive leave-one-patient-out score for
  every omitted patient;
- at least 60% of development patients have a positive patient-level weighted
  score;
- no patient contributes more than 50% of total positive weighted gain;
- deployment 30/60-minute MAE deterioration below 0.5 mg/dL;
- hypoglycemia precision and F1 deterioration below 0.05;
- false-alert increase below 0.25 per evaluated patient-day;
- zero numerical failures and physiological-bound saturation;
- aligned score exceeds the mean of five deterministic randomized-clock
  controls and aligned wins at least three of five controls.

Validation retains Phase 7 thresholds: at least 0.5 mg/dL deployment-120 and
1 mg/dL at both 24/48 hours, with the same safety, stability, consistency and
aligned-over-random constraints. Validation is descriptive rather than
independent confirmation.
