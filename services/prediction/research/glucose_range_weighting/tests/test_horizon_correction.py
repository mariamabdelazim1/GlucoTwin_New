from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from horizon_correction import anchored_weights, blend, fit_anchors, reliability_weights, tail_weights


def test_tails_preserve_exact_early_forecast_and_expected_120m_reference():
    frozen, reference = np.full((2, 24), 120.), np.full((2, 24), 100.)
    for exposure in (tail_weights(), tail_weights(smooth=True)):
        prediction = blend(frozen, reference, exposure)
        np.testing.assert_array_equal(prediction[:, :12], frozen[:, :12])
        np.testing.assert_array_equal(prediction[:, -1], reference[:, -1])
        assert (np.diff(prediction, axis=1) <= 0.).all()
    decay = tail_weights(20.)
    np.testing.assert_array_equal(decay[:12], 1.)
    assert decay[-1] == .125
    assert tail_weights(smooth=True)[12] > tail_weights()[12]


def test_fitted_anchors_are_horizon_specific_and_interpolated():
    gastric, frozen = np.full((4, 24), 100.), np.full((4, 24), 108.)
    target = gastric.copy()
    target[:, 5], target[:, 11] = 108., 106.
    recipes = {"early_floor": .75, "penalty": 0., "excursion_weight": 2.}
    result = fit_anchors(target, frozen, gastric, np.array(["a", "a", "b", "b"]), recipes)
    assert result == [1., .75, 0.]
    interpolated = anchored_weights(result)
    np.testing.assert_array_equal(interpolated[[5, 11, 23]], result)
    assert (np.diff(interpolated) <= 0.).all()


def test_adaptive_weights_do_not_use_an_unreleased_or_other_patient_outcome():
    cols = pd.date_range("2025-01-01", periods=4, freq="2h")
    records = pd.DataFrame({"dataset": "x", "split": "validation", "patient_id": ["a"] * 4 + ["b"] * 4,
                            "origin": np.tile(cols.to_numpy(), 2)})
    gastric, frozen = np.full((8, 24), 100.), np.full((8, 24), 108.)
    target = frozen.copy()
    rule = {"days": 7, "half_life": 2., "support_prior": 4., "gain_scale": 1.,
            "min_completed": 2, "early_floor": .9}
    initial = reliability_weights(records, target, frozen, gastric, rule)
    np.testing.assert_array_equal(initial[[0, 1, 4, 5], -1], 0.)
    assert initial[2, -1] > 0.
    target[3] = 120.
    target[4:] = 200.
    changed = reliability_weights(records, target, frozen, gastric, rule)
    np.testing.assert_array_equal(initial[:4], changed[:4])
