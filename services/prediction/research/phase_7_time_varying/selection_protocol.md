# Phase 7 selection protocol

The temporal family and optimizer configuration are selected before validation.
Each of the 17 development patients receives an initial P2 calibration and a
profile fitted only to the seven days ending at that patient's first eligible
evaluation origin. Eight subsequent chronologically sampled origins per patient
form the development screen. V1, V2 and V3 are compared under two conservative
regularization settings. The selected family/configuration minimizes
patient-macro deployment 120-minute development MAE, with historical
calibration objective and profile complexity as tie breakers. Profiles
must be finite, remain in 0.8–1.2, preserve a daily mean of one, avoid
physiological-bound saturation, and improve over unity during calibration.

Validation is opened only after the family and optimization settings are
locked. Primary comparison is the selected aligned model versus P2_fixed at
24/48-hour open-loop horizons. Meaningful benefit requires at least 1 mg/dL at
both horizons and 0.5 mg/dL at deployment 120 minutes. Reject at least 0.5
mg/dL deterioration at deployment 30/60 minutes, 0.05 deterioration in pooled
120-minute hypoglycemia precision or F1, 0.25 additional false alerts per
patient-day, numerical failures, bound instability, excessive single-patient
concentration, or failure to outperform deterministic randomized-clock V4.
Differences within 0.001 mg/dL are unchanged. If these conditions fail,
P2_fixed remains the Phase 8 research baseline.
