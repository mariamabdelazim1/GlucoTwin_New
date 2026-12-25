"""Scalar RK4 evaluation for many small research-only solver calls.

The runner checks this kernel against optimize.simulate and reports native
simulator forecasts for the winning oracle parameter vectors.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numba import njit
from scipy.optimize import least_squares


@njit(cache=True, inline="always")
def derivatives(y, theta, basal, weight, out):
    q1, q2, s1, s2, insulin, x1, x2, x3, d1, d2 = y
    si1, si2, si3, ti, tg, egp0, f01 = theta
    vg, vi = 0.16 * weight, 0.12 * weight
    glucose = q1 / vg
    out[0] = (-f01 * weight * min(glucose / 4.5, 1.0) - x1 * q1 + 0.066 * q2
              - 0.003 * max(glucose - 9.0, 0.0) * vg + d2 / tg + egp0 * weight * (1.0 - x3))
    out[1] = x1 * q1 - (0.066 + x2) * q2
    out[2] = basal * 1000.0 / 60.0 - s1 / ti
    out[3] = (s1 - s2) / ti
    out[4] = s2 / (ti * vi) - 0.138 * insulin
    out[5] = -0.006 * x1 + 0.006 * si1 * insulin
    out[6] = -0.06 * x2 + 0.06 * si2 * insulin
    out[7] = -0.03 * x3 + 0.03 * si3 * insulin
    out[8] = -d1 / tg
    out[9] = (d1 - d2) / tg


@njit(cache=True, inline="always")
def advance(y, inputs, theta, weight, substeps, stages):
    basal, bolus, carbs = inputs
    y[2] += bolus * 1000.0
    y[8] += carbs * 0.8 * (1000.0 / 180.1559)
    first, second, third, fourth, intermediate = stages
    duration = 5.0 / substeps
    for _ in range(substeps):
        derivatives(y, theta, basal, weight, first)
        for i in range(10):
            intermediate[i] = y[i] + duration * first[i] / 2.0
        derivatives(intermediate, theta, basal, weight, second)
        for i in range(10):
            intermediate[i] = y[i] + duration * second[i] / 2.0
        derivatives(intermediate, theta, basal, weight, third)
        for i in range(10):
            intermediate[i] = y[i] + duration * third[i]
        derivatives(intermediate, theta, basal, weight, fourth)
        for i in range(10):
            y[i] += duration * (first[i] + 2.0 * second[i] + 2.0 * third[i] + fourth[i]) / 6.0


@njit(cache=True, nogil=True)
def simulate_one(history, future, theta, weight, substeps=5, alignment=1.0, origin_alignment=1.0):
    """The history has 73 CGMs and 72 completed event intervals before origin."""
    vg = 0.16 * weight
    basal = history[0, 1] * 1000.0 / 60.0
    insulin = basal / (0.138 * 0.12 * weight)
    x1, x2, x3 = theta[0] * insulin, theta[1] * insulin, theta[2] * insulin
    q1 = history[0, 0] / 18.01559 * vg
    insulin_depot = theta[3] * basal
    y = np.array([q1, x1 * q1 / (0.066 + x2), insulin_depot, insulin_depot, insulin, x1, x2, x3, 0.0, 0.0])
    stages = np.empty((5, 10), dtype=np.float64)
    for step in range(len(history) - 1):
        advance(y, history[step, 1:], theta, weight, substeps, stages)
        amount = origin_alignment if step == len(history) - 2 else alignment
        observed = history[step + 1, 0] / 18.01559 * vg
        y[0] = amount * observed + (1.0 - amount) * y[0]
    origin_glucose = y[0] / vg * 18.01559
    prediction = np.empty(len(future), dtype=np.float64)
    negative_egp = 0
    for step in range(len(future)):
        advance(y, future[step], theta, weight, substeps, stages)
        prediction[step] = y[0] / vg * 18.01559
        negative_egp += y[7] > 1.0
    return prediction, origin_glucose, negative_egp


@njit(cache=True, nogil=True)
def simulate_batch(history, future, theta, weights, substeps=5, alignment=1.0, origin_alignment=1.0):
    forecasts = np.empty((len(history), future.shape[1]), dtype=np.float64)
    origins = np.empty(len(history), dtype=np.float64)
    negative_egp = np.empty(len(history), dtype=np.int64)
    for index in range(len(history)):
        forecasts[index], origins[index], negative_egp[index] = simulate_one(
            history[index], future[index], theta[index], weights[index], substeps, alignment, origin_alignment,
        )
    return forecasts, origins, negative_egp


@dataclass(frozen=True)
class Fit:
    theta: np.ndarray
    prediction: np.ndarray
    mse: float
    summaries: list[dict]
    pre_verification_mse: float


def fit_parameters(history, future, target, lower, upper, starts, settings, *, verify=True):
    """Minimize 24-point trajectory MSE with bounded, log-scaled parameters."""
    log_lower, log_span = np.log(lower), np.log(upper / lower)

    def simulate(normalized):
        theta = np.exp(log_lower + normalized * log_span)
        return simulate_one(history, future, theta, 70.0)[0]

    def residual(normalized):
        prediction = simulate(normalized)
        # An extra residual guides the solver away from nonpositive paths.
        return np.r_[(prediction - target) / 30.0, np.minimum(prediction - 1.0, 0.0) / 3.0]

    def candidate(normalized):
        prediction = simulate(normalized)
        mse = float(np.mean(np.square(prediction - target)))
        if not np.isfinite(prediction).all() or (prediction <= 0).any():
            mse = np.inf
        return mse, normalized, prediction

    def solve(x0, limit, tolerance):
        result = least_squares(residual, x0, bounds=(0.0, 1.0), method="trf",
                               max_nfev=limit, ftol=tolerance, xtol=tolerance, gtol=tolerance)
        outcome = candidate(result.x)
        return outcome, {"status": int(result.status), "nfev": int(result.nfev),
                         "optimality": float(result.optimality), "mse": outcome[0]}

    best = None
    summaries = []
    for start in starts:
        x0 = np.clip((np.log(start) - log_lower) / log_span, 0.0, 1.0)
        fitted, info = solve(x0, settings["initial_max_evaluations"], settings["initial_tolerance"])
        summaries.append(info)
        for option in (candidate(x0), fitted):
            if best is None or option[0] < best[0]:
                best = option
    if best is None or not np.isfinite(best[0]):
        raise RuntimeError("No positive finite retrospective trajectory")
    initial_mse = best[0]
    if verify:
        fitted, info = solve(best[1], settings["verification_max_evaluations"], settings["verification_tolerance"])
        summaries.append(info)
        if fitted[0] < best[0]:
            best = fitted
    mse, normalized, prediction = best
    return Fit(np.exp(log_lower + normalized * log_span), prediction, mse, summaries, initial_mse)


def oracle_window(window, settings, lower, upper, outer_lower, outer_upper, nominal):
    history, future, target, theta, random_start = window
    o2 = fit_parameters(history, future, target, lower, upper, [*theta, nominal, random_start], settings)
    o3 = fit_parameters(history, future, target, outer_lower, outer_upper,
                        [o2.theta, *theta, nominal, random_start], settings)
    individual = []
    for index in range(len(lower)):
        one_lower, one_upper = lower.copy(), upper.copy()
        one_lower[index], one_upper[index] = outer_lower[index], outer_upper[index]
        individual.append(fit_parameters(history, future, target, one_lower, one_upper,
                                         [o2.theta, o3.theta, nominal], settings, verify=False))
    return {"O2": o2, "O3": o3, **{f"S5_{index}": fit for index, fit in enumerate(individual)}}
