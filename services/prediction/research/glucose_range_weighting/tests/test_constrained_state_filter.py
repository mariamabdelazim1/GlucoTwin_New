from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import optimize
from constrained_state_filter import BIOAVAILABLE_MMOL_PER_GRAM, GLUCOSE, equilibrium, filter_batch, observation_probes
from physiology_diagnostics import advance
from timing_state_diagnostics import replay_batch


def fixture():
    history = np.zeros((1, 73, 4))
    history[:, :, 0] = 120. + 25. * np.sin(np.arange(73) / 6.)
    history[:, :, 1] = 1.1
    history[:, 13, 2:] = [2., 35.]
    history[:, 68, 2:] = [2.5, 60.]
    theta = np.array([optimize.NOMINAL], dtype=np.float64)
    return history, theta


def estimate(history, theta, states, ukf, cap=.35):
    return filter_batch(history, theta, np.array(states), ukf, .5, .10, 8., 3, cap, 2.5)


@pytest.mark.parametrize("ukf", [False, True])
def test_zero_cap_reproduces_repeated_alignment(ukf):
    history, theta = fixture()
    anchor, _ = replay_batch(history, theta)
    filtered, covariance, detail = estimate(history, theta, [1,8,9], ukf, cap=0.)
    np.testing.assert_allclose(filtered, anchor, atol=1e-10, rtol=0.)
    assert detail[0, 0] == 24
    assert np.linalg.eigvalsh(covariance).min() > 0.


@pytest.mark.parametrize("ukf", [False, True])
def test_partial_filter_updates_eligible_hidden_states_and_keeps_origin_q1(ukf):
    history, theta = fixture()
    filtered, covariance, _ = estimate(history, theta, [1,8,9], ukf)
    anchor, _ = replay_batch(history, theta)
    np.testing.assert_allclose(filtered[:, 0] * GLUCOSE, history[:, -1, 0], atol=1e-10)
    np.testing.assert_allclose(filtered[:, 2:8], anchor[:, 2:8], atol=1e-10, rtol=0.)
    assert not np.allclose(filtered[:, [1,8,9]], anchor[:, [1,8,9]])
    assert filtered.min() >= 0. and np.linalg.eigvalsh(covariance).min() > 0.
    np.testing.assert_array_less(np.abs(filtered[:, [1,8,9]] - anchor[:, [1,8,9]]),
                                 .35 * anchor[:, [1,8,9]] + 1e-9)


@pytest.mark.parametrize("ukf", [False, True])
def test_no_meal_no_new_gut_mass_and_update_runs_only_after_completed_pair(ukf):
    history, theta = fixture()
    history[:, :, 3] = 0.
    filtered, _, detail = estimate(history, theta, [1,8,9], ukf)
    np.testing.assert_array_equal(filtered[:, 8:10], 0.)
    assert detail[0, 0] == 24
    before, _, stats = estimate(history[:, :72], theta, [1], ukf)
    assert stats[0, 0] == 23
    modified = history.copy()
    modified[0, -1, 0] = 90.
    np.testing.assert_array_equal(estimate(modified[:, :72], theta, [1], ukf)[0], before)
    after, _, stats = estimate(modified, theta, [1], ukf)
    assert stats[0, 0] == 24 and after[0,0] * GLUCOSE == 90.


def test_filter_can_track_a_known_hidden_q2_perturbation_in_synthetic_replay():
    history, theta = fixture()
    state = equilibrium(history[0,0], theta[0])
    state[1] *= 1.3
    truth = state.copy()
    scratch = np.empty((5, 10))
    for step in range(12):
        advance(truth, history[0,step,1:], theta[0], 70., 5, scratch)
        history[0,step+1,0] = truth[0] * GLUCOSE
    anchor, _ = replay_batch(history[:, :13], theta)
    for ukf in (False, True):
        estimated, _, _ = estimate(history[:, :13], theta, [1], ukf)
        assert abs(estimated[0,1] - truth[1]) < abs(anchor[0,1] - truth[1])


def test_observability_reuses_actual_state_transition_and_distinguishes_gut_paths():
    history, theta = fixture()
    signature, starting = observation_probes(
        history, theta, np.array([1,8,9]), np.array([10.,25.,25.]), 24, 3,
    )
    assert signature.shape == (1, 8, 3)
    assert starting.shape == (1, 3)
    assert np.linalg.matrix_rank(signature[0]) == 3


@pytest.mark.parametrize("ukf", [False, True])
def test_gut_estimate_remains_below_historical_delivered_mass(ukf):
    history, theta = fixture()
    history[:, :, 3] = 0.
    history[0,-2,3] = 15.
    history[0,-1,0] = 300.
    filtered, _, _ = estimate(history, theta, [1,8,9], ukf)
    assert 0. <= filtered[0, 8:10].sum() <= 15. * BIOAVAILABLE_MMOL_PER_GRAM + 1e-9
