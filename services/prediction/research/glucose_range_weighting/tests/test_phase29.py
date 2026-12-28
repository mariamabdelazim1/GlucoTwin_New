import pandas as pd
import pytest

from run_phase29 import METRIC_FIELDS, R6, SEED, comparisons


def metrics():
    row = dict.fromkeys(METRIC_FIELDS, 0.0)
    row.update(patient_id="all", horizon_min=60, scope="endpoint", seed=SEED, n=2, rmse=20)
    return pd.DataFrame([
        {**row, "experiment": "A0", "mae": 20, "threshold_accuracy": 0.7},
        {**row, "experiment": R6, "mae": 18, "threshold_accuracy": 0.75},
    ])


def test_phase29_comparison_uses_relative_error_and_percentage_points():
    row = comparisons(metrics()).iloc[0]
    assert row.mae_reduction == 2
    assert row.mae_improvement_pct == pytest.approx(10)
    assert row.threshold_accuracy_change_pp == pytest.approx(5)
    assert row.windows_or_points == 2


def test_phase29_rejects_mixed_seed_metrics():
    rows = metrics()
    rows.loc[1, "seed"] = 42
    with pytest.raises(ValueError, match="seed 123 only"):
        comparisons(rows)
