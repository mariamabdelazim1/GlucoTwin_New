"""Causal meal context and bounded adjustments to the frozen gastric correction."""
from __future__ import annotations

import numpy as np
import pandas as pd

from carb_calibration import PATIENT_KEY, RollingProfile, rolling_profiles
from common import optimize

FEATURES = ("size", "time", "trend", "active_insulin")
NO_CONTEXT = "No eligible recent meal"


def meal_context(frame, origins, settings):
    """Describe the latest announced meal using only observations through its boundary."""
    count = len(origins)
    age = np.full(count, np.nan)
    size = np.full(count, np.nan)
    hours = np.full(count, np.nan)
    trend = np.full(count, np.nan)
    insulin = np.full(count, np.nan)
    lags = np.arange(1, optimize.HISTORY + 1)
    relative_age = 5. * lags / settings["residual_time_constant_minutes"]
    retention = (1. + relative_age) * np.exp(-relative_age)
    groups = frame.groupby(PATIENT_KEY, sort=False).indices
    for key, positions in origins.groupby(PATIENT_KEY).indices.items():
        rows = frame.iloc[groups[key]]
        times = rows.timestamp.to_numpy(dtype="datetime64[ns]")
        observation = rows.cgm_measurement_timestamp.to_numpy(dtype="datetime64[ns]")
        if np.isnat(observation).any() or (observation > times).any() or (np.diff(times) != np.timedelta64(5, "m")).any():
            raise ValueError(f"Unverified CGM availability or cadence for {key}")
        now = origins.origin.iloc[positions].to_numpy(dtype="datetime64[ns]")
        boundary = np.searchsorted(times, now)
        if (boundary >= len(times)).any() or not np.array_equal(times[boundary], now):
            raise ValueError(f"Context origin does not match a five-minute boundary for {key}")
        carbs = rows.carbs_g.to_numpy()
        meals = np.flatnonzero(carbs > 0.)
        if not len(meals):
            continue
        last = np.searchsorted(meals, boundary, side="right") - 1
        meal = meals[np.maximum(last, 0)]
        minutes = (times[boundary] - times[meal]) / np.timedelta64(1, "m")
        previous = meals[np.maximum(last - 1, 0)]
        spacing = (meal - previous) * 5
        valid = ((last >= 0) & (meal >= optimize.HISTORY) & (minutes <= settings["max_meal_age_minutes"])
                 & (carbs[meal] >= settings["min_meal_grams"])
                 & ((last == 0) | (spacing >= settings["meal_washout_minutes"])))
        meal, selected = meal[valid], positions[valid]
        cgm = rows.cgm_mg_dl.to_numpy()
        bolus = rows.bolus_u.to_numpy()
        age[selected] = minutes[valid]
        size[selected] = carbs[meal]
        hours[selected] = rows.timestamp.iloc[meal].dt.hour.to_numpy()
        trend[selected] = (cgm[meal] - cgm[meal - 3]) / 15.
        insulin[selected] = (bolus[meal[:, None] - lags] * retention).sum(axis=1)

    values = [size, hours, trend, insulin]
    context = pd.DataFrame({"meal_age_minutes": age, "announced_grams": size, "meal_hour": hours,
                            "prior_trend_mg_dl_min": trend, "premeal_insulin_proxy_u": insulin})
    for feature, raw in zip(FEATURES, values, strict=True):
        definition = settings["bins"][feature]
        label = np.asarray(definition["labels"])[np.searchsorted(definition["cuts"], raw, side="right")]
        context[feature] = np.where(np.isfinite(raw), label, NO_CONTEXT)
    return context


def matching_profiles(origins, origin_context, meals, meal_contexts, losses, settings, grid, *, allow_independent):
    """Fit each feature's groups using the benchmark's causal rolling profiles."""
    output = {}
    for key in FEATURES:
        targets = origin_context[key].to_numpy()
        historical = meal_contexts[key].to_numpy()
        profiles = {
            days: RollingProfile(np.zeros(len(origins)), np.zeros(len(origins), dtype=np.int64),
                                 np.full(len(origins), np.datetime64("NaT", "ns")))
            for days in settings["lookback_days"]
        }
        for label in settings["bins"][key]["labels"]:
            now = np.flatnonzero(targets == label)
            past = np.flatnonzero(historical == label)
            if not len(now) or not len(past):
                continue
            fits = rolling_profiles(origins.iloc[now], meals.iloc[past], losses[past], settings, grid,
                                    allow_independent=allow_independent)
            for days, partial in fits.items():
                profile = profiles[days]
                profile.log_factor[now] = partial.log_factor
                profile.count[now] = partial.count
                profile.latest_response_end[now] = partial.latest_response_end
        output[key] = profiles
    return output


def context_adjustment(rule, profiles, original_log, settings):
    """Shrink matched-meal log corrections toward G2 and average supported components."""
    delta = np.zeros(len(original_log))
    components = np.zeros(len(original_log), dtype=int)
    latest = np.full(len(original_log), np.datetime64("NaT", "ns"))
    for name in rule["features"]:
        profile = profiles[name][rule["days"]]
        supported = profile.count >= settings["minimum_meals"]
        weight = settings["blend_cap"] * profile.count / (profile.count + settings["support_prior"])
        delta[supported] += weight[supported] * (
            settings["probe_strength"] * profile.log_factor[supported] - original_log[supported]
        )
        components[supported] += 1
        latest[supported] = np.fmax(latest[supported], profile.latest_response_end[supported])
    np.divide(delta, components, out=delta, where=components > 0)
    return delta, components, latest
