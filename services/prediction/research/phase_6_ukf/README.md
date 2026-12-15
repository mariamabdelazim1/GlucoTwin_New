# Phase 6: UKF physiological-state initialization

This isolated research package compares the existing repeated-Q1 alignment
with a constrained ten-state unscented Kalman filter. It does not modify
production code, the checkpoint, dataset, optimizer, physiological equations,
or GRU weights.

Reproduce from the repository root:

```bash
python services/prediction/research/phase_6_ukf/scripts/test_ukf.py
python services/prediction/research/phase_6_ukf/scripts/run_phase6.py
python services/prediction/research/phase_6_ukf/scripts/make_plots.py
```

The run first screens four configurations on eight origins from each of 17
development patients, locks the selected configuration, and only then evaluates
the six-patient validation benchmark. Compact tables are committed; prediction
caches, PNG figures, and logs are ignored.
