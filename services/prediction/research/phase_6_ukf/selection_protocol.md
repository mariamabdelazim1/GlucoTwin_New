# Phase 6 UKF selection protocol

Configuration selection is locked before validation evaluation. All 17
development patients contribute eight chronologically sampled origins. The
screen compares four common ten-state configurations using U1 (the original
GRU parameters) so selection is independent of P2's validation corrections.

Eligible configurations must have zero filter failures, finite forecasts,
positive-semidefinite posterior covariance, mean normalized innovation squared
between 0.25 and 4.0, and absolute mean innovation below 10 mg/dL. Among
eligible configurations, select the lowest development patient-macro
deployment 120-minute MAE; use known-input 120-minute MAE, fewer numerical
repairs, then lower runtime as deterministic tie breakers. Historical
innovation fit alone cannot select a configuration.

Validation acceptance is assessed separately for U1 versus A0 and U2 versus
P2_fixed. U2 is primary. Meaningful improvement requires at least 0.5 mg/dL at
deployment 120 minutes and at least 1 mg/dL at both 24 and 48 hours. Reject a
candidate for at least 0.5 mg/dL deterioration at deployment 30 or 60 minutes,
at least 0.05 deterioration in pooled 120-minute hypoglycemia precision or F1,
at least 0.25 additional false alerts per evaluated patient-day, any filter
failure, material covariance instability, or unreliable patient-level results.
A numerical tolerance of 0.001 mg/dL classifies a patient as unchanged.
