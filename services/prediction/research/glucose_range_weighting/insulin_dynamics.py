"""Bounded insulin changes and robust completed-response calibration for frozen C4."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from adaptive_calibration import rolling_evidence
from carb_calibration import TG, log_grid, rolling_profiles
from common import optimize
from insulin_calibration import TI, episode_scorer, insulin_strength

SENSITIVITY = (0, 1, 2)
ADAPTIVE_SENSITIVITY = (1., .75, .55)


@dataclass(frozen=True)
class Context:
    insulin_on_board: np.ndarray
    meal_exposure: np.ndarray
    active: np.ndarray
    rise: np.ndarray
    fall: np.ndarray
    egp_risk: np.ndarray


def origin_context(history, states, config):
    """Exposure and trend are computed from data at or before forecast origin."""
    minutes = 5. * np.arange(73)
    recent = history[:, -len(minutes):][:, ::-1, :].astype(float)
    transit = minutes / config["bolus_retention_minutes"]
    weights = (1. + transit) * np.exp(-transit)
    insulin = recent[:, :, 2] @ weights
    carbs = recent[:, :19, 3] @ np.exp(-minutes[:19] / config["meal_decay_minutes"])
    meal_exposure = np.clip(carbs / config["meal_scale_g"], 0., 1.)
    active = np.clip(insulin / config["active_scale_u"], 0., 1.)
    trend = (recent[:, 0, 0] - recent[:, 3, 0]) / 15.
    magnitude = np.clip((np.abs(trend) - config["trend_deadband"]) / config["trend_scale"], 0., 1.)
    egp_risk = np.clip((states[:, 7] - config["egp_risk_start"]) / (1. - config["egp_risk_start"]), 0., 1.)
    return Context(insulin, meal_exposure, active, magnitude * (trend > 0.), magnitude * (trend < 0.), egp_risk)


def insulin_change(theta, timing=0., sensitivity=None):
    corrected = theta.copy()
    columns = [TI]
    corrected[:, TI] = np.clip(theta[:, TI] * np.exp(timing), optimize.LOWER[TI], optimize.UPPER[TI])
    if sensitivity is not None:
        columns.extend(SENSITIVITY)
        corrected[:, SENSITIVITY] = np.clip(theta[:, SENSITIVITY] * np.exp(sensitivity),
                                            np.asarray(optimize.LOWER)[list(SENSITIVITY)],
                                            np.asarray(optimize.UPPER)[list(SENSITIVITY)])
    fixed = sorted(set(range(theta.shape[1])) - set(columns))
    np.testing.assert_array_equal(corrected[:, fixed], theta[:, fixed])
    if not np.isfinite(corrected).all():
        raise ValueError("Nonfinite insulin estimate")
    return corrected


def static_shift(rule, context):
    exposure = context.active * (1. - rule["meal_attenuation"] * context.meal_exposure)
    if rule["family"] == "I1":
        return exposure * (rule["rise_log"] * context.rise + rule["fall_log"] * context.fall)
    trend = exposure * (context.fall - context.rise)
    shifts = trend[:, None] * np.asarray(rule["trend_logs"])[None, :]
    shifts[:, 2] -= rule["egp_log_reduction"] * context.egp_risk
    return shifts


def robust_profiles(origins, episodes, gastric_theta, config, kind):
    """Accept a response gain only when it survives all frozen carb-timing assumptions."""
    grid = log_grid(config)
    anchors = []
    for factor in config["gastric_nuisance_factors"]:
        theta = gastric_theta.copy()
        theta[:, TG] = np.clip(theta[:, TG] * factor, optimize.LOWER[TG], optimize.UPPER[TG])
        anchors.append(theta)
    score = episode_scorer(episodes, config["horizon_weights"])
    parent_losses = [score(theta) for theta in anchors]
    if not all(np.isfinite(loss).all() for loss in parent_losses):
        raise ValueError("Invalid frozen C4 insulin response")

    def worst_difference(value, strength):
        shift = value * strength
        if kind == "timing":
            changed = [insulin_change(theta, shift) for theta in anchors]
        else:
            adjusted = np.asarray(shift)[..., None] * np.asarray(ADAPTIVE_SENSITIVITY)
            changed = [insulin_change(theta, sensitivity=adjusted) for theta in anchors]
        return np.maximum.reduce([score(theta) - base for theta, base in zip(changed, parent_losses, strict=True)])

    surface = np.column_stack([worst_difference(point, 1.) for point in grid])
    failures = int((~np.isfinite(surface)).sum())
    surface = np.where(np.isfinite(surface), surface, 1000.)
    profiles = rolling_profiles(origins, episodes.records, surface, config, grid)
    response_origins = episodes.records.rename(columns={"meal_start": "origin"})
    prequential = rolling_profiles(response_origins, episodes.records, surface, config, grid)
    evidence = {}
    for days, historical in prequential.items():
        gains = -worst_difference(historical.log_factor, config["evidence_probe_strength"])
        gains[historical.log_factor == 0.] = np.nan
        evidence[days] = rolling_evidence(origins, profiles[days].log_factor, episodes.records,
                                          historical.log_factor, gains, [days])[days]
    return profiles, evidence, failures


def historical_shift(records, context, profile, evidence, rule, config):
    now = records.origin.to_numpy(dtype="datetime64[ns]")
    if (profile.latest_response_end > now).any() or (evidence.latest_response_end > now).any():
        raise AssertionError("Insulin calibration used a response before completion")
    strength = insulin_strength(rule, evidence, config)
    return profile.log_factor * strength * context.active * (1. - config["adaptive_meal_attenuation"] * context.meal_exposure)
