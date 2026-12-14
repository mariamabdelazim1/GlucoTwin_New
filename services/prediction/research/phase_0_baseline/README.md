# Phase 0 baseline audit

This directory is an additive, isolated audit of the existing GlucoTwin GRU–Hovorka implementation. It does not change production code, model weights, datasets, checkpoints, or optimizer behavior.

The primary deliverable is `PHASE_0_BASELINE_REPORT.md`. Reproducibility metadata is in `experiment_config.json` and `environment.json`; the repository map is in `repository_audit.md`. Generated CSV/JSON/PNG files live under `results/`, `figures/`, and `logs/` and are intentionally ignored to avoid accidentally committing bulky generated artifacts.

Run with the environment that contains PyTorch and the scientific Python stack:

```bash
/opt/anaconda3/bin/python scripts/smoke_test.py
/opt/anaconda3/bin/python scripts/analyze_artifacts.py
```

The smoke test is expected to stop before inference while the only local dataset has SHA-256 `21e9f…4017`, because the protected checkpoint requires `95b20…3d1d`. Do not bypass this check for a strict baseline.
