# Phase 4: multi-horizon and hypoglycemia-weighted loss

This isolated package compares loss functions while preserving the original `(97,4)` GRU, seven independent physiological outputs, Hovorka simulator, parameter bounds, preprocessing, replay initialization, and Q1 alignment. It does not modify production code or source artifacts.

Reproduction order:

```bash
cd services/prediction/research/phase_4_loss
python scripts/audit_and_smoke.py
python scripts/train.py
python scripts/evaluate.py
python scripts/duration_events.py
python scripts/identifiability.py
python scripts/summarize_and_plot.py
python scripts/benchmark_backend.py
python scripts/finalize_artifacts.py
```

The development-only selection rule is in `model_selection_protocol.md`. `experiment_config.json` records the locked losses and hashes; `benchmark_manifest.json` records the development/validation benchmark without exposing reserved test identities. Large checkpoints, caches, logs, and figures are Git-ignored.
