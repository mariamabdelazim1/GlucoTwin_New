from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meal_context import FEATURES, NO_CONTEXT, context_adjustment, matching_profiles, meal_context


def bins():
    return {name: {"cuts": [45.] if name == "size" else [.5], "labels": ["small", "large"]}
            for name in FEATURES}


def test_context_uses_known_meal_and_premeal_insulin_only():
    times = pd.date_range("2025-01-01", periods=420, freq="5min")
    frame = pd.DataFrame({
        "dataset": "fixture", "patient_id": "p", "timestamp": times, "cgm_measurement_timestamp": times,
        "cgm_mg_dl": 100., "carbs_g": 0., "bolus_u": 0.,
    })
    frame.loc[[330, 340], "carbs_g"] = [30., 90.]
    frame.loc[[320, 330, 335], "bolus_u"] = [1., 12., 9.]
    origins = pd.DataFrame({"dataset": "fixture", "patient_id": "p", "origin": times[[329, 330, 339, 340]]})
    settings = {"residual_time_constant_minutes": 90., "max_meal_age_minutes": 120, "min_meal_grams": 15.,
                "meal_washout_minutes": 90, "bins": bins()}
    result = meal_context(frame, origins, settings)
    assert result["size"].to_list() == [NO_CONTEXT, "small", "small", NO_CONTEXT]
    expected = (1 + 50 / 90) * np.exp(-50 / 90)
    np.testing.assert_allclose(result.premeal_insulin_proxy_u.iloc[1:3], [expected, expected])
    assert result.meal_age_minutes.iloc[2] == 45.


def test_context_requires_completed_similar_same_patient_meals_and_falls_back_exactly():
    now = pd.Timestamp("2025-01-06 12:00")
    meals = pd.DataFrame({
        "dataset": "fixture", "patient_id": ["p", "p", "q", "p"], "split": "development",
        "meal_start": [now - pd.Timedelta(hours=h) for h in [50, 26, 24, 2]],
        "response_end": [now - pd.Timedelta(hours=h) for h in [48, 24, 22, 0]],
    })
    origins = pd.DataFrame({
        "dataset": "fixture", "patient_id": "p", "split": "development",
        "origin": [now - pd.Timedelta(minutes=1), now, now],
    })
    past = pd.DataFrame({name: ["small", "large", "small", "small"] for name in FEATURES})
    current = pd.DataFrame({name: ["small", "small", NO_CONTEXT] for name in FEATURES})
    settings = {"lookback_days": [14], "minimum_meals": 2, "log_correction_penalty_mg_dl": 0.,
                "bins": bins(), "support_prior": 8, "blend_cap": .5, "probe_strength": .25}
    grid = np.array([-.2, 0., .2])
    loss = np.tile([0., 5., 10.], (len(meals), 1))
    profiles = matching_profiles(origins, current, meals, past, loss, settings, grid, allow_independent=False)
    delta, count, latest = context_adjustment({"features": ["size", "trend"], "days": 14}, profiles,
                                             np.full(len(origins), .2), settings)
    np.testing.assert_array_equal(count, [0, 2, 0])
    np.testing.assert_allclose(delta, [0., -.025, 0.])
    assert latest[1] == now.to_datetime64() and np.isnat(latest[[0, 2]]).all()
