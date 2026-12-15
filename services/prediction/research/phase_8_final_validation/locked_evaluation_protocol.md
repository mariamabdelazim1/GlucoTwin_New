# Locked Phase 8 evaluation protocol

Locked before Phase 8 scripts load the reserved testing split. Test results must
not change models, calibration, metrics, thresholds, scenarios, or code paths.

## Models

- A0: frozen checkpoint without patient correction.
- P2_fixed: the same checkpoint with the corrected Phase 5.1 initial seven-day
  patient calibration of `tmax_i`, `tmax_g`, and `egp0`, then frozen.
- Context-only forecasting controls: persistence and linear trend. They are not
  candidates and cannot replace A0 or P2_fixed.
- Rejected Phase 2, 3, 4, 6, and 7 variants are excluded.

The four inputs, seven outputs, checkpoint, equations, physiological bounds,
six-hour replay, Q1 alignment, 70 kg body mass and five RK4 substeps are frozen.
P2_fixed uses `lambda_c=1`, `lambda_p=0.001`, Adam learning rate 0.05, no more
than 30 updates, no more than 28 historical episodes, and correction limits
`±log(2)`. No retraining, tuning, UKF, temporal profile, optimizer, or production
change is permitted.

## Test cohort and chronology

The six checkpoint-defined testing patients are authorized. Each patient is
calibrated once at its first eligible post-seven-day origin using targets ending
at or before that origin. Corrections remain frozen thereafter. Forecast targets
and open-loop trajectories begin strictly after their origin. A0, P2_fixed, and
contextual baselines use identical origins. No future CGM correction, reset,
recalibration, or GRU refresh is allowed.

Forecast origins are every two hours after calibration with complete 289-row
history and 240-minute target. Open-loop origins are the Phase 0.5 weekly test
manifest after calibration, with recorded future basal, bolus and consumed
carbohydrate inputs for 48 hours.

Persistence repeats the origin CGM. Linear trend is ordinary least squares over
the last 12 observed CGM values (60 minutes), extrapolated without outcome-based
clipping. Both controls receive only history available at origin.

## Metrics and inference

Forecast horizons are 5, 30, 60, 90, 120, 180 and 240 minutes for known recorded
inputs and deployment-style no-new-events. Open-loop horizons are 2, 4, 6, 12,
24 and 48 hours. Report endpoint and cumulative trajectory MAE, RMSE and bias,
pooled and patient-macro aggregation, ranges, patient results, glucose events,
duration events, new-onset versus persistent lows, warning lead time, runtime,
bounds and numerical failures.

Inference uses patient-cluster bootstrap 95% intervals (10,000 draws, seed
20261215), leave-one-patient-out means, and concentration of positive gains.
Overlapping windows are never treated as independent patients.

## Predeclared acceptance criteria

Relative to A0, P2_fixed must satisfy all of:

- deployment 120-minute patient-macro MAE improves by at least 0.5 mg/dL;
- open-loop trajectory MAE improves by at least 1.0 mg/dL at both 24 and 48 h;
- known and deployment 30/60-minute MAE deterioration is below 0.5 mg/dL;
- deployment 120-minute hypoglycemia precision and F1 deteriorate by less than
  0.05, and false alerts rise by less than 0.25 per patient-day;
- at least 60% of patients improve on the primary composite, no single patient
  supplies over 50% of positive gain, and every leave-one-patient-out composite
  remains positive;
- calibration failure rate is below 5%, no material parameter-bound saturation,
  and all predictions are finite.

The primary composite uses relative improvement weights: deployment 120 minutes
30%, open-loop 24 h 30%, open-loop 48 h 30%, known-input 120 minutes 10%.

## Counterfactual and optimizer gate

Phase 8B and 8C require the original independent data-generating simulator,
patient definitions, initial states, seeds, schedules, disturbances and units.
The prediction model or its Hovorka implementation cannot serve as reference
truth. If those assets cannot reproduce factual source trajectories, only
clearly labeled sanity checks are allowed; accuracy and optimizer outcome claims
are blocked.

Predefined counterfactual variations, used only if the gate passes, are basal
`-20%, -10%, +10%, +20%`; bolus `-25%, -10%, +10%, +25%`; carbohydrate
`-25%, -10%, +10%, +25%`; meal time `-60, -30, +30, +60 min`; and matched
combined meal/insulin changes. Unrelated inputs, disturbances and initial states
must be identical. O0/O1/O2 use the existing optimizer implementation unchanged.

## Prior exposure

The testing split was exposed in Phase 0.5 for A0 baseline reporting. Phase 8 is
therefore a locked confirmation comparison, not a first untouched test. P2_fixed
was selected using development and validation only; no Phase 8 test result may be
used for revision.
