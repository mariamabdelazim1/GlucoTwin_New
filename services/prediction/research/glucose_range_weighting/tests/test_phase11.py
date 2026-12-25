from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carb_calibration import TG
from common import optimize
from run_phase11 import corrected_parameters, objective_checks


def test_a0_correction_only_changes_tmax_g_and_preserves_fallback_and_bounds():
    lower, upper = np.array(optimize.LOWER), np.array(optimize.UPPER)
    base = np.tile((lower + upper) / 2., (4, 1))
    corrected = corrected_parameters(base, np.array([0., 100., -100., 10.]), np.array([1., 1., 1., 0.]))
    np.testing.assert_array_equal(corrected[[0, 3]], base[[0, 3]])
    np.testing.assert_array_equal(np.delete(corrected, TG, axis=1), np.delete(base, TG, axis=1))
    np.testing.assert_array_equal(corrected[[1, 2], TG], [upper[TG], lower[TG]])


def test_joint_objective_requires_both_ranges_and_unchanged_detection():
    a0 = {"experiment": "A0", "scenario": "known_inputs", "scope": "endpoint", "horizon_min": 60,
          "mae": 12., "low_threshold_accuracy": .6, "high_threshold_accuracy": .5, "normal_threshold_accuracy": .8,
          "low_recall": .4, "high_recall": .5, "low_false_positive_rate": .03, "high_false_positive_rate": .04,
          "balanced_threshold_accuracy": .6}
    good = {**a0, "experiment": "candidate", "low_threshold_accuracy": .61, "high_threshold_accuracy": .51}
    wrong = {**good, "experiment": "raises_false_highs", "high_false_positive_rate": .041}
    no_low = {**good, "experiment": "no_low_gain", "low_threshold_accuracy": .6}
    checks = objective_checks(pd.DataFrame([a0, good, wrong, no_low])).set_index("experiment")
    assert checks.objective_met.to_dict() == {"candidate": True, "raises_false_highs": False, "no_low_gain": False}
