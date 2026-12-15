# Phase 7: time-varying physiological parameters

This isolated research package fits smooth, bounded, daily-mean-one patient
profiles for shared insulin sensitivity and/or EGP0 while preserving the
frozen GRU and P2_fixed calibration.

```bash
python services/prediction/research/phase_7_time_varying/scripts/test_temporal.py
python services/prediction/research/phase_7_time_varying/scripts/run_phase7.py
python services/prediction/research/phase_7_time_varying/scripts/make_plots.py
python services/prediction/research/phase_7_time_varying/scripts/validate_artifacts.py
```

Development selection uses 17 patients and locks the family/configuration
before evaluating the 288-origin, 42-open-loop validation benchmark. Compact
tables are versioned; caches, figures, and logs are ignored.
