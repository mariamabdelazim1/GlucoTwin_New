from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

import numpy as np
import pytest
import torch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import common


def test_glucose_range_assignment_boundaries():
    target = torch.tensor([69.99, 70.0, 180.0, 180.01])
    masks = common.range_masks(target)
    assert masks["low"].tolist() == [True, False, False, False]
    assert masks["normal"].tolist() == [False, True, True, False]
    assert masks["high"].tolist() == [False, False, False, True]


def test_threshold_accuracy_is_strict_at_22_and_30():
    target = np.array([50.0, 100.0, 200.0, 200.0])
    prediction = np.array([72.0, 122.0, 230.0, 229.999])
    assert common.threshold_correct(prediction, target).tolist() == [False, False, False, True]


def test_weighted_loss_matches_manual_calculation():
    prediction = torch.tensor([[60.0, 100.0, 200.0]])
    target = torch.tensor([[50.0, 100.0, 190.0]])
    multipliers = {"low": 2.0, "normal": 1.0, "high": 3.0}
    pointwise = common.pointwise_forecast_loss(prediction, target)
    manual_weights = torch.tensor([[2.0, 1.0, 6.0]])
    expected = (pointwise * manual_weights).sum() / manual_weights.sum()
    assert torch.allclose(common.weighted_forecast_loss(prediction, target, multipliers), expected)


def test_unit_additional_weights_reproduce_reconstructed_original_loss():
    prediction = torch.tensor([[60.0, 100.0, 200.0]])
    target = torch.tensor([[50.0, 100.0, 190.0]])
    pointwise = common.pointwise_forecast_loss(prediction, target)
    original_base_weights = torch.tensor([[1.0, 1.0, 2.0]])
    expected = (pointwise * original_base_weights).sum() / original_base_weights.sum()
    actual = common.weighted_forecast_loss(prediction, target, {"low": 1.0, "normal": 1.0, "high": 1.0})
    assert torch.allclose(actual, expected)


def test_horizon_indexes():
    prediction = np.arange(48).reshape(2, 24)
    target = prediction + 1
    for minutes, index in {30: 5, 60: 11, 120: 23}.items():
        p, y = common.endpoint_arrays(prediction, target, minutes)
        assert np.array_equal(p, prediction[:, index])
        assert np.array_equal(y, target[:, index])


def test_mae_rmse_bias_and_quantiles():
    metrics = common.regression_metrics(np.array([80.0, 110.0]), np.array([100.0, 100.0]))
    assert metrics["mae"] == pytest.approx(15.0)
    assert metrics["rmse"] == pytest.approx(np.sqrt(250.0))
    assert metrics["bias"] == pytest.approx(-5.0)
    assert metrics["median_absolute_error"] == pytest.approx(15.0)


def test_detection_precision_recall_and_f1():
    target = np.array([50.0, 60.0, 100.0, 120.0])
    prediction = np.array([60.0, 80.0, 60.0, 100.0])
    metrics = common.detection_metrics(prediction, target, "low")
    assert (metrics["tp"], metrics["fp"], metrics["fn"], metrics["tn"]) == (1, 1, 1, 1)
    assert metrics["precision"] == pytest.approx(0.5)
    assert metrics["recall"] == pytest.approx(0.5)
    assert metrics["f1"] == pytest.approx(0.5)


def test_empty_ranges_are_explicitly_none():
    metrics = common.regression_metrics(np.array([100.0, 110.0]), np.array([100.0, 110.0]))
    assert metrics["low_n"] == 0 and metrics["low_mae"] is None
    assert metrics["high_n"] == 0 and metrics["high_threshold_accuracy"] is None
    assert metrics["balanced_mae"] is None and metrics["balanced_threshold_accuracy"] is None


def test_severe_event_detection_uses_strict_boundaries():
    target = [53, 54, 250, 251]
    assert common.detection_metrics([54, 53, 250, 251], target, "severe_low")["fn"] == 1
    assert common.detection_metrics([53, 54, 251, 250], target, "extreme_high")["fp"] == 1


def test_splits_do_not_overlap_and_testing_is_not_loaded():
    data = common.load_research_data()
    development = set(data.frame.loc[data.frame.split == "development", "patient_id"])
    validation = set(data.frame.loc[data.frame.split == "validation", "patient_id"])
    assert not development & validation
    assert set(data.frame.split.unique()) == {"development", "validation"}
    assert not data.compatibility["testing_rows_loaded"]


def test_window_has_no_future_glucose_leakage():
    data = common.load_research_data()
    bundle = common.build_windows(data.frame, "validation")
    history, future, target = [tensor[0] for tensor in bundle.dataset.tensors]
    assert history.shape == (289, 4) and future.shape == (24, 3) and target.shape == (24,)
    assert future.shape[-1] == len(common.FEATURES) - 1
    assert "target" not in inspect.signature(common.optimize.simulate).parameters
    record = bundle.records.iloc[0]
    group = data.frame[(data.frame.dataset == record.dataset) & (data.frame.patient_id == record.patient_id)].reset_index(drop=True)
    index = int(record.local_index)
    assert target[0].item() == pytest.approx(group.cgm_mg_dl.iloc[index + 1], abs=1e-5)
    assert history[-1, 0].item() == pytest.approx(group.cgm_mg_dl.iloc[index], abs=1e-5)


def test_production_artifact_hashes_are_unchanged():
    assert common.sha256(common.BASELINE) == common.EXPECTED_CHECKPOINT_SHA
    assert common.sha256(common.PREDICTION / "optimize.py") == common.MODEL_SOURCE_SHA
    assert common.sha256(common.PREDICTION / "final_model_adapter.py") == "22522d4f3cb12169b0a57192844c7126293be13aaedc33085ce8e7566732b154"
    # Phase 30 deliberately integrates R6 at the service entry point.
    # Its behavior is checked by test_r6_integration and the authenticated E2E test.


def test_configuration_is_deterministic_and_frozen():
    first = json.loads(common.CONFIG_PATH.read_text())
    second = json.loads(common.CONFIG_PATH.read_text())
    assert first == second
    assert first["frozen_before_candidate_results"] is True
    assert first["initial_seed"] == 42 and first["robustness_seeds"] == [123, 2026]
    assert list(first["experiments"]) == ["A1", "W1", "W2", "W3", "W4", "W5", "W6", "W7"]


def test_finite_gradients_and_simulator_outputs():
    data = common.load_research_data()
    bundle = common.build_windows(data.frame, "validation")
    history, future, target = [tensor[:2] for tensor in bundle.dataset.tensors]
    model = common.build_model(data.final); model.train()
    theta = model(history); prediction = common.optimize.simulate(history, future, theta, 70.0, 5)
    loss, _, _ = common.research_loss(prediction, target, theta, {"low": 1.0, "normal": 1.0, "high": 1.0})
    loss.backward()
    assert torch.isfinite(prediction).all() and (prediction > 0).all()
    assert torch.isfinite(theta).all()
    assert all(parameter.grad is None or torch.isfinite(parameter.grad).all() for parameter in model.parameters())
