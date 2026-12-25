"""Causal calibration of bounded insulin absorption timing for frozen Padova models."""
from __future__ import annotations

import numpy as np
import pandas as pd

from adaptive_calibration import origin_known_controls, rolling_evidence, rule_strength
from carb_calibration import MealEpisodes, PATIENT_KEY, allowed_splits, log_grid, rolling_profiles
from common import FEATURES, HORIZON_INDEX, optimize, range_masks
from physiology_diagnostics import simulate_batch

TI = optimize.PARAM_NAMES.index("tmax_i")


def insulin_episodes(frame, split, config, *, allow_independent=False):
    """Extract logged bolus responses with complete, controlled histories."""
    if set(frame.split) != {split} or split not in allowed_splits(allow_independent):
        raise ValueError("Insulin calibration requires exactly one authorized split")
    steps = optimize.HORIZON
    lags = np.arange(1, optimize.HISTORY + 1)
    age = 5. * lags / config["residual_time_constant_minutes"]
    residual_weights = (1. + age) * np.exp(-age)
    meal_steps = config["prior_meal_minutes"] // 5
    bolus_steps = config["prior_bolus_minutes"] // 5
    records, histories, treatments, targets, audit = [], [], [], [], []
    for (dataset, patient), group in frame.groupby(PATIENT_KEY, sort=True):
        values = group[FEATURES].to_numpy(np.float32)
        timestamps = group.timestamp.to_numpy(dtype="datetime64[ns]")
        observed = group.cgm_measurement_timestamp.to_numpy(dtype="datetime64[ns]")
        if np.isnat(observed).any() or (observed > timestamps).any() or (np.diff(timestamps) != np.timedelta64(5, "m")).any():
            raise ValueError(f"Unverified measurement availability or cadence for {patient}")
        bolus = values[:, 2]
        starts = np.flatnonzero(bolus >= config["minimum_bolus_u"])
        starts = starts[(starts >= optimize.HISTORY) & (starts + steps < len(values))]
        counts = {
            kind: np.r_[0, np.cumsum(mask)] for kind, mask in
            (("partial", group.source_minute_count.to_numpy() != 5), ("meal", values[:, 3] > 0), ("bolus", bolus > 0))
        }
        complete = counts["partial"][starts + steps + 1] == counts["partial"][starts - optimize.HISTORY]
        no_prior_meal = counts["meal"][starts] == counts["meal"][starts - meal_steps]
        no_prior_bolus = counts["bolus"][starts] == counts["bolus"][starts - bolus_steps]
        no_later = ((counts["meal"][starts + steps + 1] == counts["meal"][starts + 1])
                    & (counts["bolus"][starts + steps + 1] == counts["bolus"][starts + 1]))
        controls = values[starts[:, None] + np.arange(steps), 1:]
        stable_basal = (controls[:, :, 0] == controls[:, :1, 0]).all(axis=1)
        residual = (bolus[starts[:, None] - lags] * residual_weights).sum(axis=1)
        residual_fraction = residual / bolus[starts]
        low_residual = residual_fraction <= config["max_residual_fraction"]
        eligible = complete & no_prior_meal & no_prior_bolus & no_later & stable_basal & low_residual
        audit.append({"dataset": dataset, "patient_id": patient, "possible_responses": len(starts),
                      "incomplete": int((~complete).sum()), "prior_meal_overlap": int((~no_prior_meal).sum()),
                      "prior_bolus_overlap": int((~no_prior_bolus).sum()), "later_event_overlap": int((~no_later).sum()),
                      "variable_basal": int((~stable_basal).sum()), "high_residual": int((~low_residual).sum()),
                      "eligible_responses": int(eligible.sum()),
                      "eligible_with_coannounced_meal": int((eligible & (values[starts, 3] > 0)).sum())})
        starts = starts[eligible]
        if not len(starts):
            continue
        records.append(pd.DataFrame({
            "dataset": dataset, "patient_id": patient, "split": split, "meal_start": timestamps[starts],
            "response_end": timestamps[starts + steps], "coannounced_meal_g": values[starts, 3],
            "bolus_u": bolus[starts], "residual_bolus_fraction": residual_fraction[eligible],
        }))
        histories.append(values[starts[:, None] + np.arange(-optimize.HISTORY, 1)])
        treatments.append(controls[eligible])
        targets.append(values[starts[:, None] + np.arange(1, steps + 1), 0])
    if not records:
        raise ValueError("No eligible completed insulin responses")
    episodes = MealEpisodes(pd.concat(records, ignore_index=True), np.concatenate(histories),
                            np.concatenate(treatments), np.concatenate(targets))
    return episodes, pd.DataFrame(audit)


def correct_insulin_time(theta, log_factor, strength):
    """Change only tmax_i and preserve exact identity on fallback."""
    scale = np.asarray(strength)
    shift = np.broadcast_to(np.asarray(log_factor) * scale, (len(theta),))
    if not np.isfinite(shift).all() or not np.isfinite(scale).all() or ((scale < 0.) | (scale > 1.)).any():
        raise ValueError("Invalid bounded insulin correction")
    corrected = theta.copy()
    corrected[:, TI] = np.clip(theta[:, TI] * np.exp(shift), optimize.LOWER[TI], optimize.UPPER[TI])
    np.testing.assert_array_equal(corrected[shift == 0.], theta[shift == 0.])
    return corrected


def episode_scorer(episodes, weights_by_horizon):
    controls = origin_known_controls(episodes.future)
    np.testing.assert_array_equal(controls, episodes.future)
    history = np.ascontiguousarray(episodes.history[:, -73:])
    weights = np.full(len(history), 70.)
    positions = list(HORIZON_INDEX.values())
    targets = episodes.target[:, positions]
    loss_weights = np.asarray(weights_by_horizon) * np.where(range_masks(targets)["normal"], 1., 2.)

    def loss(theta):
        predictions, _, _ = simulate_batch(history, controls, theta, weights)
        valid = np.isfinite(predictions).all(axis=1) & (predictions > 0.).all(axis=1)
        errors = np.abs(predictions[:, positions] - targets)
        return np.where(valid, (errors * loss_weights).sum(axis=1) / loss_weights.sum(axis=1), np.nan)

    return loss


def insulin_profiles(origins, episodes, anchors, config, *, allow_independent=False):
    """Use the conservative paired gain under both frozen gastric assumptions."""
    grid = log_grid(config)
    loss = episode_scorer(episodes, config["horizon_weights"])
    base_losses = [loss(theta) for theta in anchors]
    if not all(np.isfinite(values).all() for values in base_losses):
        raise ValueError("Invalid baseline insulin-response trajectory")

    def worst_delta(shift, strength):
        return np.maximum.reduce([
            loss(correct_insulin_time(theta, shift, strength)) - base
            for theta, base in zip(anchors, base_losses, strict=True)
        ])

    differences = np.column_stack([worst_delta(shift, 1.) for shift in grid])
    invalid_grid_paths = int((~np.isfinite(differences)).sum())
    differences = np.where(np.isfinite(differences), differences, 1000.)
    past_origins = episodes.records.rename(columns={"meal_start": "origin"})
    window_profiles = rolling_profiles(origins, episodes.records, differences, config, grid,
                                       allow_independent=allow_independent)
    past_profiles = rolling_profiles(past_origins, episodes.records, differences, config, grid,
                                     allow_independent=allow_independent)
    evidence, support = {}, {}
    for days, profile in past_profiles.items():
        gains = -worst_delta(profile.log_factor, config["evidence_probe_strength"])
        gains[profile.log_factor == 0.] = np.nan
        support[days] = int(np.isfinite(gains).sum())
        evidence[days] = rolling_evidence(
            origins, window_profiles[days].log_factor, episodes.records, profile.log_factor, gains, [days],
            allow_independent=allow_independent,
        )[days]
    return window_profiles, evidence, support, invalid_grid_paths


def insulin_strength(rule, evidence, config):
    gate_rule = {**rule, "variant": "G2", **config["adaptive_gate"]}
    return rule_strength(gate_rule, evidence, config["evidence_probe_strength"])
