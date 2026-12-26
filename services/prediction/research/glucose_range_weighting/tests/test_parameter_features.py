from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import optimize, research_loss
from evaluate_phase19_4 import personalize
from history_preprocessing import history_features
from parameter_features import ParameterFactory, PhysiologyObjective, active_amount, encoder_features, physiological_penalty


def history():
    values = torch.zeros((2, 289, 4))
    values[:, :, 0] = torch.arange(289.) * 0.25 + 110.
    values[:, :, 1] = 1.
    values[0, 50, 2] = 2.
    values[0, 53, 3] = 45.
    return values


def test_features_keep_original_channels_and_use_only_past_token_observations():
    raw = history()
    extras = ("velocity","iob","cob")
    baseline = history_features(raw, 0, None)[0]
    entered, valid = encoder_features(raw, extras)
    torch.testing.assert_close(entered[..., :4], baseline)
    assert valid.shape == (97, 8)
    assert not valid[0, 1] and not valid[0, 3]
    changed = raw.clone()
    changed[:, 60:] += 9.
    alternate, _ = encoder_features(changed, extras)
    torch.testing.assert_close(entered[:, :20], alternate[:, :20], rtol=0., atol=0.)
    torch.testing.assert_close(entered[:, -1, 4], torch.full((2,), 0.05))
    torch.testing.assert_close(entered[:, -1, 6], torch.zeros(2))


def test_observations_and_on_board_units_at_origin():
    raw = history()
    raw[:, :, 2:] = 0.
    raw[:, -1, 2:] = torch.tensor([4., 35.])
    entered, _ = encoder_features(raw, ("iob","cob"))
    torch.testing.assert_close(entered[0, -1, [4,6,7]], torch.tensor([4.,35.,35.]))
    torch.testing.assert_close(entered[0, :-1, [4,6,7]], torch.zeros((96,3)))
    rate = active_amount(torch.tensor([[0., 6., 0., 0.]]), 55., torch.arange(4))
    assert rate[0,0] == 0 and rate[0,1] == 6 and rate[0,1] > rate[0,2] > rate[0,3]
    raw[:, -1, 1] = 12.
    changed, _ = encoder_features(raw, ("iob","cob"))
    torch.testing.assert_close(changed[..., 5], entered[..., 5])


@pytest.mark.parametrize("extras,grouped", [(("velocity",),False), ((),True), (("iob","cob"),True)])
def test_model_initialization_preserves_nominal_physiology_and_parameter_order(extras, grouped):
    means = {"mean": [120.,1.,.05,3.], "scale": [22.,.3,.2,5.],
             "extra_mean": [0.] * 4, "extra_scale": [1.] * 4}
    recipe = {"extras": list(extras), "grouped_heads": grouped}
    model = ParameterFactory(recipe, means, {})(None)
    theta = model(history())
    torch.testing.assert_close(theta, torch.tensor(optimize.NOMINAL).expand_as(theta))
    if extras:
        assert model.core.gru.input_size == 8
        assert torch.count_nonzero(model.core.gru.weight_ih_l0[:, 4:]) == 0


def test_egp_loss_is_differentiable_and_preserves_original_forecast_and_prior():
    h = history()
    future = torch.zeros((2,24,3))
    future[:, :, 0] = 2.
    future[:, 0, 1] = 5.
    target = torch.full((2,24), 160.)
    theta = torch.tensor([optimize.NOMINAL] * 2).requires_grad_()
    with torch.no_grad():
        theta[:, 2] = .099
    original = optimize.simulate(h, future, theta)
    weights = dict(low=1., normal=1., high=1.)
    stock = research_loss(original, target, theta, weights)
    objective = PhysiologyObjective(optimize.advance, weights,
                                     {"negative_egp_weight": .5, "nonpositive_glucose_weight": 0.})
    with patch.object(optimize, "advance", objective.record):
        captured = optimize.simulate(h, future, theta)
    torch.testing.assert_close(captured, original)
    trace = torch.stack(objective.boundaries, dim=1)
    loss, point, prior = objective(captured, target, theta, h[:, -1, 0])
    torch.testing.assert_close(point, stock[1])
    torch.testing.assert_close(prior, stock[2])
    assert loss > stock[0] and not objective.boundaries
    gradient = torch.autograd.grad(physiological_penalty(trace, captured, .5, 0.), theta)[0]
    assert gradient[:,2].min() > 0.
    assert gradient[:,5].abs().max() < 1e-6
    assert physiological_penalty(torch.full((1,3), .5), torch.full((1,3), 90.), .5, 1.) == 0.
    assert physiological_penalty(torch.full((1,3), .5), torch.full((1,3), -5.), .5, 1.) > 0.


def test_frozen_gastric_correction_scales_only_tmax_g_with_bounds():
    base = np.array([optimize.NOMINAL])
    c4 = base.copy()
    c4[:,4] *= 0.7
    np.testing.assert_allclose(personalize(base, base, c4), c4)
    different = base.copy()
    different[:,4] = optimize.LOWER[4]
    corrected = personalize(different, base, c4)
    np.testing.assert_array_equal(corrected, different)


def test_s3_preserves_unfiltered_origin_on_invalid_replay():
    from evaluate_phase19_4 import apply_s3

    replay = history().numpy()[:, -73:]
    theta = np.array([optimize.NOMINAL] * len(replay))
    from timing_state_diagnostics import replay_batch
    anchor, _ = replay_batch(replay, theta)
    filtered = anchor.copy()
    filtered[:, 1] *= 0.9
    detail = np.zeros((len(anchor), 15))
    detail[0, 14] = 1e-3
    detail[1, 6] = 1.
    plan = {"filter": {"stride": 3, "innovation_clip_sd": 2.5}}
    rule = {"states": [1, 8, 9], "initial_sd": .35, "process_sd": .05,
            "observation_sd": 10., "relative_cap": .25}
    with patch("evaluate_phase19_4.filter_batch", return_value=(filtered, None, detail)):
        result, _, count = apply_s3(replay, theta, anchor, plan, rule)
    assert count == 1
    np.testing.assert_array_equal(result[0], filtered[0])
    np.testing.assert_array_equal(result[1], anchor[1])
