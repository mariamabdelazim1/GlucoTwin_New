"""Forecast-time gates on the frozen Phase 14 R4 residual correction."""
from __future__ import annotations

import numpy as np

from common import HORIZON_INDEX, range_masks
from residual_correction import Correction, apply_correction, released_mean


def low_guard(records, causal, correction, floor):
    """Block upward changes if the observed glucose or causal path signals low risk."""
    risk = ((records.origin_glucose_mg_dl.to_numpy() < 70.)
            | (causal.min(axis=1) < floor))
    return np.where(risk[:, None] & (correction.values > 0.), 0., 1.)


def trend_gate(records, correction, rate, strength_floor):
    slope = records.recent_slope_mg_dl_min.to_numpy()[:, None]
    conflict = np.clip(-np.sign(correction.values) * slope / rate, 0., 1.)
    return 1. - (1. - strength_floor) * conflict


def trajectory_gate(records, causal, correction, scale, upper):
    origin = records.origin_glucose_mg_dl.to_numpy()[:, None]
    direction = (causal - origin) / scale
    conflict = np.clip(-np.sign(correction.values) * direction, 0., 1.)
    seen_low = np.minimum(origin, np.minimum.accumulate(causal, axis=1))
    upward_safety = np.clip((seen_low - 70.) / (upper - 70.), 0., 1.)
    return (1. - .75 * conflict) * np.where(correction.values > 0., upward_safety, 1.)


def weighted_gain(actual, baseline, candidate):
    indices = list(HORIZON_INDEX.values())
    target = actual[:, indices]
    weights = np.array([.25, .5, .25]) * np.where(range_masks(target)["normal"], 1., 2.)
    gains = np.abs(baseline[:, indices] - target) - np.abs(candidate[:, indices] - target)
    return (weights * gains).sum(axis=1) / weights.sum(axis=1)


def historical_confidence(records, residuals, causal, correction, settings, trend_threshold):
    """Estimate residual-sign stability and R4 feedback from released histories only."""
    slope = records.recent_slope_mg_dl_min.to_numpy()
    trend = np.select([slope <= -trend_threshold, slope > trend_threshold], [-1, 1], default=0)
    n_steps = residuals.shape[1]
    result = apply_correction(causal, correction)
    signal = weighted_gain(causal + residuals, causal, result)
    samples = np.column_stack((residuals > 0., residuals < 0., signal))
    evidence = released_mean(records, samples, days=settings["feedback_days"],
                             half_life=settings["feedback_half_life"], context=trend, use=correction.support > 0)
    stability = np.where(correction.values >= 0., evidence.values[:, :n_steps], evidence.values[:, n_steps:2*n_steps])
    return stability, evidence


def confidence_gate(correction, stability, evidence, minimum_responses, minimum_sign_agreement, settings):
    sufficient = (evidence.support >= minimum_responses) & (evidence.values[:, -1] > 0.)
    weight = evidence.support / (evidence.support + settings["confidence_prior"])
    permitted = sufficient[:, None] & (stability >= minimum_sign_agreement)
    factor = np.where(permitted, weight[:, None], 0.)
    return np.where(correction.support[:, None] > 0, factor, 0.)


def gate_feedback(records, causal, residuals, correction, factors, settings):
    reference = apply_correction(causal, correction)
    candidate = apply_correction(causal, apply_gate(correction, factors))
    gains = weighted_gain(causal + residuals, reference, candidate)
    altered = np.any(candidate != reference, axis=1)
    return released_mean(records, gains[:, None], days=settings["feedback_days"],
                         half_life=settings["feedback_half_life"], use=altered)


def combine_gates(first, second, feedback, settings, *, hard_guard=None):
    """Favor gates whose earlier decisions improved on R4, otherwise use both attenuations."""
    weights = [
        np.where(prior.support >= settings["min_feedback"],
                 np.maximum(prior.values[:, 0], 0.) * prior.support / (prior.support + settings["confidence_prior"]), 0.)
        for prior in feedback
    ]
    total = weights[0] + weights[1]
    numerator = first * weights[0][:, None] + second * weights[1][:, None]
    blend = np.minimum(first, second)
    np.divide(numerator, total[:, None], out=blend, where=total[:, None] > 0.)
    if hard_guard is not None:
        blend = np.minimum(blend, hard_guard)
    return np.clip(blend, 0., 1.)


def apply_gate(correction, factors):
    if factors.shape != correction.values.shape or not np.isfinite(factors).all() or ((factors < 0.) | (factors > 1.)).any():
        raise ValueError("A gate must be a finite attenuation of the frozen R4 correction")
    return Correction(correction.values * factors, correction.support, correction.latest_release)
