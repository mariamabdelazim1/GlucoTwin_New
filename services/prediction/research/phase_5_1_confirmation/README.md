# Phase 5.1 calibration confirmation

This package confirms the Phase 5 P2 result after correcting best-iterate
selection. It reuses the frozen Phase 5 model, simulator, validation origins,
open-loop episodes, event definitions, and patient-level bootstrap procedure.

Run from the repository root:

```bash
python services/prediction/research/phase_5_1_confirmation/scripts/test_calibration_selection.py
python services/prediction/research/phase_5_1_confirmation/scripts/run_confirmation.py
```

The scripts load validation data only. Phase 5's committed compact tables are
the immutable source for `A0`, `P2_old`, and `P5`; `P2_fixed` is recomputed on
the identical 288 forecast origins and 42 open-loop episodes.
