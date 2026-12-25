from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carb_calibration import TG, correct_gastric_time, log_grid, meal_episodes, rolling_profiles
from common import optimize, read_json
from physiology_diagnostics import simulate_batch
from run_phase3 import SCENARIOS, SEEDS
from run_phase7 import CONFIG, rank_screen, screen_row


def timeline():
    times = pd.date_range("2026-01-01", periods=800, freq="5min")
    return pd.DataFrame({
        "dataset": "fixture", "patient_id": "one", "split": "development", "timestamp": times,
        "cgm_measurement_timestamp": times - pd.Timedelta(minutes=1),
        "source_minute_count": 5, "cgm_mg_dl": 110. + np.arange(len(times)) / 100,
        "basal_rate_u_per_hour": 0.8, "bolus_u": 0.0, "carbs_g": 0.0,
    })


def test_isolated_meal_eligibility_and_target_boundaries():
    config = read_json(CONFIG)
    rows = timeline()
    rows.loc[[350, 700], "carbs_g"] = 21.
    episodes = meal_episodes(rows, "development", config)
    assert episodes.records.meal_start.tolist() == rows.timestamp.iloc[[350, 700]].tolist()
    assert episodes.records.response_end.iloc[0] == rows.timestamp.iloc[374]
    assert episodes.history.shape == (2, 289, 4)
    assert episodes.history[0, -1, 0] == pytest.approx(rows.cgm_mg_dl.iloc[350])
    assert episodes.future[0, 0, 2] == pytest.approx(21.)
    np.testing.assert_allclose(episodes.target[0], rows.cgm_mg_dl.iloc[351:375], rtol=1e-6)
    rows.loc[355, "carbs_g"] = 2.
    assert meal_episodes(rows, "development", config).records.meal_start.tolist() == [rows.timestamp.iloc[700]]
    rows.loc[709, "source_minute_count"] = 4
    with pytest.raises(ValueError, match="No eligible meals"):
        meal_episodes(rows, "development", config)


def test_calibration_refuses_test_rows_and_unavailable_observations():
    rows = timeline()
    rows.loc[350, "carbs_g"] = 21.
    rows.loc[361, "cgm_measurement_timestamp"] = rows.timestamp.iloc[362]
    with pytest.raises(ValueError, match="CGM is unavailable"):
        meal_episodes(rows, "development", read_json(CONFIG))
    rows.loc[0, "split"] = "testing"
    with pytest.raises(ValueError, match="authorized split"):
        meal_episodes(rows, "development", read_json(CONFIG))


def test_rolling_profiles_exclude_unreleased_responses_and_other_patients():
    config = {**read_json(CONFIG), "lookback_days": [3], "minimum_meals": 1}
    grid = log_grid(config)
    start = pd.Timestamp("2026-01-03")
    meals = pd.DataFrame({
        "dataset": "fixture", "patient_id": ["a", "a", "b"], "split": "validation",
        "meal_start": [start, start + pd.Timedelta(hours=3), start],
        "response_end": [start + pd.Timedelta(hours=2), start + pd.Timedelta(hours=5), start + pd.Timedelta(hours=2)],
    })
    cutoffs = pd.DataFrame({
        "dataset": "fixture", "patient_id": ["a", "a", "a", "a", "b"], "split": "validation",
        "origin": [start + pd.Timedelta(minutes=119), start + pd.Timedelta(hours=2),
                   start + pd.Timedelta(hours=4), start + pd.Timedelta(days=5), start + pd.Timedelta(hours=2)],
    })
    losses = np.full((3, len(grid)), 100.)
    losses[0, 0] = losses[1, -1] = losses[2, -1] = 0.
    before = rolling_profiles(cutoffs, meals, losses, config, grid)[3]
    np.testing.assert_array_equal(before.count, [0, 1, 1, 0, 1])
    np.testing.assert_allclose(before.log_factor, [0., grid[0], grid[0], 0., grid[-1]])
    losses[1:] = 0.
    after = rolling_profiles(cutoffs, meals, losses, config, grid)[3]
    np.testing.assert_array_equal(before.log_factor[:4], after.log_factor[:4])
    assert before.latest_response_end[1] == cutoffs.origin.iloc[1].to_datetime64()


def test_corrected_tmax_g_respects_bounds_and_other_parameters():
    theta = np.asarray([optimize.LOWER, optimize.UPPER, optimize.NOMINAL], dtype=np.float32)
    updated = correct_gastric_time(theta, np.array([-2., 2., np.log(.8)]), 0.5)
    keep = np.arange(7) != TG
    np.testing.assert_array_equal(updated[:, keep], theta[:, keep])
    np.testing.assert_allclose(updated[:, TG], [optimize.LOWER[TG], optimize.UPPER[TG], optimize.NOMINAL[TG] * np.sqrt(.8)])
    np.testing.assert_array_equal(correct_gastric_time(theta, 0., 1.), theta)


def test_gastric_time_changes_glucose_without_changing_negative_egp():
    history = np.zeros((2, 73, 4))
    history[:, :, 0] = 150.
    history[:, :, 1] = 1.3
    future = np.zeros((2, 24, 3))
    future[:, :, 0] = 1.3
    future[:, 0, 2] = 60.
    theta = np.repeat(np.asarray(optimize.NOMINAL)[None], 2, axis=0)
    theta[:, optimize.PARAM_NAMES.index("si3")] = [0.02, 0.095]
    first, _, negative = simulate_batch(history, future, theta, np.full(2, 70.))
    second, _, negative_after = simulate_batch(
        history, future, correct_gastric_time(theta, np.log(.65), 1.), np.full(2, 70.),
    )
    assert negative[1] > 0
    assert float(np.max(np.abs(first - second))) > 1.0
    np.testing.assert_array_equal(negative_after, negative)


def test_development_screen_ranks_accuracy_with_matched_guardrails():
    actual = np.broadcast_to(np.array([65., 110., 200.])[:, None], (3, 24))
    reference = actual + 35.
    rows = []
    for seed in SEEDS:
        for scenario in SCENARIOS:
            rows.extend([
                screen_row(seed, scenario, 0, 0., reference, actual),
                screen_row(seed, scenario, 3, 0.25, actual + 10., actual),
                screen_row(seed, scenario, 14, 1., actual + np.array([35., 35., 40.])[:, None], actual),
            ])
    _, ranked = rank_screen(pd.DataFrame(rows), read_json(CONFIG))
    assert ranked.iloc[0].lookback_days == 3 and ranked.iloc[0].screen_pass_count == 6
    assert ranked.iloc[1].screen_pass_count == 0
