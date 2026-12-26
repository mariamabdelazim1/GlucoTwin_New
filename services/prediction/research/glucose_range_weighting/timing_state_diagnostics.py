"""Research-only views and bounded oracle probes around the native replay."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numba import njit
from scipy.optimize import least_squares

from common import optimize
from physiology_diagnostics import advance

STATE_NAMES = ("Q1", "Q2", "S1", "S2", "I", "X1", "X2", "X3", "D1", "D2")
STATE_GROUPS = {"q2": (1,), "gut": (8, 9), "insulin_depot": (2, 3, 4), "insulin_action": (5, 6, 7),
                "all_hidden": tuple(range(1, 10))}
PARAM_GROUPS = {"insulin": (0, 1, 2, 3), "glucose_flux": (5, 6), "all_parameters": tuple(range(7))}
LOWER = np.asarray(optimize.LOWER, dtype=float)
UPPER = np.asarray(optimize.UPPER, dtype=float)
LOG_LOWER, LOG_SPAN = np.log(LOWER), np.log(UPPER / LOWER)
ORACLE_GROUPS = {
    **{f"single_{name}": ((i,), ()) for i, name in enumerate(optimize.PARAM_NAMES)},
    **{f"group_{name}": (indices, ()) for name, indices in PARAM_GROUPS.items()},
    **{f"state_{name}": ((), indices) for name, indices in STATE_GROUPS.items()},
    "joint_parameters_states": (PARAM_GROUPS["all_parameters"], STATE_GROUPS["all_hidden"]),
}


@njit(cache=True, nogil=True)
def replay_states(history, theta, repeated=True):
    """The original basal steady-state initialization and Q1 projection."""
    vg = 0.16 * 70.
    basal = history[0, 1] * 1000. / 60.
    plasma = basal / (0.138 * 0.12 * 70.)
    x1, x2, x3 = theta[0] * plasma, theta[1] * plasma, theta[2] * plasma
    q1 = history[0, 0] / 18.01559 * vg
    depot = basal * theta[3]
    y = np.array([q1, x1 * q1 / (0.066 + x2), depot, depot, plasma, x1, x2, x3, 0., 0.])
    stages = np.empty((5, 10), dtype=np.float64)
    innovations = np.empty(len(history) - 1, dtype=np.float64)
    for step in range(len(history) - 1):
        advance(y, history[step, 1:], theta, 70., 5, stages)
        observed = history[step + 1, 0]
        innovations[step] = observed - y[0] / vg * 18.01559
        if repeated or step == len(history) - 2:
            y[0] = observed / 18.01559 * vg
    return y, innovations


@njit(cache=True, nogil=True)
def state_forecast(state, future, theta):
    """Use the existing RK4 integrator with an exposed forecast-origin state."""
    y = state.copy()
    trace = np.empty((len(future), 10), dtype=np.float64)
    stages = np.empty((5, 10), dtype=np.float64)
    for step in range(len(future)):
        advance(y, future[step], theta, 70., 5, stages)
        trace[step] = y
    return trace


@njit(cache=True, nogil=True)
def replay_batch(history, theta, repeated=True):
    origins = np.empty((len(theta), 10), dtype=np.float64)
    innovations = np.empty((len(theta), history.shape[1] - 1), dtype=np.float64)
    for index in range(len(theta)):
        origins[index], innovations[index] = replay_states(history[index], theta[index], repeated)
    return origins, innovations


@njit(cache=True, nogil=True)
def forecast_batch(origins, future, theta):
    traces = np.empty((len(theta), future.shape[1], 10), dtype=np.float32)
    for index in range(len(theta)):
        traces[index] = state_forecast(origins[index], future[index], theta[index])
    return traces


def glucose_from_trace(traces):
    return traces[..., 0] * (18.01559 / (0.16 * 70.))


def egp_from_trace(traces, theta):
    return (1. - traces[:, :, 7]) * (70. * theta[:, 5, None])


def perturb_hidden(state, group, relative_change):
    result = state.copy()
    ix = list(STATE_GROUPS[group])
    result[..., ix] = np.maximum(result[..., ix] * (1. + relative_change), 0.)
    return result


@dataclass(frozen=True)
class StateFit:
    theta: np.ndarray
    origin: np.ndarray
    prediction: np.ndarray
    negative_egp_steps: int
    status: int
    evaluations: int
    bound_fraction: float


def fit_window(history, future, target, baseline_theta, base_state, parameter_ix, hidden_ix, config, start_fit=None):
    """Fit restricted forecast parameters and/or hidden state offsets, keeping observed Q1 fixed."""
    baseline_theta = np.asarray(baseline_theta, dtype=np.float64)
    parameter_ix, hidden_ix = np.asarray(parameter_ix, dtype=int), np.asarray(hidden_ix, dtype=int)
    n_params, n_hidden = len(parameter_ix), len(hidden_ix)
    floors = np.asarray(config["state_scale_floor"])[hidden_ix]
    param_start = (np.log(baseline_theta[parameter_ix]) - LOG_LOWER[parameter_ix]) / LOG_SPAN[parameter_ix]
    start = np.r_[np.clip(param_start, 0., 1.), np.zeros(n_hidden)]
    lower, upper = np.r_[np.zeros(n_params), -np.ones(n_hidden)], np.ones(n_params + n_hidden)

    def adjusted(candidate):
        theta = baseline_theta.copy()
        theta[parameter_ix] = np.exp(LOG_LOWER[parameter_ix] + candidate[:n_params] * LOG_SPAN[parameter_ix])
        origin = replay_states(history, theta)[0] if n_params else base_state.copy()
        span = np.maximum(config["state_relative_limit"] * origin[hidden_ix], floors)
        origin[hidden_ix] = np.maximum(origin[hidden_ix] + span * candidate[n_params:], 0.)
        return theta, origin

    def simulate(candidate):
        theta, origin = adjusted(candidate)
        trace = state_forecast(origin, future, theta)
        return theta, origin, trace

    def residual(candidate):
        _, _, trace = simulate(candidate)
        prediction = glucose_from_trace(trace)
        return np.r_[(prediction - target) / 30., np.minimum(prediction - 1., 0.) / 3.]

    starts = [start]
    if start_fit is not None:
        vector = np.r_[(np.log(start_fit.theta[parameter_ix]) - LOG_LOWER[parameter_ix]) / LOG_SPAN[parameter_ix],
                       np.zeros(n_hidden)]
        if n_hidden:
            _, center = adjusted(vector)
            span = np.maximum(config["state_relative_limit"] * center[hidden_ix], floors)
            vector[n_params:] = (start_fit.origin[hidden_ix] - center[hidden_ix]) / span
        starts.append(np.clip(vector, lower, upper))
    result_rows = []
    for initial in starts:
        solve = least_squares(residual, initial, bounds=(lower, upper), method="trf", max_nfev=config["max_evaluations"],
                              ftol=1e-6, xtol=1e-6, gtol=1e-6)
        evaluations = int(solve.nfev)
        candidates = [(initial, 0), (solve.x, solve.status)]
        if solve.status == 0 and config.get("verification_evaluations", 0):
            verify = least_squares(residual, solve.x, bounds=(lower, upper), method="trf",
                                   max_nfev=config["verification_evaluations"], ftol=1e-6, xtol=1e-6, gtol=1e-6)
            evaluations += int(verify.nfev)
            candidates.append((verify.x, verify.status))
        for candidate, status in candidates:
            theta, origin, trace = simulate(candidate)
            prediction = glucose_from_trace(trace)
            if np.isfinite(trace).all() and (prediction > 0.).all() and (trace >= 0.).all():
                mse = float(np.mean((prediction - target)**2))
                boundary = float(np.mean(np.minimum(candidate - lower, upper - candidate) < .02 * (upper - lower)))
                result_rows.append((mse, StateFit(theta, origin, prediction, int((trace[:, 7] > 1.).sum()),
                                                  int(status), evaluations, boundary)))
    if not result_rows:
        raise ValueError("No positive physically bounded trajectory in oracle search")
    return min(result_rows, key=lambda pair: pair[0])[1]


def fit_all(task):
    history, future, target, theta, state, config = task
    fits = {}
    for label, (parameter_ix, hidden_ix) in ORACLE_GROUPS.items():
        warm = fits.get("group_all_parameters") if label == "joint_parameters_states" else None
        fits[label] = fit_window(history, future, target, theta, state, parameter_ix, hidden_ix, config, warm)
    return fits
