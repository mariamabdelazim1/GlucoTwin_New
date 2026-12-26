from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import optimize
from timing_state_diagnostics import (
    fit_window, forecast_batch, glucose_from_trace, perturb_hidden, replay_batch, replay_states, state_forecast,
)


def fixture():
    history = np.zeros((73, 4), dtype=np.float32)
    history[:, 0], history[:, 1] = np.linspace(100, 130, 73), 1.
    history[40, 2:] = [2., 25.]
    future = np.zeros((24, 3), dtype=np.float32)
    future[:, 0] = 1.
    future[2, 2] = 40.
    return history, future, np.asarray(optimize.NOMINAL)


def test_exposed_replay_preserves_q1_and_matches_native_forecast():
    history, future, theta = fixture()
    state, innovation = replay_batch(history[None], theta[None])
    trace = forecast_batch(state, future[None], theta[None])
    native = optimize.simulate(*[torch.tensor(array[None], dtype=torch.float32) for array in (history, future, theta)]).numpy()
    np.testing.assert_allclose(glucose_from_trace(trace), native, atol=.003, rtol=0.)
    np.testing.assert_allclose(glucose_from_trace(state), history[-1, 0], atol=1e-9)
    assert innovation.shape == (1, 72)
    changed = perturb_hidden(state, "all_hidden", .2)
    np.testing.assert_array_equal(changed[:, 0], state[:, 0])


def test_single_parameter_oracle_keeps_all_other_outputs_and_observed_q1():
    history, future, theta = fixture()
    baseline, _ = replay_states(history, theta)
    true = theta.copy()
    true[4] = 65.
    target_state, _ = replay_states(history, true)
    target = glucose_from_trace(state_forecast(target_state, future, true))
    config = {"state_scale_floor": [0., 5., 400., 400., 3., .01, .01, .1, 12., 12.],
              "state_relative_limit": .5, "max_evaluations": 1, "verification_evaluations": 35}
    fit = fit_window(history, future, target, theta.astype(np.float32), baseline, (4,), (), config)
    np.testing.assert_allclose(fit.theta[4], true[4], atol=.02)
    np.testing.assert_array_equal(np.delete(fit.theta, 4), np.delete(theta.astype(np.float32), 4))
    assert fit.origin[0] == baseline[0]


def test_state_only_fit_cannot_modify_observed_glucose_or_parameters():
    history, future, theta = fixture()
    baseline, _ = replay_states(history, theta)
    changed = perturb_hidden(baseline, "q2", .3)
    target = glucose_from_trace(state_forecast(changed, future, theta))
    config = {"state_scale_floor": [0., 5., 400., 400., 3., .01, .01, .1, 12., 12.],
              "state_relative_limit": .5, "max_evaluations": 35}
    fit = fit_window(history, future, target, theta, baseline, (), (1,), config)
    np.testing.assert_array_equal(fit.theta, theta)
    assert fit.origin[0] == baseline[0]
    np.testing.assert_allclose(fit.origin[1], changed[1], atol=.001)
