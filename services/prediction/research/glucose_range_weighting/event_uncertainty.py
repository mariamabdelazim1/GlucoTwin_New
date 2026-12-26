"""Factorial future-input disclosure and retrospective event diagnostics."""
from __future__ import annotations

from itertools import combinations
from math import factorial

import numpy as np

from adaptive_calibration import origin_known_controls
from common import range_labels

INPUTS = ("meals", "boluses", "basal")
FACTORIAL = tuple(combo for size in range(4) for combo in combinations(INPUTS, size))
COLUMNS = {"meals": 2, "boluses": 1, "basal": 0}
SCENARIOS = {
    (): "deployment_proxy",
    ("meals",): "oracle_meals_only",
    ("boluses",): "oracle_boluses_only",
    ("basal",): "oracle_basal_only",
    ("meals", "boluses"): "oracle_meals_boluses",
    ("meals", "basal"): "oracle_meals_basal",
    ("boluses", "basal"): "oracle_boluses_basal",
    INPUTS: "oracle_all",
}
PATTERNS = {sum(1 << INPUTS.index(name) for name in subset): "+".join(subset) or "none"
            for subset in FACTORIAL}


def disclose(known, inputs):
    """Keep origin-known controls and disclose only the requested later channels."""
    result = origin_known_controls(known)
    for name in inputs:
        result[:, 1:, COLUMNS[name]] = known[:, 1:, COLUMNS[name]]
    return result


def event_pattern(known, position):
    """Classify events strictly before the endpoint, excluding origin announcements."""
    hidden = known[:, 1:position + 1]
    meal = (hidden[:, :, 2] > 0).any(axis=1)
    bolus = (hidden[:, :, 1] > 0).any(axis=1)
    basal = (hidden[:, :, 0] != known[:, :1, 0]).any(axis=1)
    return meal.astype(int) + 2 * bolus + 4 * basal


def cohorts(records, target, known, minutes, position, settings):
    actual = target[:, position]
    origin = records.origin_glucose_mg_dl.to_numpy()
    previous = range_labels(origin)
    outcome = range_labels(actual)
    slope = (actual - origin) / minutes
    recent = records.recent_slope_mg_dl_min.to_numpy()
    speed = settings["rapid_slope_mg_dl_min"]
    recorded = event_pattern(known, position)
    parts = {
        "all": np.ones(len(actual), dtype=bool),
        "no_future_events": recorded == 0,
        "post_meal_at_origin": records.minutes_since_last_meal.to_numpy() <= settings["recent_event_minutes"],
        "post_new_meal_at_endpoint": (recorded & 1) != 0,
        "rapid_recent_rise": recent > speed,
        "rapid_recent_fall": recent <= -speed,
        "rapid_future_rise": slope > speed,
        "rapid_future_fall": slope <= -speed,
        "normal_to_high": (previous == "normal") & (outcome == "high"),
        "normal_to_low": (previous == "normal") & (outcome == "low"),
        "high_to_high": (previous == "high") & (outcome == "high"),
        "low_to_low": (previous == "low") & (outcome == "low"),
        "persistent_high": (previous == "high") & (target[:, :position + 1] > 180.).all(axis=1),
        "persistent_low": (previous == "low") & (target[:, :position + 1] < 70.).all(axis=1),
    }
    for code, name in PATTERNS.items():
        parts[f"events:{name}"] = recorded == code
    ages = records.patient_id.str.split("#", n=1).str[0].to_numpy()
    if not set(ages) <= {"adult", "adolescent", "child"}:
        raise ValueError("Unexpected Padova age group")
    for name in ("child", "adolescent", "adult"):
        parts[f"age:{name}"] = ages == name
    return parts


def attribution(scores):
    """Order-average paired changes in an improvement-oriented score."""
    result = {}
    for name in INPUTS:
        others = [item for item in INPUTS if item != name]
        value = np.zeros_like(scores[()], dtype=float)
        for size in range(len(others) + 1):
            for old_names in combinations(others, size):
                before = tuple(item for item in INPUTS if item in old_names)
                after = tuple(item for item in INPUTS if item in (*old_names, name))
                weight = factorial(size) * factorial(len(others) - size) / factorial(len(INPUTS))
                value += weight * (scores[after] - scores[before])
        result[name] = value
    np.testing.assert_allclose(sum(result.values()), scores[INPUTS] - scores[()], atol=1e-8, rtol=0.)
    return result


def first_crossing(values, event):
    mask = values > 180. if event == "high" else values < 70.
    return np.where(mask.any(axis=1), mask.argmax(axis=1) + 1, 0) * 5


def timing_summary(prediction, target, origin, event):
    """Report first-crossing offsets conditional on both crossings and retain misses."""
    normal = range_labels(origin) == "normal"
    actual_onset = first_crossing(target, event)
    predicted_onset = first_crossing(prediction, event)
    eligible = normal & (actual_onset > 0)
    matched = eligible & (predicted_onset > 0)
    offset = predicted_onset[matched] - actual_onset[matched]
    return {
        "actual_crossings": int(eligible.sum()), "detected_crossings": int(matched.sum()),
        "missed_crossings": int((eligible & ~matched).sum()), "early": int((offset < 0).sum()),
        "on_time": int((offset == 0).sum()), "late": int((offset > 0).sum()),
        "median_offset_minutes": float(np.median(offset)) if len(offset) else None,
        "median_absolute_offset_minutes": float(np.median(np.abs(offset))) if len(offset) else None,
    }
