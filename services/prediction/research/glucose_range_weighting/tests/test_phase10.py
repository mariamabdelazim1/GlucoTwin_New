from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from adaptive_calibration import rolling_evidence
from carb_calibration import meal_episodes, rolling_profiles
from common import INDEPENDENT_SPLIT, build_windows, read_json
from run_phase7 import CONFIG
from run_phase10 import audit_origins, observed_segments


def archive_fixture():
    return pd.DataFrame({
        "source_dataset": "fixture", "source_subject_id": "patient",
        "timestamp": pd.date_range("2024-02-01", periods=700, freq="5min"),
        "glucose_mg_dl": 100., "basal_rate_u_per_hr": 1.,
        "bolus_units": 0., "carb_grams": 0.,
        "glucose_is_observed": 1, "basal_is_observed": 1,
        "bolus_is_observed": 0, "carb_is_observed": 0,
    })


def test_gaps_and_unobserved_measurements_cannot_enter_windows_or_meal_scores():
    raw = archive_fixture()
    raw.loc[[300, 300 + 24 + 14], ["carb_grams", "carb_is_observed"]] = [40., 1]
    raw.loc[315, "glucose_is_observed"] = 0
    raw.loc[314, "basal_is_observed"] = 0
    raw.loc[316, "timestamp"] += pd.Timedelta(minutes=1)
    raw.loc[318, "bolus_units"] = 5.
    raw.loc[640, ["carb_grams", "carb_is_observed"]] = [35., 1]
    frame, audit = observed_segments(raw, ["fixture"])
    assert int(audit.complete_rows.iloc[0]) == len(raw) - 3
    windows = build_windows(frame, INDEPENDENT_SPLIT, segment_column="segment")
    assert audit_origins(frame, windows, 24)["window_count"] == 4
    phase7 = read_json(CONFIG)
    with pytest.raises(ValueError, match="authorized split"):
        meal_episodes(frame, INDEPENDENT_SPLIT, phase7, segment_column="segment")
    meals = meal_episodes(frame, INDEPENDENT_SPLIT, phase7, allow_independent=True, segment_column="segment")
    assert list(meals.records.meal_start) == [raw.timestamp.iloc[640]]


def test_independent_calibration_releases_only_completed_same_patient_responses():
    date = pd.Timestamp("2024-02-01")
    meals = pd.DataFrame({
        "dataset": "fixture", "patient_id": ["a", "b"], "split": INDEPENDENT_SPLIT,
        "meal_start": date, "response_end": date + pd.Timedelta(hours=2),
    })
    origins = pd.DataFrame({
        "dataset": "fixture", "patient_id": "a", "split": INDEPENDENT_SPLIT,
        "origin": [date + pd.Timedelta(minutes=119), date + pd.Timedelta(minutes=120)],
    })
    scores, grid = np.array([[0., 10., 20.], [20., 10., 0.]]), np.array([-0.2, 0., 0.2])
    config = {**read_json(CONFIG), "minimum_meals": 1}
    with pytest.raises(ValueError, match="authorized split"):
        rolling_profiles(origins, meals, scores, config, grid)
    pg = rolling_profiles(origins, meals, scores, config, grid, allow_independent=True)[14]
    np.testing.assert_array_equal(pg.log_factor, [0., -.2])
    factors, gains = np.array([-.2, -.2]), np.array([1., 1000.])
    evidence = rolling_evidence(origins, factors, meals, factors, gains, [14], allow_independent=True)[14]
    np.testing.assert_array_equal(evidence.mean_gain, [0., 1.])
    meals["split"] = origins["split"] = "testing"
    with pytest.raises(ValueError, match="authorized split"):
        rolling_evidence(origins, factors, meals, factors, gains, [14], allow_independent=True)
