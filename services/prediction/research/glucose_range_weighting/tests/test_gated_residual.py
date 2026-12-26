from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gated_residual import combine_gates, confidence_gate, historical_confidence, low_guard, trajectory_gate, trend_gate
from residual_correction import Correction


def fixture():
    records = pd.DataFrame({"dataset": "a", "patient_id": "p", "split": "validation",
                            "origin": pd.date_range("2025-01-01", periods=4, freq="2h"),
                            "origin_glucose_mg_dl": [60., 110., 140., 140.],
                            "recent_slope_mg_dl_min": [-1., -1., 1., 0.]})
    path = np.full((4, 24), 120.)
    path[1, -1] = 69.
    values = np.full((4, 24), 5.)
    values[:, 0] = -4.
    correction = Correction(values, np.full(4, 8), np.full(4, np.datetime64("NaT", "ns")))
    return records, path, correction


def test_low_guard_mutes_only_upward_corrections_against_causal_path():
    records, path, correction = fixture()
    factors = low_guard(records, path, correction, 70.)
    np.testing.assert_array_equal(factors[:, 0], 1.)
    np.testing.assert_array_equal(factors[:, 1], [0., 0., 1., 1.])


def test_direction_and_trajectory_gate_keep_corrections_between_zero_and_r4():
    records, path, correction = fixture()
    directional = trend_gate(records, correction, .5, 0.)
    np.testing.assert_array_equal(directional[:, 1], [0., 0., 1., 1.])
    trajectory = trajectory_gate(records, path, correction, 40., 110.)
    assert (trajectory >= 0.).all() and (trajectory <= 1.).all()
    np.testing.assert_array_equal(trajectory[0, 1:], 0.)
    assert trajectory[1, -1] == 0.


def test_confidence_requires_completed_feedback_and_combination_honors_the_low_block():
    records, path, correction = fixture()
    records["recent_slope_mg_dl_min"] = 0.
    settings = {"feedback_days": 14, "feedback_half_life": 4., "confidence_prior": 6, "min_feedback": 1}
    residual = np.full_like(path, 10.)
    stability, history = historical_confidence(records, residual, path, correction, settings, .5)
    np.testing.assert_array_equal(history.support, [0, 1, 2, 3])
    weighted = confidence_gate(correction, stability, history, 2, .5, settings)
    assert not weighted[:2].any() and weighted[2, 1] > 0.
    changed_future = residual.copy()
    changed_future[-1] = -100.
    stability2, history2 = historical_confidence(records, changed_future, path, correction, settings, .5)
    np.testing.assert_array_equal(stability, stability2)
    np.testing.assert_array_equal(history.values, history2.values)
    hard = low_guard(records, path, correction, 70.)
    combined = combine_gates(np.ones_like(hard), weighted, [history, history], settings, hard_guard=hard)
    assert np.all(combined <= hard)
