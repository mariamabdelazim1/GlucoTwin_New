# Phase 3: cyclical time-of-day features

This isolated research package evaluates whether adding `time_sin` and `time_cos` to the original seven-output GRU–Hovorka model improves validation performance. It does not alter production inference, the source dataset, Hovorka equations, physiological bounds, Q1 alignment, or the production checkpoint.

The reproducible execution order is:

```bash
cd services/prediction/research/phase_3_time_features
python scripts/audit_training.py
python scripts/smoke_test.py
python scripts/train.py
python scripts/evaluate.py
python scripts/clock_diagnostics.py
python scripts/identifiability.py
python scripts/summarize_and_plot.py
python scripts/benchmark_backend.py
python scripts/finalize_artifacts.py
```

`experiment_config.json` defines the features, architecture, objective, seeds, and evaluation. `benchmark_manifest.json` records every validation episode and the preserved patient splits. Compact results are in `results/`; large checkpoints, prediction caches, logs, and figures are intentionally Git-ignored.

The frozen A0 checkpoint is never overwritten. The final decision and limitations are in `PHASE_3_REPORT.md`.
