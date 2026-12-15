# Phase 8 final validation

This directory contains the locked final comparison of A0 and P2_fixed on the
six authorized testing patients, independent UVA/Padova counterfactual branches,
and the optimizer execution-gate audit.

Run from the repository root with the scientific Python environment:

```bash
/opt/anaconda3/bin/python services/prediction/research/phase_8_final_validation/scripts/run_forecasting.py
MPLCONFIGDIR=../attempts/GlucoTwin_Padova/.cache/matplotlib XDG_CACHE_HOME=../attempts/GlucoTwin_Padova/.cache \
  ../attempts/GlucoTwin_Padova/.venv/bin/python services/prediction/research/phase_8_final_validation/scripts/generate_counterfactual_reference.py
/opt/anaconda3/bin/python services/prediction/research/phase_8_final_validation/scripts/evaluate_counterfactual.py
/opt/anaconda3/bin/python services/prediction/research/phase_8_final_validation/scripts/analyze_results.py
/opt/anaconda3/bin/python services/prediction/research/phase_8_final_validation/scripts/audit_optimizer_support.py
MPLBACKEND=Agg /opt/anaconda3/bin/python services/prediction/research/phase_8_final_validation/scripts/make_plots.py
/opt/anaconda3/bin/python services/prediction/research/phase_8_final_validation/scripts/test_phase8.py
/opt/anaconda3/bin/python services/prediction/research/phase_8_final_validation/scripts/validate_artifacts.py
```

Large predictions, independent simulator traces and Parquet manifests are cached
and ignored. Compact tables, manifests, scripts, figures and the report are
versioned. No production or optimizer implementation is modified.

Decision: P2_fixed does not pass the locked final acceptance criteria. Retain A0
as the final default/reference model; P2_fixed remains a research-only secondary
model pending independent replication and an optimizer integration study.
