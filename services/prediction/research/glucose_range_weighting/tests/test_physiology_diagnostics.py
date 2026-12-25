from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import deployment_inputs, optimize, read_json
from physiology_diagnostics import fit_parameters, simulate_batch, simulate_one
from run_phase6 import CONFIG, delay_meals, oracle_sample, parameter_variant


def synthetic():
    history = np.zeros((73, 4), dtype=np.float64)
    history[:, 0] = np.linspace(132., 137., len(history))
    history[:, 1] = 1.1
    history[-26, 2] = 3.
    history[-25, 3] = 35.
    future = np.zeros((24, 3), dtype=np.float64)
    future[:, 0] = 1.1
    future[0, 1:] = [2., 18.]
    future[6, 1:] = [1.5, 22.]
    return history, future


@pytest.mark.parametrize("weight", [42.0, 70.0, 81.0])
def test_numerical_kernel_matches_native_at_original_and_widened_bounds(weight):
    history, future = synthetic()
    config = read_json(CONFIG)
    widened = np.array([config["oracle"]["bounds"][name] for name in optimize.PARAM_NAMES])
    theta = np.stack([optimize.NOMINAL, widened[:, 0], widened[:, 1]])
    history = np.repeat(history[None], len(theta), axis=0)
    future = np.repeat(future[None], len(theta), axis=0)
    native = optimize.simulate(*(torch.tensor(x, dtype=torch.float64) for x in (history, future, theta)), weight)
    fit, origin, _ = simulate_batch(history, future, theta, np.full(len(theta), weight))
    np.testing.assert_allclose(fit, native.numpy(), atol=1e-10, rtol=0.)
    np.testing.assert_allclose(origin, history[:, -1, 0], atol=1e-12, rtol=0.)


def test_alignment_variants_preserve_the_frozen_end_at_origin():
    history, future = synthetic()
    theta = np.asarray(optimize.NOMINAL)
    history[-1, 0] = 171.
    original, full, _ = simulate_one(history, future, theta, 70.)
    _, partial, _ = simulate_one(history, future, theta, 70., alignment=.5, origin_alignment=.5)
    _, no_alignment, _ = simulate_one(history, future, theta, 70., alignment=0., origin_alignment=0.)
    origin_only, origin, _ = simulate_one(history, future, theta, 70., alignment=0.)
    assert origin == pytest.approx(171.) and full == pytest.approx(171.)
    assert partial != pytest.approx(full) and no_alignment != pytest.approx(full)
    assert not np.allclose(original, origin_only)


def test_oracle_recovers_a_simulated_curve_and_preserves_the_feasible_start():
    history, future = synthetic()
    config = read_json(CONFIG)["oracle"]
    lower, upper = np.asarray(optimize.LOWER), np.asarray(optimize.UPPER)
    start = np.asarray(optimize.NOMINAL)
    truth = start * np.array([1.15, 1.25, .85, .76, 1.2, 1.05, .9])
    target, *_ = simulate_one(history, future, truth, 70.)
    before, *_ = simulate_one(history, future, start, 70.)
    fit = fit_parameters(history, future, target, lower, upper, [start, np.sqrt(lower * upper)], config)
    assert fit.mse < np.mean(np.square(before - target)) * .01
    assert (fit.theta >= lower).all() and (fit.theta <= upper).all()
    assert fit.mse <= fit.pre_verification_mse
    assert len(fit.summaries) == 3


def test_stratification_is_reproducible_and_keeps_every_present_cell():
    records = pd.DataFrame({
        "dataset": ["virtual"] * 30, "patient_id": np.repeat(["a", "b"], 15),
        "origin": pd.date_range("2026-01-01", periods=30, freq="2h"), "origin_glucose_mg_dl": [115.] * 30,
    })
    target = np.repeat(np.tile([55., 115., 200.], 10)[:, None], 24, axis=1)
    indexes, counts = oracle_sample(records, target, {"windows_per_patient_range_trend": 2}, 1.0, 42)
    repeated, _ = oracle_sample(records, target, {"windows_per_patient_range_trend": 2}, 1.0, 42)
    np.testing.assert_array_equal(indexes, repeated)
    assert len(set(indexes)) == 12
    assert counts.available.eq(5).all() and counts.sampled.eq(2).all()


def test_isolated_parameter_and_meal_inputs_keep_other_channels_intact():
    _, future = synthetic()
    future[-1, 2] = 5.
    future = future[None]
    shifted, deferred = delay_meals(future, 1)
    np.testing.assert_array_equal(shifted[:, :, :2], future[:, :, :2])
    assert shifted[:, :, 2].sum() + deferred == future[:, :, 2].sum()
    deployed = deployment_inputs(torch.from_numpy(future)).numpy()
    deployed_delayed, _ = delay_meals(deployed, 1)
    assert deployed_delayed[0, 1, 2] == 18. and deployed_delayed[0, 7, 2] == 0.
    theta = np.array([optimize.NOMINAL])
    altered = parameter_variant(theta, "tmax_g", 1.2)
    np.testing.assert_array_equal(np.delete(theta, 4, axis=1), np.delete(altered, 4, axis=1))
    assert altered[0, 4] == pytest.approx(theta[0, 4] * 1.2)
