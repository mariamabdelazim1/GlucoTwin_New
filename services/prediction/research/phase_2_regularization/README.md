# Phase 2B–2D regularization and SI parameterization research

This isolated directory trains and evaluates experimental GRU heads without changing production inference, the production checkpoint, the dataset, physiological equations, parameter hard bounds, or either optimizer.

Run from the repository root:

```bash
/opt/anaconda3/bin/python services/prediction/research/phase_2_regularization/scripts/audit_training.py
/opt/anaconda3/bin/python services/prediction/research/phase_2_regularization/scripts/prepare_references.py
/opt/anaconda3/bin/python services/prediction/research/phase_2_regularization/scripts/smoke_test.py
/opt/anaconda3/bin/python services/prediction/research/phase_2_regularization/scripts/train.py
/opt/anaconda3/bin/python services/prediction/research/phase_2_regularization/scripts/evaluate.py
/opt/anaconda3/bin/python services/prediction/research/phase_2_regularization/scripts/analyze_identifiability.py
/opt/anaconda3/bin/python services/prediction/research/phase_2_regularization/scripts/compare_models.py
```

Training is resumable: a completed experimental checkpoint is reused only under its deterministic run identifier. Checkpoints, caches, logs, and figures are research-local and Git-ignored. The six validation patients are evaluated only after `results/locked_selection.json` has frozen choices. Test patients are never loaded.
