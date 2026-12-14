# Phase 0.5 current-checkpoint benchmark

This directory evaluates the protected current GRU–Hovorka checkpoint on the available research dataset under the explicitly authorized dataset-hash override. The override is local to these scripts and accepts only the recorded expected/actual SHA-256 pair. Production integrity checks are imported and left unchanged.

Run:

```bash
/opt/anaconda3/bin/python scripts/smoke_test.py
/opt/anaconda3/bin/python scripts/evaluate_baseline.py
```

The smoke test must pass before the full evaluation. Large row-level predictions, the full forecast episode list, figures, and logs are ignored by Git. Compact numerical tables and machine-readable configuration/manifests are retained.

Result label used throughout:

> Current checkpoint evaluated on the available research dataset under an authorized dataset-hash override.
