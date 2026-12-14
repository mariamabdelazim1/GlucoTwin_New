# Phase 1 sensitivity and identifiability

This directory contains isolated research simulations for the existing seven-parameter GRU–Hovorka model. It does not modify training, production inference, checkpoints, datasets, physiological equations, parameter bounds, or optimizers.

Run from the repository root:

```bash
/opt/anaconda3/bin/python services/prediction/research/phase_1_sensitivity/scripts/smoke_test.py
/opt/anaconda3/bin/python services/prediction/research/phase_1_sensitivity/scripts/run_phase1.py
```

The Phase 0.5 dataset-hash exception remains restricted to the exact expected/actual hash pair. Development data drives exploratory choices; validation is confirmatory; testing is never loaded into Phase 1 episode selection or analysis.

Compact summary tables and reports are suitable for Git. Large caches, raw predictions, Jacobians, figures, and logs are ignored.
