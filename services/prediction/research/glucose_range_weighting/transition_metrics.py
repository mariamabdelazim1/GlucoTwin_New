"""Validation diagnostics for onset, rapid excursions, and trajectory changes."""
from __future__ import annotations

import numpy as np

from common import HORIZON_INDEX, range_labels, threshold_correct

TRANSITIONS = ("normal_to_high", "normal_to_low", "high_to_high", "low_to_low", "normal_to_normal")
CONDITIONS = ("rapid_recent_rise", "rapid_recent_fall", "rapid_future_rise", "rapid_future_fall",
              "post_meal", "post_bolus")


def diagnostic_rows(scenario, prediction, target, validation, config):
    rows = []
    records = validation.records
    origin = records.origin_glucose_mg_dl.to_numpy()
    origin_range = range_labels(origin)
    recent_slope = records.recent_slope_mg_dl_min.to_numpy()
    speed = config["rapid_slope_mg_dl_min"]
    lookback = config["recent_event_minutes"]
    common_conditions = {
        "rapid_recent_rise": recent_slope > speed,
        "rapid_recent_fall": recent_slope <= -speed,
        "post_meal": records.minutes_since_last_meal.to_numpy() <= lookback,
        "post_bolus": records.minutes_since_last_bolus.to_numpy() <= lookback,
    }
    pred_steps = np.diff(np.column_stack((origin, prediction)), axis=1)
    true_steps = np.diff(np.column_stack((origin, target)), axis=1)
    eligible_direction = np.abs(true_steps) >= config["direction_noise_floor_mg_dl_per_step"]
    for minutes, index in HORIZON_INDEX.items():
        actual = target[:, index]
        forecast = prediction[:, index]
        transition = np.char.add(np.char.add(origin_range, "_to_"), range_labels(actual))
        endpoint_slope = (actual - origin) / minutes
        groups = {name: transition == name for name in TRANSITIONS}
        groups.update(common_conditions)
        groups["rapid_future_rise"] = endpoint_slope > speed
        groups["rapid_future_fall"] = endpoint_slope <= -speed
        groups["all"] = np.ones(len(actual), dtype=bool)
        for name, mask in groups.items():
            error = forecast[mask].astype(np.float64) - actual[mask]
            steps = pred_steps[mask, :index + 1]
            truth = true_steps[mask, :index + 1]
            eligible = eligible_direction[mask, :index + 1]
            eligible_count = int(eligible.sum())
            opposite = np.sign(steps[eligible]) * np.sign(truth[eligible]) < 0
            rows.append({
                "scenario": scenario, "horizon_min": minutes, "cohort": name, "n": int(mask.sum()),
                "mae": float(np.abs(error).mean()) if len(error) else None,
                "bias": float(error.mean()) if len(error) else None,
                "threshold_accuracy": float(threshold_correct(forecast[mask], actual[mask]).mean()) if len(error) else None,
                "slope_mae_mg_dl_min": float(np.abs(steps - truth).mean() / 5) if steps.size else None,
                "direction_n": eligible_count,
                "opposite_direction_rate": float(opposite.mean()) if eligible_count else None,
                "direction_error_rate": float((np.sign(steps[eligible]) != np.sign(truth[eligible])).mean()) if eligible_count else None,
            })
    return rows
