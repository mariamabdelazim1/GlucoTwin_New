from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from adaptive_calibration import Evidence
from carb_calibration import TG, RollingProfile
from common import optimize
from insulin_calibration import TI
from insulin_dynamics import SENSITIVITY, historical_shift, insulin_change, origin_context, robust_profiles, static_shift


def settings():
    return {"bolus_retention_minutes": 90., "meal_decay_minutes": 60., "meal_scale_g": 45.,
            "active_scale_u": 2., "trend_deadband": .35, "trend_scale": 1.5, "egp_risk_start": .72}


def test_origin_exposure_counts_the_known_origin_bolus_and_attenuates_meal_overlap():
    history = np.zeros((3, 289, 4))
    history[:, -4:, 0] = [145., 136., 122., 110.]
    history[:2, -1, 2] = 2.
    history[1, -1, 3] = 60.
    states = np.zeros((3, 10))
    states[:, 7] = .86
    context = origin_context(history, states, settings())
    np.testing.assert_allclose(context.insulin_on_board, [2., 2., 0.])
    np.testing.assert_allclose(context.egp_risk, .5)
    rule = {"family": "I1", "rise_log": .12, "fall_log": -.20, "meal_attenuation": .55}
    shift = static_shift(rule, context)
    np.testing.assert_allclose(shift, [-.20, -.09, 0.])
    sensitivity = static_shift({"family": "I2", "trend_logs": [0., 0., 0.],
                                "egp_log_reduction": .12, "meal_attenuation": .55}, context)
    np.testing.assert_allclose(sensitivity[:, 2], -.06)


def test_timing_and_sensitivity_preserve_the_other_parameters_and_bounds():
    raw = np.array([optimize.NOMINAL] * 2, dtype=np.float64)
    raw[0, TI] = optimize.LOWER[TI]
    raw[0, SENSITIVITY] = np.asarray(optimize.UPPER)[list(SENSITIVITY)]
    theta = insulin_change(raw, np.array([-.2, .1]), np.array([[.1, .2, .3], [-.2, .1, -.1]]))
    np.testing.assert_array_equal(theta[0], raw[0])
    fixed = sorted(set(range(raw.shape[1])) - {TI, *SENSITIVITY})
    np.testing.assert_array_equal(theta[:, fixed], raw[:, fixed])
    assert theta[1, TI] > raw[1, TI]
    assert theta[1, 0] < raw[1, 0]
    np.testing.assert_array_equal(insulin_change(raw), raw)


def historical_config():
    return {"lookback_days": [14], "minimum_meals": 1, "minimum_factor": .8, "grid_points": 9,
            "log_correction_penalty_mg_dl": 0., "horizon_weights": [.15, .45, .40],
            "gastric_nuisance_factors": [.85, 1., 1.15], "evidence_probe_strength": .25,
            "adaptive_meal_attenuation": .5,
            "adaptive_gate": {"minimum_responses": 2, "confidence_prior_responses": 1, "gain_scale": .1}}


def score_fixture():
    starts = pd.date_range("2026-01-01 12:00", periods=5, freq="D")
    keys = {"dataset": "PadovaBaseline", "patient_id": "a", "split": "development"}
    records = pd.DataFrame({**keys, "meal_start": starts, "response_end": starts + pd.Timedelta(hours=2)})
    origins = pd.DataFrame({**keys, "origin": [starts[0], starts[0] + pd.Timedelta(hours=2) - pd.Timedelta(minutes=5),
                                              starts[0] + pd.Timedelta(hours=2), starts[-1] + pd.Timedelta(hours=2)]})
    theta = np.array([optimize.NOMINAL] * len(records))
    return SimpleNamespace(records=records), origins, theta


@pytest.mark.parametrize("family,index", [("timing", TI), ("sensitivity", 0)])
def test_profile_needs_completed_responses_and_rejects_gastric_dependent_gain(family, index):
    episodes, origins, theta = score_fixture()

    def score(parameters):
        return 100. * (parameters[:, index] / theta[:, index] - .8)**2

    with patch("insulin_dynamics.episode_scorer", return_value=score):
        profiles, evidence, failures = robust_profiles(origins, episodes, theta, historical_config(), family)
    assert failures == 0
    np.testing.assert_array_equal(profiles[14].count, [0, 0, 1, 5])
    assert profiles[14].log_factor[2] < 0. and evidence[14].count[-1] >= 2

    def confounded(parameters):
        preferred = np.where(parameters[:, TG] < theta[:, TG], .8, 1.2)
        return 100. * (parameters[:, index] / theta[:, index] - preferred)**2

    with patch("insulin_dynamics.episode_scorer", return_value=confounded):
        profiles, _, _ = robust_profiles(origins, episodes, theta, historical_config(), family)
    np.testing.assert_array_equal(profiles[14].log_factor, 0.)


def test_adaptive_correction_checks_release_time_and_falls_back_on_weak_evidence():
    origins = pd.DataFrame({"origin": [pd.Timestamp("2026-01-01 12:00")] * 2})
    complete = np.array(["2026-01-01T12:00"] * 2, dtype="datetime64[ns]")
    profile = RollingProfile(np.array([-.2, -.2]), np.array([3, 3]), complete.copy())
    e = Evidence(np.array([3, 1]), np.array([.6, .7]), np.array([1., 1.]), complete.copy())
    context = SimpleNamespace(active=np.ones(2), meal_exposure=np.zeros(2))
    rule = {"strength_cap": .35}
    result = historical_shift(origins, context, profile, e, rule, historical_config())
    assert result[0] < 0. and result[1] == 0.
    e.latest_response_end[0] += np.timedelta64(5, "m")
    with pytest.raises(AssertionError, match="before completion"):
        historical_shift(origins, context, profile, e, rule, historical_config())
