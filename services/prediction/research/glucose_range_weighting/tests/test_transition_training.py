from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import pointwise_forecast_loss, weighted_forecast_loss
from phase2_reporting import paired_changes
from run_phase3 import context, checked_calibration
from transition_loss import A1_MULTIPLIERS, TransitionObjective, auxiliary_loss, transition_mask
from transition_metrics import diagnostic_rows


def test_t1_multiplies_each_crossing_and_retains_a1_high_weight():
    target = torch.tensor([[69., 70., 180., 181.], [200., 65., 160., 190.]])
    forecast = target + torch.tensor([[4., 8., 12., 16.], [20., 24., 28., 32.]])
    origin = torch.tensor([70., 181.])
    assert transition_mask(target, origin).tolist() == [[True, False, False, True], [False] * 4]
    theta = torch.ones((2, 7))
    objective = TransitionObjective("T1", {"multiplier": 2.0}, None, "test")
    _, result, _ = objective(forecast, target, theta, origin)
    weights = torch.tensor([[2., 1., 1., 4.], [2., 1., 1., 2.]])
    expected = (pointwise_forecast_loss(forecast, target) * weights).sum() / weights.sum()
    torch.testing.assert_close(result, expected)
    _, no_crossing_result, _ = objective(forecast, target, theta, torch.tensor([69., 181.]))
    torch.testing.assert_close(no_crossing_result, weighted_forecast_loss(forecast, target, A1_MULTIPLIERS))


def test_t2_penalizes_offset_at_origin_even_if_future_steps_are_parallel():
    origin = torch.tensor([100.])
    target = torch.tensor([[105., 110.]])
    expected = torch.tensor(0.25)
    result = auxiliary_loss("T2", target + 10, target, origin, {"step_scale_mg_dl": 10.0})
    torch.testing.assert_close(result, expected)


def test_t3_opposite_direction_penalty_and_noise_floor():
    settings = {"noise_floor_mg_dl": 3.0, "step_scale_mg_dl": 10.0}
    origin = torch.tensor([100.])
    targets = torch.tensor([[103., 105.]])
    prediction = torch.tensor([[95., 90.]], requires_grad=True)
    loss = auxiliary_loss("T3", prediction, targets, origin, settings)
    assert float(loss.detach()) == pytest.approx(0.125)
    loss.backward()
    torch.testing.assert_close(prediction.grad, torch.tensor([[-0.05, 0.0]]))
    assert auxiliary_loss("T3", prediction, torch.tensor([[102., 104.]]), origin, settings).item() == 0


def test_t4_uses_all_interval_lengths_and_origin():
    origin = torch.tensor([100.])
    target = torch.full((1, 24), 100.)
    settings = {"interval_scales_mg_dl": {"15": 25.0, "30": 35.0, "60": 50.0}}
    expected = sum(0.5 * (10 / scale) ** 2 / (25 - int(minutes) // 5)
                   for minutes, scale in settings["interval_scales_mg_dl"].items()) / 3
    loss = auxiliary_loss("T4", target + 10, target, origin, settings)
    assert loss.item() == pytest.approx(expected)
    assert auxiliary_loss("T4", target, target, origin, settings).item() == 0


@pytest.mark.parametrize("name", ["T2", "T3", "T4"])
def test_auxiliaries_are_finite_and_start_at_equal_calibrated_scale(name):
    _, settings, provenance = context()
    calibration = checked_calibration(provenance)
    weighted = calibration["coefficients"][name] * calibration["unscaled_auxiliary_losses_at_a0"][name]
    assert weighted == pytest.approx(0.2 * calibration["a1_forecast_loss_at_a0"])
    origin = torch.tensor([100.])
    actual = torch.linspace(105., 220., 24).unsqueeze(0)
    forecast = torch.linspace(95., 65., 24).unsqueeze(0).requires_grad_()
    objective = TransitionObjective(name, settings["experiments"][name], calibration["coefficients"][name], "test")
    loss, _, _ = objective(forecast, actual, torch.ones((1, 7)), origin)
    loss.backward()
    assert torch.isfinite(loss)
    assert torch.isfinite(forecast.grad).all()
    assert forecast.grad.abs().sum() > 0


def test_diagnostic_cohorts_and_direction_use_actual_targets():
    records = pd.DataFrame({"origin_glucose_mg_dl": [100., 100.], "recent_slope_mg_dl_min": [1.2, -1.0],
                            "minutes_since_last_meal": [30., 31.], "minutes_since_last_bolus": [np.inf, 0.]})
    target = np.stack([100 + np.arange(1, 25) * 8, 100 - np.arange(1, 25) * 4])
    prediction = np.stack([100 - np.arange(1, 25), 100 - np.arange(1, 25) * 2])
    config = {"rapid_slope_mg_dl_min": 1., "recent_event_minutes": 30,
              "direction_noise_floor_mg_dl_per_step": 3.}
    validation = type("Validation", (), {"records": records})()
    frame = pd.DataFrame(diagnostic_rows("known_inputs", prediction, target, validation, config))
    endpoint = frame[frame.horizon_min.eq(60)].set_index("cohort")
    assert endpoint.loc["normal_to_high", "n"] == endpoint.loc["normal_to_low", "n"] == 1
    assert endpoint.loc["normal_to_high", "opposite_direction_rate"] == 1
    assert endpoint.loc["normal_to_low", "direction_error_rate"] == 0
    assert endpoint.loc["normal_to_high", "slope_mae_mg_dl_min"] == pytest.approx(1.8)
    assert endpoint.loc["post_meal", "n"] == endpoint.loc["post_bolus", "n"] == 1


def test_frozen_baseline_is_broadcast_only_for_paired_deltas():
    frame = pd.DataFrame({"experiment": ["A0", "T1", "T1", "T1"], "seed": [42, 42, 123, 2026],
                          "horizon_min": [60] * 4, "mae": [4., 3., 5., 2.]})
    delta = paired_changes(frame, [("T1", "A0")], ["mae"], ["horizon_min"])
    assert delta.sort_values("seed").mae.tolist() == [-1., 1., -2.]
