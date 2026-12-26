"""Continuous horizon-dependent weighting of frozen residual forecasts."""
from __future__ import annotations

import numpy as np

from common import HORIZON_INDEX, optimize, range_masks
from residual_correction import released_mean

MINUTES = np.arange(1, optimize.HORIZON + 1) * 5
KNOTS = (30, 60, 120)


def tail_weights(half_life=None, *, smooth=False):
    after = np.clip((MINUTES - 60.) / 60., 0., 1.)
    if half_life is not None:
        return np.exp2(-60. * after / half_life)
    if smooth:
        after = after**2 * (3. - 2. * after)
    return 1. - after


def anchored_weights(strengths):
    """Interpolate the three weights using cubic smoothstep between anchors."""
    weights = np.asarray(strengths, dtype=float)
    if weights.shape[-1:] != (3,) or not np.isfinite(weights).all() or ((weights < 0.) | (weights > 1.)).any():
        raise ValueError("Expected three finite strengths between zero and one")
    position = np.clip((MINUTES - 30.) / 30., 0., 1.)
    position = position**2 * (3. - 2. * position)
    early = weights[..., 0, None] + (weights[..., 1, None] - weights[..., 0, None]) * position
    late = weights[..., 1, None] + (weights[..., 2, None] - weights[..., 1, None]) * (1. - tail_weights(smooth=True))
    return np.where(MINUTES <= 60, early, late)


def blend(frozen, reference, weights):
    bounded = np.asarray(weights)
    if not np.isfinite(bounded).all() or ((bounded < 0.) | (bounded > 1.)).any():
        raise ValueError("Horizon blends require weights between zero and one")
    result = reference + bounded * (frozen - reference)
    return np.where(bounded == 1., frozen, np.where(bounded == 0., reference, result))


def fit_anchors(actual, frozen, gastric, patient_ids, settings):
    """Fit three strengths with equal-patient, range-weighted causal MAE."""
    grid = np.linspace(0., 1., 9)
    anchor = (1., 1., 0.)
    groups = [np.flatnonzero(patient_ids == name) for name in np.unique(patient_ids)]
    if not groups:
        raise ValueError("The fitting cohort contains no development windows")
    strengths = []
    for column, (minutes, preferred) in enumerate(zip(KNOTS, anchor, strict=True)):
        pos = HORIZON_INDEX[minutes]
        target, parent, base = (x[:, pos, None] for x in (actual, frozen, gastric))
        allowed = grid[grid >= settings["early_floor"]] if column < 2 else grid
        error = np.abs(base + allowed * (parent - base) - target)
        weights = np.where(range_masks(target)["normal"], 1., settings["excursion_weight"])
        loss = np.array([(error[ix] * weights[ix]).sum(axis=0) / weights[ix].sum() for ix in groups]).mean(axis=0)
        objective = loss + settings["penalty"] * np.abs(allowed - preferred)
        order = np.lexsort((allowed, np.abs(allowed - preferred), objective))
        strengths.append(float(allowed[order[0]]))
    return strengths


def reliability_weights(records, target, frozen, gastric, settings):
    """Select anchor strengths from fully released origin-causal forecast outcomes."""
    positions = list(HORIZON_INDEX.values())
    gain = np.abs(gastric[:, positions] - target[:, positions]) - np.abs(frozen[:, positions] - target[:, positions])
    evidence = released_mean(records, np.column_stack((gain, gain > 0.)),
                             days=settings["days"], half_life=settings["half_life"])
    count = evidence.support[:, None]
    confidence = count / (count + settings["support_prior"])
    signal = (np.clip(evidence.values[:, :3] / settings["gain_scale"], 0., 1.)
              * np.clip(2. * evidence.values[:, 3:] - 1., 0., 1.))
    reliability = confidence * signal
    strength = reliability.copy()
    floor = settings["early_floor"]
    strength[:, :2] = floor + (1. - floor) * reliability[:, :2]
    strength[evidence.support < settings["min_completed"]] = [1., 1., 0.]
    return anchored_weights(strength)
