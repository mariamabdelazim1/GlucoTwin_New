"""Prequential evidence for bounded gastric correction and frozen R3 fallback."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import product

import numpy as np

from carb_calibration import NS_PER_DAY, PATIENT_KEY, allowed_splits, correct_gastric_time
from common import HORIZON_INDEX, range_masks
from physiology_diagnostics import simulate_batch


@dataclass(frozen=True)
class Evidence:
    count: np.ndarray
    mean_gain: np.ndarray
    win_fraction: np.ndarray
    latest_response_end: np.ndarray


def origin_known_controls(future):
    """Replay a past prediction using only therapy known at that meal origin."""
    controls = np.zeros_like(future)
    controls[:, :, 0] = future[:, :1, 0]
    controls[:, 0, 1:] = future[:, 0, 1:]
    return controls


def historical_gains(episodes, theta, historical_profile, config):
    """Compare R3 and the G0 correction that was available at each past meal."""
    controls = origin_known_controls(episodes.future)
    active = historical_profile.log_factor != 0.
    gains = np.full(len(theta), np.nan)
    if not active.any():
        return gains
    replay = np.ascontiguousarray(episodes.history[active, -73:])
    weights = np.full(len(replay), 70.)
    baseline = simulate_batch(replay, controls[active], theta[active], weights)[0]
    corrected = correct_gastric_time(theta[active], historical_profile.log_factor[active], config["g0"]["strength"])
    personalized = simulate_batch(replay, controls[active], corrected, weights)[0]
    valid = (np.isfinite(baseline) & np.isfinite(personalized) & (baseline > 0.) & (personalized > 0.)).all(axis=1)
    indices = list(HORIZON_INDEX.values())
    targets = episodes.target[active][:, indices]
    loss = config["historical_loss"]
    weights = np.asarray(loss["horizon_weights"]) * np.where(range_masks(targets)["normal"], 1., loss["excursion_weight"])
    improvement = np.abs(baseline[:, indices] - targets) - np.abs(personalized[:, indices] - targets)
    gains[np.flatnonzero(active)[valid]] = ((improvement * weights).sum(axis=1) / weights.sum(axis=1))[valid]
    return gains


def rolling_evidence(origins, current_factor, meals, historical_factor, gains, lookbacks, *, allow_independent=False):
    """Find same-patient, same-direction evidence released by the decision time."""
    if (len(origins) != len(current_factor) or len(meals) != len(gains) or len(meals) != len(historical_factor)
            or len(set(origins.split)) != 1 or set(origins.split) != set(meals.split)
            or not set(origins.split) <= allowed_splits(allow_independent)):
        raise ValueError("Gate requires aligned histories in the same authorized split")
    evidence = {
        days: Evidence(np.zeros(len(origins), dtype=np.int64), np.zeros(len(origins)), np.zeros(len(origins)),
                       np.full(len(origins), np.datetime64("NaT", "ns")))
        for days in lookbacks
    }
    meal_groups = meals.groupby(PATIENT_KEY).indices
    for key, positions in origins.groupby(PATIENT_KEY).indices.items():
        all_meals = meal_groups.get(key, np.array([], dtype=int))
        for direction in (-1, 1):
            selected = all_meals[(np.sign(historical_factor[all_meals]) == direction) & np.isfinite(gains[all_meals])]
            matched = positions[np.sign(current_factor[positions]) == direction]
            if not len(selected) or not len(matched):
                continue
            starts = meals.meal_start.iloc[selected].to_numpy(dtype="datetime64[ns]").astype(np.int64)
            ends = meals.response_end.iloc[selected].to_numpy(dtype="datetime64[ns]").astype(np.int64)
            if (np.diff(starts) <= 0).any() or (np.diff(ends) <= 0).any() or (ends <= starts).any():
                raise ValueError("Evidence requires chronological completed responses")
            now = origins.origin.iloc[matched].to_numpy(dtype="datetime64[ns]").astype(np.int64)
            available = np.searchsorted(ends, now, side="right")
            gain_sum = np.r_[0., np.cumsum(gains[selected])]
            win_sum = np.r_[0, np.cumsum(gains[selected] > 0)]
            for days, result in evidence.items():
                first = np.minimum(available, np.searchsorted(starts, now - days * NS_PER_DAY, side="left"))
                count = available - first
                covered = count > 0
                eligible, right, left = matched[covered], available[covered], first[covered]
                result.count[eligible] = count[covered]
                result.mean_gain[eligible] = (gain_sum[right] - gain_sum[left]) / count[covered]
                result.win_fraction[eligible] = (win_sum[right] - win_sum[left]) / count[covered]
                result.latest_response_end[eligible] = ends[right - 1].astype("datetime64[ns]")
    if any((item.latest_response_end > origins.origin.to_numpy(dtype="datetime64[ns]")).any()
           for item in evidence.values()):
        raise AssertionError("Gate used evidence after forecast origin")
    return evidence


def candidate_rules(config):
    one, two = config["g1"], config["g2"]
    for days, minimum, gain in product(one["lookback_days"], one["minimum_responses"], one["minimum_gain"]):
        yield {"variant": "G1", "rule_id": f"G1_{days}d_n{minimum}_gain{gain:g}", "days": days,
               "minimum_responses": minimum, "minimum_gain": gain}
    for days, scale, cap in product(two["lookback_days"], two["gain_scale"], two["strength_cap"]):
        yield {"variant": "G2", "rule_id": f"G2_{days}d_scale{scale:g}_cap{cap:g}", "days": days,
               "minimum_responses": two["minimum_responses"], "gain_scale": scale, "strength_cap": cap,
               "confidence_prior_responses": two["confidence_prior_responses"]}


def rule_strength(rule, evidence, g0_strength):
    sufficient = (evidence.count >= rule["minimum_responses"]) & (evidence.win_fraction >= 0.5)
    if rule["variant"] == "G1":
        return np.where(sufficient & (evidence.mean_gain > rule["minimum_gain"]), g0_strength, 0.)
    if rule["variant"] != "G2" or not 0 < rule["strength_cap"] <= 1:
        raise ValueError("Invalid adaptive gastric strength rule")
    support = evidence.count / (evidence.count + rule["confidence_prior_responses"])
    agreement = np.clip(2. * evidence.win_fraction - 1., 0., 1.)
    magnitude = np.clip(evidence.mean_gain / rule["gain_scale"], 0., 1.)
    # This is a descriptive confidence weight, not an independence-based interval.
    return np.where(sufficient, rule["strength_cap"] * np.sqrt(support * agreement) * magnitude, 0.)
