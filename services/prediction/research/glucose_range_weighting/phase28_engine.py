"""Batched offline replay of the frozen bolus protocol; no application entry point."""
from __future__ import annotations

import numpy as np
from numba import njit

from physiology_diagnostics import derivatives


@njit(cache=True, inline="always")
def advance_checked(y, inputs, theta, stages):
    """Same RK4 substeps and candidate-local negativity checks as bolus physiology."""
    basal, bolus, carbs = inputs
    y[2] += bolus * np.float32(1000.)
    y[8] += carbs * np.float32(.8) * np.float32(1000. / 180.1559)
    first, second, third, fourth, intermediate = stages
    for substep in range(1, 6):
        derivatives(y, theta, basal, 70., first)
        for i in range(10):
            intermediate[i] = y[i] + first[i] / np.float32(2.)
        derivatives(intermediate, theta, basal, 70., second)
        for i in range(10):
            intermediate[i] = y[i] + second[i] / np.float32(2.)
        derivatives(intermediate, theta, basal, 70., third)
        for i in range(10):
            intermediate[i] = y[i] + third[i]
        derivatives(intermediate, theta, basal, 70., fourth)
        for i in range(10):
            y[i] += (first[i] + np.float32(2.) * second[i] + np.float32(2.) * third[i] + fourth[i]) / np.float32(6.)
            if not np.isfinite(y[i]) or y[i] < -1.e-7:
                return substep
            if y[i] < 0.:
                y[i] = 0.
        if y[0] <= 0.:
            return substep
    return 0


@njit(cache=True, nogil=True)
def advance_many(states, theta, controls):
    out = states.copy()
    failures = np.zeros(len(states), np.int8)
    stages = np.empty((5, 10), np.float32)
    for j in range(len(states)):
        failures[j] = advance_checked(out[j], controls[j], theta[j], stages)
    return out, failures


@njit(cache=True, nogil=True)
def candidate_paths(states, theta, basal, carbs, doses, fractions, steps=48):
    """Origin-held basal, assumed outstanding consumption, candidate bolus once."""
    n, k = len(states), len(doses)
    paths = np.full((n, k, steps), np.nan, np.float32)
    negative = np.zeros((n, k), np.int16)
    stages = np.empty((5, 10), np.float32)
    inputs = np.zeros(3, np.float32)
    for j in range(n):
        inputs[0] = basal[j]
        for candidate in range(k):
            state = states[j].copy()
            for step in range(steps):
                inputs[1] = doses[candidate] if step == 0 else 0.
                inputs[2] = carbs[j] * fractions[step] if step < len(fractions) else 0.
                if advance_checked(state, inputs, theta[j], stages):
                    break
                paths[j, candidate, step] = state[0] / np.float32(11.2) * np.float32(18.01559)
                negative[j, candidate] += state[7] > 1.
    return paths, negative


def select(paths, scoring, doses):
    """Equivalent vectorized score/feasibility/tie-break from scoring.py."""
    valid = np.isfinite(paths).all(axis=-1)
    hard = valid & (np.nan_to_num(paths, nan=-np.inf).min(axis=-1) < scoring.hard_minimum_mg_dl)
    glucose = paths.astype(np.float64)
    scale = scoring.glucose_scale_mg_dl
    low = (np.maximum(scoring.target_lower_mg_dl - glucose, 0.) / scale)**2
    high = (np.maximum(glucose - scoring.target_upper_mg_dl, 0.) / scale)**2
    severe = (np.maximum(scoring.severe_low_threshold_mg_dl - glucose, 0.) / scale)**2
    cost = (scoring.low_weight * low.mean(axis=-1) + scoring.high_weight * high.mean(axis=-1)
            + scoring.severe_low_weight * severe.mean(axis=-1)
            + scoring.insulin_weight * (doses / scoring.insulin_scale_u)**2
            + scoring.terminal_weight * (low + high)[..., -scoring.terminal_window_steps:].mean(axis=-1))
    feasible = valid & ~hard & np.isfinite(cost)
    cost[~feasible] = np.inf
    minimum = cost.min(axis=1)
    has = np.isfinite(minimum)
    tolerance = scoring.absolute_tie_tolerance + scoring.relative_tie_tolerance * minimum[has]
    tied = cost[has] <= minimum[has, None] + tolerance[:, None]
    indexes = np.zeros(len(paths), dtype=int)
    indexes[has] = tied.argmax(axis=1)
    return doses[indexes], has, (~valid).sum(axis=1), hard.sum(axis=1), indexes


def historical_outstanding(announced, consumed):
    """FIFO total outstanding mass; equivalent to the sum of ledger entries."""
    result = np.zeros_like(announced, dtype=np.float64)
    balance = np.zeros(len(announced))
    for step in range(announced.shape[1]):
        result[:, step] = balance + announced[:, step]
        balance = np.maximum(result[:, step] - consumed[:, step], 0.)
    return result
