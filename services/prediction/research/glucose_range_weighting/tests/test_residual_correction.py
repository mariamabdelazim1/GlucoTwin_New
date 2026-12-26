from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from residual_correction import adaptive_correction, component_correction, component_feedback, released_mean


def records(times, patients=None):
    return pd.DataFrame({
        "dataset": "fixture", "patient_id": patients or ["a"] * len(times), "split": "validation",
        "origin": pd.to_datetime(times), "origin_glucose_mg_dl": 100., "recent_slope_mg_dl_min": 0.,
    })


def test_whole_forecast_release_at_120_minutes_and_same_patient_only():
    frame = records(["2025-01-01 08:00", "2025-01-01 09:59", "2025-01-01 10:00",
                     "2025-01-01 08:00", "2025-01-01 10:00"], ["a", "a", "a", "b", "b"])
    errors = np.array([[5.], [100.], [999.], [-9.], [-500.]])
    estimates = released_mean(frame, errors, days=7)
    np.testing.assert_array_equal(estimates.support, [0, 0, 1, 0, 1])
    np.testing.assert_array_equal(estimates.values[:, 0], [0., 0., 5., 0., -9.])
    assert estimates.latest_release[2] == np.datetime64("2025-01-01T10:00")
    with pytest.raises(ValueError, match="authorized"):
        released_mean(frame.assign(split="testing"), errors, days=7)


def test_moving_weight_uses_elapsed_time_and_expires_completed_history():
    frame = records(["2025-01-01 08:00", "2025-01-02 08:00", "2025-01-03 10:00"])
    errors = np.array([[1.], [4.], [99.]])
    np.testing.assert_allclose(released_mean(frame, errors, days=7, half_life=1.).values[-1], [3.])
    np.testing.assert_allclose(released_mean(frame, errors, days=1, half_life=1.).values[-1], [4.])


def test_context_fallback_bounds_and_adaptive_gains_are_prequential():
    frame = records(pd.date_range("2025-01-01", periods=6, freq="2h"))
    frame.loc[4, "origin_glucose_mg_dl"] = 190.
    residual = np.full((6, 24), 100.)
    common = {"minimum_completed": 2, "support_prior": 0., "feedback_days": 7,
              "feedback_half_life": 2., "min_feedback": 2, "baseline_weight": .25}
    recipe = {"days": 7, "cap": 8., "half_life": 2., "trend_threshold": .5}
    candidate = component_correction(frame, residual, "R3", recipe, common)
    assert not candidate.values[:2].any() and not candidate.values[4].any()
    np.testing.assert_array_equal(candidate.values[2], np.full(24, 8.))
    feedback = component_feedback(frame, residual, candidate, common)
    assert feedback.support[2] == 0 and feedback.support[3] == 1
    blend = adaptive_correction([candidate], [feedback], common)
    assert not blend.values[:5].any()
    assert 0 < blend.values[-1, 11] < 8.
