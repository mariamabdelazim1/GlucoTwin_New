# Phase 7.1 temporal robustness

This directory is the reproducible exploratory follow-up to Phase 7. It compares
V1, V2 and V3 under two regularization settings using development-only,
patient-disjoint cross-validation, then reports the previously exposed Phase 7
validation benchmark as supportive evidence only.

The locked selection rule is in `selection_protocol.md`; all settings are in
`experiment_config.json`. From the repository root, run:

```bash
python3 services/prediction/research/phase_7_1_robustness/scripts/test_selection.py
python3 services/prediction/research/phase_7_1_robustness/scripts/run_robustness.py
python3 services/prediction/research/phase_7_1_robustness/scripts/summarize_validation.py
python3 services/prediction/research/phase_7_1_robustness/scripts/v3_robustness.py
python3 services/prediction/research/phase_7_1_robustness/scripts/finalize_analysis.py
python3 services/prediction/research/phase_7_1_robustness/scripts/validate_artifacts.py
```

Caches are intentionally ignored. Compact result tables and the report are
versioned. The authorized research-only dataset-hash override remains limited to
the dataset file hash; feature order and checkpoint validation are unchanged.

Decision: retain P2_fixed as the Phase 8 research baseline. Do not interpret this
directory as independent validation or as authorization to execute Phase 8.
