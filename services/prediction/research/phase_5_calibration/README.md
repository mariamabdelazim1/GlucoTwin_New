# Phase 5: frozen-GRU patient calibration

This isolated research package freezes the original `(97,4)` seven-output GRU and evaluates persistent patient-specific log corrections. It preserves the Hovorka equations, hard bounds, six-hour replay, Q1 alignment, preprocessing, and source checkpoint.

Reproduction order:

```bash
cd services/prediction/research/phase_5_calibration
python scripts/smoke_test.py
python scripts/screen.py
python scripts/evaluate.py
python scripts/refine_p2.py
python scripts/analyze.py
python scripts/identifiability.py
python scripts/summarize_and_plot.py
python scripts/finalize_artifacts.py
```

The selection protocol, locked development choices, calibration/evaluation manifests, compact results, and report are versioned. Large caches, figures, and logs are Git-ignored.
