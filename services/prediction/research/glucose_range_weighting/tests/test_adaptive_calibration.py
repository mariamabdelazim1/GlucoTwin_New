from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from adaptive_calibration import Evidence, origin_known_controls, rolling_evidence, rule_strength
import run_experiment as base
from common import FEATURES, WindowBundle, read_json
from phase6_reporting import metric_row
from phase8_9_reporting import patient_macro, pooled_patients
from run_phase8 import CONFIG, ColdStartFactory, patient_folds, select_fold_rows
from transition_loss import A1_MULTIPLIERS


def test_prior_prediction_uses_only_available_therapy():
    inputs = np.arange(2 * 24 * 3, dtype=float).reshape(2, 24, 3)
    controls = origin_known_controls(inputs)
    np.testing.assert_array_equal(controls[:, :, 0], np.broadcast_to(inputs[:, :1, 0], (2, 24)))
    np.testing.assert_array_equal(controls[:, 0, 1:], inputs[:, 0, 1:])
    assert np.count_nonzero(controls[:, 1:, 1:]) == 0


def test_evidence_only_uses_released_same_patient_same_direction_responses():
    start = pd.Timestamp("2027-01-01")
    meals = pd.DataFrame({
        "dataset": "fixture", "patient_id": ["a", "a", "a", "b"], "split": "validation",
        "meal_start": [start + pd.Timedelta(hours=h) for h in (0, 3, 6, 0)],
        "response_end": [start + pd.Timedelta(hours=h) for h in (2, 5, 8, 2)],
    })
    origins = pd.DataFrame({
        "dataset": "fixture", "patient_id": ["a", "a", "a", "a", "b"], "split": "validation",
        "origin": [start + pd.Timedelta(hours=h) for h in (1, 2, 7, 8, 8)],
    })
    factors = np.array([-0.2, -0.2, 0.2, -0.2, -0.2])
    past = np.array([-0.2, 0.2, -0.2, -0.2])
    scores = np.array([1., -2., 8., 4.])
    result = rolling_evidence(origins, factors, meals, past, scores, [14])[14]
    np.testing.assert_array_equal(result.count, [0, 1, 1, 2, 1])
    np.testing.assert_allclose(result.mean_gain, [0., 1., -2., 4.5, 4.])
    scores[2] = 9000.
    changed = rolling_evidence(origins, factors, meals, past, scores, [14])[14]
    np.testing.assert_array_equal(result.mean_gain[:3], changed.mean_gain[:3])
    assert result.latest_response_end[1] == origins.origin.iloc[1].to_datetime64()
    origins.loc[0, "split"] = "testing"
    with pytest.raises(ValueError, match="authorized split"):
        rolling_evidence(origins, factors, meals, past, scores, [14])


def test_strength_has_fallback_and_respects_its_limit():
    evidence = Evidence(np.array([3, 8, 8, 8, 32]), np.array([1., -1., 1., 0.2, 4.]),
                        np.array([1., .6, .4, .75, 1.]), np.full(5, np.datetime64("NaT", "ns")))
    binary = {"variant": "G1", "minimum_responses": 4, "minimum_gain": 0.1}
    continuous = {"variant": "G2", "minimum_responses": 4, "gain_scale": .5, "strength_cap": .5,
                  "confidence_prior_responses": 8}
    np.testing.assert_allclose(rule_strength(binary, evidence, .25), [0, 0, 0, .25, .25])
    result = rule_strength(continuous, evidence, .25)
    assert (result[:3] == 0.).all() and 0. < result[3] < result[4] <= .5


def test_cross_validation_separates_patients_and_fits_normalization_on_training_only():
    records = pd.DataFrame({
        "dataset": "fixture", "patient_id": [f"{age}#{index}" for age in ("child", "adolescent", "adult")
                                            for index in range(6)],
        "split": "development", "source_minute_count": 5,
    })
    for index, feature in enumerate(FEATURES):
        records[feature] = np.arange(len(records)) + 20. + index
    assignment = patient_folds(records, read_json(CONFIG))
    pd.testing.assert_frame_equal(assignment, patient_folds(records, read_json(CONFIG)))
    assert assignment.groupby("fold").size().tolist() == [6, 6, 6]
    excluded = select_fold_rows(records, assignment, 2)
    fit = records[~excluded]
    factory = ColdStartFactory(fit, {})
    torch.manual_seed(42)
    model = factory(None).eval()
    different = records.copy()
    different.loc[excluded, FEATURES] = 10000.
    assert ColdStartFactory(different[~excluded], {}).signature == factory.signature
    np.testing.assert_allclose(model.core.mean.detach().numpy(), fit[FEATURES].mean(axis=0))
    with torch.inference_mode():
        parameters = model(torch.ones(2, 289, 4)).numpy()
    np.testing.assert_allclose(parameters[0], [0.00512, 0.00082, 0.052, 55., 40., 0.0161, 0.0097], rtol=1e-5)
    records.loc[0, "split"] = "testing"
    with pytest.raises(ValueError, match="development only"):
        patient_folds(records, read_json(CONFIG))


def test_patient_macro_does_not_weight_by_window_count_or_impute_missing_ranges():
    one = metric_row(np.repeat(100., 10), np.repeat(100., 10))
    two = metric_row(np.array([100.]), np.array([65.]))
    rows = pd.DataFrame([{"experiment": "G0", "patient_id": "a", **one},
                         {"experiment": "G0", "patient_id": "b", **two}])
    pooled = pooled_patients(rows, ["experiment"]).iloc[0]
    macro = patient_macro(rows, ["experiment"]).iloc[0]
    assert pooled.threshold_accuracy == pytest.approx(10 / 11)
    assert macro.threshold_accuracy == .5
    assert macro.low_patients == 1 and macro.normal_patients == 1 and macro.high_patients == 0
    assert macro.low_threshold_accuracy == 0. and np.isnan(macro.high_threshold_accuracy)


def test_fixed_fold_training_never_calls_a_validation_monitor(tmp_path, monkeypatch):
    model = ColdStartFactory(pd.DataFrame([{**dict.fromkeys(FEATURES, 1.), "source_minute_count": 5}]), {})
    history = torch.ones(2, 289, 4)
    future = torch.ones(2, 24, 3)
    training = WindowBundle(torch.utils.data.TensorDataset(history, future, torch.full((2, 24), 100.)),
                            pd.DataFrame(), pd.DataFrame())

    def prohibited(*args):
        raise AssertionError("The fixed-budget fold reached a selection monitor")

    monkeypatch.setattr(base, "validation_selection_score", prohibited)
    monkeypatch.setattr(base.optimize, "simulate",
                        lambda h, f, theta, *args: theta[:, 3, None].expand(-1, f.shape[1]))
    _, _, run = base.train_one("fold", A1_MULTIPLIERS, 42, SimpleNamespace(final=None), training, None,
                              fixed_epochs=2, checkpoint_dir=tmp_path, model_factory=model)
    assert run["selection_windows"] == 0 and run["actual_epochs"] == run["best_epoch"] == 2
    assert run["optimizer_updates"] == run["selected_checkpoint_updates"] == 2
