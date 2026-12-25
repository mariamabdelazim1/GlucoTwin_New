"""Causal meal-response calibration of the frozen model's gastric time constant."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from common import FEATURES, INDEPENDENT_SPLIT, optimize
from physiology_diagnostics import simulate_batch

PATIENT_KEY = ["dataset", "patient_id"]
TG = optimize.PARAM_NAMES.index("tmax_g")
NS_PER_DAY = 86_400 * 10**9


@dataclass(frozen=True)
class MealEpisodes:
    records: pd.DataFrame
    history: np.ndarray
    future: np.ndarray
    target: np.ndarray


@dataclass(frozen=True)
class RollingProfile:
    log_factor: np.ndarray
    count: np.ndarray
    latest_response_end: np.ndarray


def allowed_splits(allow_independent):
    return {"development", "validation"} | ({INDEPENDENT_SPLIT} if allow_independent else set())


def meal_episodes(frame, split, config, *, allow_independent=False, segment_column=None):
    """Assemble isolated, fully observed responses in one patient split."""
    if set(frame.split) != {split} or split not in allowed_splits(allow_independent):
        raise ValueError("Calibration requires exactly one authorized split")
    steps, remainder = divmod(config["response_minutes"], 5)
    washout, washout_remainder = divmod(config["meal_washout_minutes"], 5)
    if steps != optimize.HORIZON or remainder or washout_remainder or washout > optimize.HISTORY:
        raise ValueError("Meal cohort must use the benchmark history and 5-minute response steps")
    records, histories, influences, targets = [], [], [], []
    keys = PATIENT_KEY + ([segment_column] if segment_column else [])
    for (dataset, patient, *segment), group in frame.groupby(keys, sort=True):
        values = group[FEATURES].to_numpy(np.float32)
        timestamps = group.timestamp.to_numpy(dtype="datetime64[ns]")
        observed = group.cgm_measurement_timestamp.to_numpy(dtype="datetime64[ns]")
        if np.isnat(observed).any() or (observed > timestamps).any():
            raise ValueError(f"CGM is unavailable at its recorded boundary for {patient}")
        starts = np.flatnonzero(values[:, 3] >= config["minimum_meal_grams"])
        starts = starts[(starts >= optimize.HISTORY) & (starts + steps < len(values))]
        partial = np.r_[0, np.cumsum(group.source_minute_count.to_numpy() != 5)]
        meals = np.r_[0, np.cumsum(values[:, 3] > 0)]
        eligible = ((partial[starts + steps + 1] == partial[starts - optimize.HISTORY])
                    & (meals[starts + steps] - meals[starts - washout] == 1))
        starts = starts[eligible]
        if not len(starts):
            continue
        records.append(pd.DataFrame({
            "dataset": str(dataset), "patient_id": str(patient), "split": split,
            "meal_start": timestamps[starts], "response_end": timestamps[starts + steps],
        }))
        histories.append(values[starts[:, None] + np.arange(-optimize.HISTORY, 1)])
        influences.append(values[starts[:, None] + np.arange(steps), 1:])
        targets.append(values[starts[:, None] + np.arange(1, steps + 1), 0])
    if not records:
        raise ValueError(f"No eligible meals in {split}")
    return MealEpisodes(pd.concat(records, ignore_index=True), np.concatenate(histories),
                        np.concatenate(influences), np.concatenate(targets))


def log_grid(config):
    if config["grid_points"] < 3 or config["grid_points"] % 2 != 1 or not 0 < config["minimum_factor"] < 1:
        raise ValueError("Expected a symmetric odd log grid around an exact identity")
    extent = -np.log(config["minimum_factor"])
    return np.linspace(-extent, extent, config["grid_points"])


def correct_gastric_time(theta, log_factor, strength):
    """Apply one bounded change per window while preserving the other six outputs."""
    if not 0 <= strength <= 1:
        raise ValueError("Correction strength must be between zero and one")
    corrected = theta.copy()
    corrected[:, TG] = np.clip(theta[:, TG] * np.exp(strength * log_factor), optimize.LOWER[TG], optimize.UPPER[TG])
    return corrected


def meal_response_losses(episodes, theta, grid):
    history = np.ascontiguousarray(episodes.history[:, -73:])
    weights = np.full(len(history), 70.)
    losses = np.empty((len(history), len(grid)))
    invalid = np.zeros(len(grid), dtype=np.int64)
    for index, shift in enumerate(grid):
        prediction, _, _ = simulate_batch(
            history, episodes.future, correct_gastric_time(theta, shift, 1.), weights,
        )
        valid = np.isfinite(prediction).all(axis=1) & (prediction > 0).all(axis=1)
        # Keep the same meal denominator at every grid point.
        losses[:, index] = np.where(valid, np.abs(prediction - episodes.target).mean(axis=1), 1000.)
        invalid[index] = np.count_nonzero(~valid)
    return losses, invalid


def rolling_profiles(origins, meals, losses, config, grid, *, allow_independent=False):
    """Fit only from a patient's responses already complete at each origin."""
    if (len(meals) != len(losses) or losses.shape[1] != len(grid) or len(set(origins.split)) != 1
            or set(origins.split) != set(meals.split) or not set(origins.split) <= allowed_splits(allow_independent)):
        raise ValueError("Calibration and forecasts must use the same authorized split and aligned losses")
    profiles = {
        days: RollingProfile(np.zeros(len(origins)), np.zeros(len(origins), dtype=np.int64),
                             np.full(len(origins), np.datetime64("NaT", "ns")))
        for days in config["lookback_days"]
    }
    order = np.argsort(np.abs(grid), kind="stable")
    penalty = config["log_correction_penalty_mg_dl"] * grid**2
    meal_groups = meals.groupby(PATIENT_KEY).indices
    for key, positions in origins.groupby(PATIENT_KEY).indices.items():
        if key not in meal_groups:
            continue
        indexes = meal_groups[key]
        starts = meals.meal_start.iloc[indexes].to_numpy(dtype="datetime64[ns]").astype(np.int64)
        ends = meals.response_end.iloc[indexes].to_numpy(dtype="datetime64[ns]").astype(np.int64)
        if (np.diff(starts) <= 0).any() or (np.diff(ends) <= 0).any() or (ends <= starts).any():
            raise ValueError("Meal responses must have increasing start and release times")
        now = origins.origin.iloc[positions].to_numpy(dtype="datetime64[ns]").astype(np.int64)
        available = np.searchsorted(ends, now, side="right")
        sums = np.vstack((np.zeros(len(grid)), np.cumsum(losses[indexes], axis=0)))
        for days, profile in profiles.items():
            earliest = np.minimum(available, np.searchsorted(starts, now - days * NS_PER_DAY, side="left"))
            count = available - earliest
            profile.count[positions] = count
            eligible = count >= config["minimum_meals"]
            costs = (sums[available[eligible]] - sums[earliest[eligible]]) / count[eligible, None] + penalty
            fitted = positions[eligible]
            profile.log_factor[fitted] = grid[order[np.argmin(costs[:, order], axis=1)]]
            profile.latest_response_end[fitted] = ends[available[eligible] - 1].astype("datetime64[ns]")
    if any((profile.latest_response_end > origins.origin.to_numpy(dtype="datetime64[ns]")).any()
           for profile in profiles.values()):
        raise AssertionError("Calibration read a response after its forecast origin")
    return profiles
