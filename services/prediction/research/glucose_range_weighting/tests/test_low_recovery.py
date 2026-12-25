from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import pointwise_forecast_loss, range_weight_tensor
from low_recovery_loss import RecoveryObjective, falling_loss, point_loss
from phase5_5_reporting import recovery_checks
from run_phase5_5 import checked_calibration, context
from transition_loss import A1_MULTIPLIERS, TransitionObjective


@pytest.mark.parametrize(("name", "low", "high"), [
    ("R1", 1.25, 2.), ("R2", 1.5, 2.), ("R3", 2., 2.),
    ("R4", 1., 2.), ("R5", 1., 2.), ("R6", 1., 1.5),
])
def test_static_pointwise_weights_preserve_boundaries(name, low, high):
    protocol = context()
    objective = RecoveryObjective(protocol.settings["experiments"][name], {}, 0., {}, {})
    actual = torch.tensor([[60., 70., 180., 200., 68.]])
    torch.testing.assert_close(range_weight_tensor(actual, objective.multipliers),
                               torch.tensor([[low, 1., 1., high, low]]))


def test_r4_only_doubles_low_target_overprediction():
    actual = torch.tensor([[60., 69., 60., 70., 180., 185.]])
    prediction = torch.tensor([[73., 51., 60., 90., 210., 210.]], requires_grad=True)
    weights = torch.tensor([[2., 1., 1., 1., 1., 2.]])
    forecast = point_loss(prediction, actual, A1_MULTIPLIERS, low_overprediction=2.)
    expected = (pointwise_forecast_loss(prediction, actual) * weights).sum() / weights.sum()
    torch.testing.assert_close(forecast, expected)
    forecast.backward()
    assert prediction.grad[0, 0] > 0 and prediction.grad[0, 1] < 0


def test_r5_underestimated_decline_uses_origin_and_ignores_noise():
    origin = torch.tensor([100.])
    actual = torch.tensor([[94., 92., 90., 94.]])
    prediction = torch.tensor([[97., 100., 102., 106.]], requires_grad=True)
    loss = falling_loss(prediction, actual, origin, noise_floor=3., scale=6.)
    torch.testing.assert_close(loss, torch.tensor(0.125))
    loss.backward()
    torch.testing.assert_close(prediction.grad, torch.tensor([[1 / 12, 0., 0., 0.]]))
    assert falling_loss(actual - 2, actual, origin, 3., 6.).item() == 0.
    assert falling_loss(prediction, torch.tensor([[98., 96., 94., 93.]]), origin, 3., 6.).item() == 0.


def test_t4_and_physiological_prior_are_preserved():
    protocol = context()
    falling = checked_calibration(protocol)
    assert falling["development_windows"] == protocol.provenance["development_windows"]
    assert falling["coefficient"] * falling["unscaled_falling_loss"] == pytest.approx(
        falling["initial_fraction_of_point_loss"] * falling["initial_point_loss"],
    )
    shape = protocol.phase3["experiments"]["T4"]
    origin, theta = torch.tensor([130.]), torch.ones(1, 7)
    actual = torch.linspace(125., 10., 24).unsqueeze(0)
    forecast = actual + torch.arange(1, 25).unsqueeze(0)
    baseline = TransitionObjective("T4", shape, protocol.shape_coefficient, "test")
    recovery = RecoveryObjective({"falling_trend": True}, shape, protocol.shape_coefficient, falling, {})
    total, point_shape, prior = baseline(forecast, actual, theta, origin)
    r5_total, r5_point_shape, r5_prior = recovery(forecast, actual, theta, origin)
    extra = falling["coefficient"] * falling_loss(forecast, actual, origin, 3., falling["scale_mg_dl"])
    assert extra > 0
    torch.testing.assert_close(r5_total, total + extra)
    torch.testing.assert_close(r5_point_shape, point_shape + extra)
    torch.testing.assert_close(r5_prior, prior)


def test_extended_acceptance_requires_recall_and_controls_false_alarms():
    keys = {"scenario": "known_inputs", "horizon_min": 60, "seed": 42}
    metrics = {"low_threshold_accuracy": .65, "normal_threshold_accuracy": .76, "high_threshold_accuracy": .53,
               "threshold_accuracy": .72, "false_low_count": 60, "missed_low_count": 22}
    rows = [
        {**keys, **metrics, "experiment": name, "low_recall": recall, "low_false_positive_rate": fpr}
        for name, recall, fpr in (("A0", .25, .01), ("R1", .249, .01), ("R2", .26, .021), ("R3", .25, .02))
    ]
    acceptance = pd.DataFrame([{**keys, "experiment": name, "accepted": True} for name in ("R1", "R2", "R3")])
    result = recovery_checks(pd.DataFrame(rows), acceptance, context().settings).set_index("experiment")
    assert result.accepted.all() and result.all_accuracy_targets.all()
    assert result.low_recall_recovered.to_dict() == {"R1": False, "R2": True, "R3": True}
    assert result.low_fpr_within_margin.to_dict() == {"R1": True, "R2": False, "R3": True}
    assert result.accepted_with_recovery.to_dict() == {"R1": False, "R2": False, "R3": True}
