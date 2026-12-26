"""Causal, patient-specific postprocessing of frozen glucose forecasts."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from carb_calibration import NS_PER_DAY, PATIENT_KEY
from common import HORIZON_INDEX, optimize, range_labels


@dataclass(frozen=True)
class Correction:
    values: np.ndarray
    support: np.ndarray
    latest_release: np.ndarray


def released_mean(records, samples, *, days, half_life=None, context=None, use=None):
    """Average same-patient outcomes that are complete and visible at each origin."""
    samples = np.asarray(samples, dtype=np.float64)
    if samples.ndim != 2 or len(samples) != len(records):
        raise ValueError("Residuals must be aligned with the forecast origins")
    context = np.zeros(len(records), dtype=int) if context is None else np.asarray(context)
    use = np.ones(len(records), dtype=bool) if use is None else np.asarray(use, dtype=bool)
    if len(set(records.split)) != 1 or records.split.iloc[0] not in {"development", "validation"}:
        raise ValueError("Residual scoring requires one authorized development or validation split")
    if not np.isfinite(samples[use]).all() or days <= 0 or (half_life is not None and half_life <= 0):
        raise ValueError("Invalid residual history or averaging period")

    estimates = np.zeros_like(samples)
    counts = np.zeros(len(records), dtype=np.int64)
    latest = np.full(len(records), np.datetime64("NaT", "ns"))
    now = records.origin.to_numpy(dtype="datetime64[ns]").astype(np.int64)
    release = now + np.timedelta64(optimize.HORIZON * 5, "m").astype("timedelta64[ns]").astype(np.int64)
    for positions in records.assign(context=context).groupby([*PATIENT_KEY, "context"], sort=False).indices.values():
        if (np.diff(now[positions]) <= 0).any():
            raise ValueError("Residual histories must be strictly chronological within each patient")
        past = positions[use[positions]]
        if not len(past):
            continue
        completed = release[past]
        right = np.searchsorted(completed, now[positions], side="right")
        left = np.searchsorted(completed, now[positions] - days * NS_PER_DAY, side="left")
        counts[positions] = right - left
        ready = right > left
        left, right = left[ready], right[ready]
        available = positions[ready]
        if half_life is None:
            weight = np.ones(len(past))
        else:
            weight = np.exp2((completed - completed[0]) / (half_life * NS_PER_DAY))
        totals = np.vstack([np.zeros(samples.shape[1]), np.cumsum(samples[past] * weight[:, None], axis=0)])
        weights = np.r_[0., np.cumsum(weight)]
        estimates[available] = (totals[right] - totals[left]) / (weights[right] - weights[left])[:, None]
        latest[available] = completed[right - 1].astype("datetime64[ns]")
    if (latest > now.astype("datetime64[ns]")).any() or not np.isfinite(estimates).all():
        raise AssertionError("A correction used an unavailable or invalid outcome")
    return Correction(estimates, counts, latest)


def component_correction(records, residual, method, settings, common):
    context = None
    if method == "R3":
        context = range_labels(records.origin_glucose_mg_dl.to_numpy())
    if method == "R4":
        slope = records.recent_slope_mg_dl_min.to_numpy()
        threshold = settings["trend_threshold"]
        context = np.select([slope <= -threshold, slope > threshold], [-1, 1], default=0)
    estimate = released_mean(records, residual, days=settings["days"],
                             half_life=settings["half_life"] if method == "R2" else None, context=context)
    supported = estimate.support >= common["minimum_completed"]
    shrink = estimate.support / (estimate.support + common["support_prior"])
    values = np.clip(estimate.values * shrink[:, None], -settings["cap"], settings["cap"])
    values[~supported] = 0.
    latest = np.where(supported, estimate.latest_release, np.datetime64("NaT", "ns"))
    return Correction(values, np.where(supported, estimate.support, 0), latest)


def component_feedback(records, residual, correction, common):
    positions = list(HORIZON_INDEX.values())
    before = np.abs(residual[:, positions])
    after = np.abs(residual[:, positions] - correction.values[:, positions])
    gain = (before - after) @ np.array([.25, .5, .25])
    return released_mean(records, gain[:, None], days=common["feedback_days"],
                         half_life=common["feedback_half_life"], use=correction.support > 0)


def adaptive_correction(components, feedback, common):
    """Weight prequential components by their released positive feedback."""
    template = components[0]
    weighted = np.zeros_like(template.values)
    weight_total = np.zeros(len(weighted))
    count = np.zeros(len(weighted), dtype=int)
    latest = np.full(len(weighted), np.datetime64("NaT", "ns"))
    for component, prior in zip(components, feedback, strict=True):
        supported = (component.support > 0) & (prior.support >= common["min_feedback"])
        reliability = prior.support / (prior.support + common["support_prior"])
        weight = np.where(supported, np.maximum(prior.values[:, 0], 0.) * reliability, 0.)
        active = weight > 0.
        weighted += component.values * weight[:, None]
        weight_total += weight
        count += np.where(active, prior.support, 0)
        latest[active] = np.fmax(latest[active], np.fmax(component.latest_release[active], prior.latest_release[active]))
    values = weighted / (weight_total + common["baseline_weight"])[:, None]
    return Correction(values, count, latest)


def apply_correction(baseline, correction):
    after = baseline + correction.values
    return np.where(after > 0., after, baseline)
