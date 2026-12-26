from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carb_calibration import TG
from carbohydrate_timing import adaptive_time, delivery_evidence, delivery_template, path_times, simulate_absorption, spread_delivery
from common import optimize
from physiology_diagnostics import simulate_batch
from run_phase19_2 import personalize


def forecast_inputs():
    replay = np.zeros((2, 73, 4))
    replay[:, :, 0] = np.linspace(100., 130., 73)
    replay[:, :, 1] = .9
    replay[:, -4, 3] = 15.
    replay[:, -1, 3] = 20.
    future = np.zeros((2, 24, 3))
    future[:, :, 0] = .9
    future[:, 0, 1:3] = [3., 20.]
    future[:, -1, 2] = 35.
    theta = np.broadcast_to(optimize.NOMINAL, (2, 7)).copy()
    return replay, future, theta


def test_delivery_is_causal_conserves_mass_and_never_duplicates_origin():
    replay, future, _ = forecast_inputs()
    template = np.array([[.25, .5, .25]])
    history, out, deferred = spread_delivery(replay, future, template, [])
    np.testing.assert_array_equal(history[:, :, :3], replay[:, :, :3])
    np.testing.assert_array_equal(out[:, :, :2], future[:, :, :2])
    np.testing.assert_array_equal(out[0, :3, 2], [5., 10., 5.])
    np.testing.assert_array_equal(deferred, [26.25, 26.25])
    assert history[0, :-1, 3].sum() + out[0, :, 2].sum() + deferred[0] == 70.
    altered = future.copy()
    altered[:, 1:, 2] += 55.
    new_history, new_future, _ = spread_delivery(replay, altered, template, [])
    np.testing.assert_array_equal(new_history, history)
    np.testing.assert_array_equal(new_future[:, 0], out[:, 0])


def test_template_uses_only_explicit_development_patients_and_exact_complete_courses():
    base = pd.DataFrame({
        "dataset": "PadovaBaseline", "split": "development",
        "carbs_g": [0., 40., 0., 0., 0., 80., 0., 0., 0.],
        "consumed_carbs_g": [0., 10., 30., 0., 0., 50., 10., 0., 0.],
    })
    frame = pd.concat([base.assign(patient_id="held", consumed_carbs_g=[0., 40., 0., 0., 0., 80., 0., 0., 0.]),
                       base.assign(patient_id="fit")])
    audit, evidence = delivery_evidence(frame, 3, [60])
    assert audit.matched_meals.sum() == 3
    np.testing.assert_array_equal(delivery_template(evidence, {"fit"}, 1, 3), [[.25, .75, 0.], [1., 0., 0.]])
    with pytest.raises(ValueError, match="development-only"):
        delivery_evidence(frame.assign(split="validation"), 3, [60])


def test_dual_absorption_preserves_alignment_egp_and_carbohydrate_mass():
    replay, future, theta = forecast_inputs()
    anchor, origin, negative = simulate_batch(replay, future, theta, np.full(len(theta), 70.))
    times = theta[:, TG]
    identity, _, ref_egp, mass, actual_origin = simulate_absorption(replay, future, theta, times, times, 0.)
    np.testing.assert_allclose(identity, anchor, rtol=0, atol=1e-10)
    np.testing.assert_allclose(mass, 0., atol=1e-10)
    np.testing.assert_array_equal(actual_origin, origin)
    np.testing.assert_array_equal(ref_egp, negative)
    fast, slow, fraction = path_times(theta, {"fast_factor": .55, "slow_factor": 1.6, "slow_fraction": .5})
    trial, rates, new_egp, mass, new_origin = simulate_absorption(replay, future, theta, fast, slow, fraction)
    assert np.all(fast >= optimize.LOWER[TG]) and np.all(slow <= optimize.UPPER[TG])
    assert np.all(rates >= 0.) and not np.allclose(identity, trial)
    np.testing.assert_allclose(mass, 0., rtol=0, atol=1e-10)
    np.testing.assert_array_equal(new_egp, negative)
    np.testing.assert_array_equal(new_origin, origin)
    changed = future.copy()
    changed[:, 10:, 2] += 70.
    later, *_ = simulate_absorption(replay, changed, theta, fast, slow, fraction)
    np.testing.assert_array_equal(later[:, :10], trial[:, :10])


def test_adaptive_time_changes_only_tmax_and_requires_an_observed_rise():
    replay, _, theta = forecast_inputs()
    replay[0, -4:, 0] = [100., 113., 125., 148.]
    replay[1, -4:, 0] = [140., 136., 131., 122.]
    result = adaptive_time(theta, replay, {"minimum_factor": .6, "age_minutes": 60, "min_slope": 1.})
    np.testing.assert_array_equal(np.delete(result, TG, axis=1), np.delete(theta, TG, axis=1))
    assert result[0, TG] < theta[0, TG]
    np.testing.assert_array_equal(result[1], theta[1])


def test_historical_personalization_requires_completed_response_and_falls_back():
    from types import SimpleNamespace

    from carb_calibration import RollingProfile

    _, _, theta = forecast_inputs()
    end = np.array(["2026-01-01T12:00", "2026-01-01T11:00"], dtype="datetime64[ns]")
    records = pd.DataFrame({"origin": [pd.Timestamp("2026-01-01T12:00")] * 2})
    profile = RollingProfile(np.array([-.3, .2]), np.array([5, 2]), end)
    prepared = SimpleNamespace(theta={"A0+G2": theta, "A0": theta}, profiles={14: profile}, records=records)
    plan = {"profile": {"context": {"minimum_meals": 4}, "support_prior": 6}}
    rule = {"days": 14, "blend": .5}
    corrected = personalize(prepared, rule, plan)
    assert corrected[0, TG] < theta[0, TG]
    np.testing.assert_array_equal(corrected[1], theta[1])
    end[0] += np.timedelta64(5, "m")
    with pytest.raises(AssertionError, match="unfinished"):
        personalize(prepared, rule, plan)
