"""Research-only Padova meal delivery and a second gut absorption pathway."""
from __future__ import annotations

import numpy as np
import pandas as pd
from numba import njit

from carb_calibration import TG, correct_gastric_time
from common import optimize
from physiology_diagnostics import derivatives

BIOAVAILABLE_MMOL_PER_GRAM = 0.8 * (1000.0 / 180.1559)


def delivery_evidence(frame, steps, cuts):
    """Match only unambiguous full-dose courses ending before the next announcement."""
    if set(frame.split) != {"development"}:
        raise ValueError("Delivery templates are development-only")
    rows = []
    fractions = {band: [] for band in range(len(cuts) + 1)}
    for (_, patient), group in frame.groupby(["dataset", "patient_id"], sort=True):
        announced = group.carbs_g.to_numpy(float)
        consumed = group.consumed_carbs_g.to_numpy(float)
        if not np.isfinite(consumed).all() or (consumed < 0).any():
            raise ValueError("Invalid recorded consumption")
        starts = np.flatnonzero(announced > 0.)
        patient_matches = []
        for start, stop in zip(starts, np.r_[starts[1:], len(announced)], strict=True):
            if start == 0 or start + steps > len(announced) or consumed[start - 1] > 0 or consumed[start] <= 0:
                continue
            course = consumed[start:min(stop, start + steps)]
            dose = announced[start]
            if not np.isclose(course.sum(), dose, rtol=0, atol=1e-6):
                continue
            distribution = np.zeros(steps)
            distribution[:len(course)] = course / course.sum()
            size = int(np.searchsorted(cuts, dose, side="right"))
            fractions[size].append((patient, distribution))
            patient_matches.append(distribution)
        matched = np.asarray(patient_matches).reshape(-1, steps)
        rows.append({
            "patient_id": patient, "announcements": len(starts),
            "announcements_with_same_bin_consumption": int((consumed[starts] > 0).sum()),
            "consumption_bins": int((consumed > 0).sum()),
            "announced_g": announced.sum(), "consumed_g": consumed.sum(),
            "matched_meals": len(matched), "matched_multi_bin": int(((matched > 0).sum(axis=1) > 1).sum()),
            "matched_com_delay_minutes": float((matched @ (np.arange(steps) * 5.)).mean()) if len(matched) else None,
        })
    return pd.DataFrame(rows), fractions


def delivery_template(evidence, patients, min_support, steps):
    """Average equal-weight completed meals within size bands with identity fallback."""
    output = []
    for samples in evidence.values():
        usable = [profile for patient, profile in samples if patient in patients]
        if len(usable) >= min_support:
            profile = np.mean(usable, axis=0)
            output.append(profile / profile.sum())
        else:
            profile = np.zeros(steps)
            profile[0] = 1.
            output.append(profile)
    return np.asarray(output)


def spread_delivery(replay, future, template, cuts):
    """Each announcement starts now; scheduled grams beyond the horizon stay in the ledger."""
    h = replay.shape[1] - 1
    events = np.concatenate((replay[:, :-1, 3], future[:, :, 2]), axis=1).astype(float)
    scheduled = np.zeros((len(events), events.shape[1] + template.shape[1] - 1))
    flagged = np.nonzero(events)
    amounts = events[flagged]
    fractions = template[np.searchsorted(cuts, amounts, side="right")]
    for step, share in enumerate(fractions.T):
        scheduled[flagged[0], flagged[1] + step] += amounts * share
    np.testing.assert_allclose(scheduled.sum(axis=1), events.sum(axis=1), rtol=0, atol=1e-9)
    hist, fut = replay.astype(float), future.astype(float)
    hist[:, :h, 3] = scheduled[:, :h]
    fut[:, :, 2] = scheduled[:, h:events.shape[1]]
    return hist, fut, scheduled[:, events.shape[1]:].sum(axis=1)


def adaptive_time(theta, history, rule):
    """Shorten only with an observed active meal and positive measured glucose trend."""
    carbs = history[:, -25:, 3]
    age = 5. * np.argmax(carbs[:, ::-1] > 0., axis=1)
    grams = np.take_along_axis(carbs[:, ::-1], (age / 5).astype(int)[:, None], axis=1)[:, 0]
    trend = (history[:, -1, 0] - history[:, -4, 0]) / 15.
    strength = (np.clip((trend - rule["min_slope"]) / 2., 0., 1.)
                * np.clip(1. - age / rule["age_minutes"], 0., 1.)
                * np.clip(grams / 45., 0., 1.))
    return correct_gastric_time(theta, np.log(rule["minimum_factor"]) * strength, 1.)


@njit(cache=True, inline="always")
def gut_derivatives(state, theta, basal, slow, out):
    derivatives(state[:10], theta, basal, 70., out[:10])
    out[0] += state[11] / slow
    out[10] = -state[10] / slow
    out[11] = (state[10] - state[11]) / slow
    # Measure mass leaving the two gut pathways independently of the forecast.
    out[12] = state[9] / theta[TG] + state[11] / slow


@njit(cache=True, inline="always")
def advance(state, inputs, theta, slow, slow_fraction, stages):
    basal, bolus, grams = inputs
    state[2] += bolus * 1000.
    dose = grams * BIOAVAILABLE_MMOL_PER_GRAM
    state[8] += dose * (1. - slow_fraction)
    state[10] += dose * slow_fraction
    first, second, third, fourth, intermediate = stages
    for _ in range(5):
        gut_derivatives(state, theta, basal, slow, first)
        for i in range(13):
            intermediate[i] = state[i] + first[i] / 2.
        gut_derivatives(intermediate, theta, basal, slow, second)
        for i in range(13):
            intermediate[i] = state[i] + second[i] / 2.
        gut_derivatives(intermediate, theta, basal, slow, third)
        for i in range(13):
            intermediate[i] = state[i] + third[i]
        gut_derivatives(intermediate, theta, basal, slow, fourth)
        for i in range(13):
            state[i] += (first[i] + 2. * second[i] + 2. * third[i] + fourth[i]) / 6.


@njit(cache=True, nogil=True)
def simulate_absorption(replay, future, parameters, fast, slow, slow_fraction):
    n = len(replay)
    forecasts = np.empty((n, future.shape[1]))
    rates = np.empty_like(forecasts)
    negative = np.zeros(n, dtype=np.int64)
    mass_error = np.empty(n)
    origin_glucose = np.empty(n)
    vg = 0.16 * 70.
    stages = np.empty((5, 13))
    for row in range(n):
        theta = parameters[row].copy()
        theta[TG] = fast[row]
        basal = replay[row, 0, 1] * 1000. / 60.
        insulin = basal / (0.138 * 0.12 * 70.)
        x1, x2, x3 = theta[0] * insulin, theta[1] * insulin, theta[2] * insulin
        q1 = replay[row, 0, 0] / 18.01559 * vg
        depot = basal * theta[3]
        state = np.array([q1, x1 * q1 / (0.066 + x2), depot, depot, insulin, x1, x2, x3,
                          0., 0., 0., 0., 0.])
        delivered = 0.
        for step in range(replay.shape[1] - 1):
            advance(state, replay[row, step, 1:], theta, slow[row], slow_fraction, stages)
            state[0] = replay[row, step + 1, 0] / 18.01559 * vg
            delivered += replay[row, step, 3]
        origin_glucose[row] = state[0] / vg * 18.01559
        for step in range(future.shape[1]):
            advance(state, future[row, step], theta, slow[row], slow_fraction, stages)
            forecasts[row, step] = state[0] / vg * 18.01559
            rates[row, step] = state[9] / fast[row] + state[11] / slow[row]
            negative[row] += state[7] > 1.
            delivered += future[row, step, 2]
        accounted = (state[8] + state[9] + state[10] + state[11] + state[12]) / BIOAVAILABLE_MMOL_PER_GRAM
        mass_error[row] = accounted - delivered
    return forecasts, rates, negative, mass_error, origin_glucose


def path_times(theta, rule):
    base = theta[:, TG].astype(float)
    fraction = rule["slow_fraction"]
    fast = np.clip(base * rule["fast_factor"], optimize.LOWER[TG], optimize.UPPER[TG])
    slow = np.clip(base * rule["slow_factor"], fast, optimize.UPPER[TG])
    return fast, slow, fraction
