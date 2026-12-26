"""Reduced-state filters conditioned on the frozen five-minute CGM projection."""
from __future__ import annotations

import numpy as np
from numba import njit

from carbohydrate_timing import BIOAVAILABLE_MMOL_PER_GRAM
from physiology_diagnostics import advance

GLUCOSE = 18.01559 / (.16 * 70.)
STATE_SCALE = np.array([1., 40., 2500., 2500., 20., .04, .006, .5, 60., 60.])


@njit(cache=True, inline="always")
def equilibrium(row, theta):
    basal = row[1] * 1000. / 60.
    insulin = basal / (.138 * .12 * 70.)
    x1, x2, x3 = theta[0] * insulin, theta[1] * insulin, theta[2] * insulin
    q1 = row[0] / GLUCOSE
    depot = basal * theta[3]
    return np.array([q1, x1 * q1 / (.066 + x2), depot, depot, insulin, x1, x2, x3, 0., 0.])


@njit(cache=True)
def project_hidden(state, anchor, active, cap, intake):
    count = 0
    for index in active:
        width = cap * anchor[index]
        bounded = min(max(state[index], max(anchor[index] - width, 0.)), anchor[index] + width)
        count += bounded != state[index]
        state[index] = bounded
    total = state[8] + state[9]
    if total > intake + 1e-10:
        state[8] *= intake / total
        state[9] *= intake / total
        count += 1
    return count


@njit(cache=True)
def scaled_transition(sample, controls, theta, active, scales, scratch):
    advance(sample, controls, theta, 70., 5, scratch)
    encoded = np.empty(len(active) + 1)
    for i, component in enumerate(active):
        encoded[i] = sample[component] / scales[i]
    encoded[-1] = sample[0] * GLUCOSE
    return encoded


@njit(cache=True)
def ekf_moments(state, inputs, theta, active, scales, covariance, scratch):
    n = len(active)
    next_state = state.copy()
    predicted = scaled_transition(next_state, inputs, theta, active, scales, scratch)
    jacobian = np.empty((n + 1, n))
    for i, component in enumerate(active):
        perturbed = state.copy()
        delta = 1e-4 * scales[i]
        perturbed[component] += delta
        plus = scaled_transition(perturbed, inputs, theta, active, scales, scratch)
        jacobian[:, i] = (plus - predicted) / 1e-4
    full_covariance = (jacobian @ covariance) @ jacobian.T.copy()
    return next_state, predicted, full_covariance, 0.


@njit(cache=True)
def ukf_moments(state, inputs, theta, active, scales, covariance, scratch):
    n = len(active)
    next_state = state.copy()
    # Shared alpha=1, kappa=1, beta=2. All mean/covariance weights are positive.
    spread = np.sqrt(n + 1.)
    root = np.linalg.cholesky(covariance)
    points = np.empty((2*n + 1, n + 1))
    points[0] = scaled_transition(next_state, inputs, theta, active, scales, scratch)
    contraction = 0.
    for col in range(n):
        shrink = 1.
        offset = np.empty(n)
        for j, component in enumerate(active):
            offset[j] = root[j, col] * scales[j] * spread
            if offset[j] != 0.:
                shrink = min(shrink, state[component] / np.abs(offset[j]))
        contraction += shrink < 1.
        for sign in range(2):
            sample = state.copy()
            for j, component in enumerate(active):
                sample[component] = max(0., state[component] + (2*sign - 1) * shrink * offset[j])
            points[1 + 2*col + sign] = scaled_transition(sample, inputs, theta, active, scales, scratch)
    predicted = (points.sum(axis=0) + points[0]) / (2. * (n + 1.))
    difference = points - predicted
    central = np.ascontiguousarray(difference[0])
    weights = difference / (2. * (n + 1.))
    full_covariance = weights.T @ difference + (2. + .5/(n + 1.)) * np.outer(central, central)
    return next_state, predicted, full_covariance, contraction


@njit(cache=True)
def filter_one(history, theta, active, use_ukf, initial_sd, process_sd, observation_sd, stride,
               cap, huber, initial_q2_delta):
    n = len(active)
    scales = STATE_SCALE[active]
    state = equilibrium(history[0], theta)
    anchor = state.copy()
    state[1] *= 1. + initial_q2_delta
    covariance = np.eye(n) * initial_sd**2
    scratch = np.empty((5, 10))
    info = np.zeros(15)
    intake = 0.
    count = len(history) - 1
    for step in range(count):
        inputs = history[step, 1:]
        observe = (step + 1) % stride == 0
        intake += inputs[2] * BIOAVAILABLE_MMOL_PER_GRAM
        advance(anchor, inputs, theta, 70., 5, scratch)
        if use_ukf:
            state, predicted, joint, contraction = ukf_moments(state, inputs, theta, active, scales, covariance, scratch)
            info[8] += contraction
        else:
            state, predicted, joint, _ = ekf_moments(state, inputs, theta, active, scales, covariance, scratch)
        covariance = joint[:n, :n].copy()
        for j in range(n):
            covariance[j, j] += process_sd**2
        latent = predicted[:n].copy()
        uncertainty = max(joint[-1, -1], 0.) + observation_sd**2
        innovation = history[step + 1, 0] - predicted[-1]
        if observe:
            gain = joint[:n, -1] / uncertainty
            robust = min(max(innovation, -huber*np.sqrt(uncertainty)), huber*np.sqrt(uncertainty))
            latent += gain * robust
            # Robust attenuation also limits covariance contraction when innovations are atypical.
            weight = min(1., huber*np.sqrt(uncertainty) / max(np.abs(innovation), 1e-12))
            covariance -= weight * np.outer(gain, joint[:n, -1])
            nis = innovation**2 / uncertainty
            info[0] += 1.
            info[1] += innovation
            info[2] += np.abs(innovation)
            info[3] += nis
            info[4] += (nis > 3.84145882)
            info[5] += (robust != innovation)
            if step < count / 3.:
                info[9] += nis
                info[10] += 1.
            if step >= 2. * count / 3.:
                info[11] += nis
                info[12] += 1.
        for j, component in enumerate(active):
            state[component] = latent[j] * scales[j]
        info[7] += project_hidden(state, anchor, active, cap, intake)
        covariance = .5 * (covariance + covariance.T)
        sigma = np.sqrt(np.maximum(np.diag(covariance), 1e-12))
        taper = np.minimum(1., initial_sd / sigma)
        covariance *= np.outer(taper, taper)
        for j in range(n):
            covariance[j, j] += 1e-12
        if not np.isfinite(state).all() or (state[1:] < 0.).any() or not np.isfinite(covariance).all():
            info[6] = 1.
            return state, covariance, info
        # The measurement is never a posterior update of Q1. It sets the exact
        # starting glucose for the next interval after the one-step innovation.
        state[0] = history[step + 1, 0] / GLUCOSE
        anchor[0] = state[0]
    info[13] = np.trace(covariance)
    info[14] = np.linalg.eigvalsh(covariance)[0]
    return state, covariance, info


@njit(cache=True, nogil=True)
def filter_batch(history, parameters, active, use_ukf, initial_sd, process_sd, observation_sd,
                 stride, cap, huber, initial_q2_delta=0.):
    states = np.empty((len(history), 10))
    covariance = np.empty((len(history), len(active), len(active)))
    details = np.empty((len(history), 15))
    for row in range(len(history)):
        states[row], covariance[row], details[row] = filter_one(
            history[row], parameters[row], active, use_ukf, initial_sd, process_sd, observation_sd,
            stride, cap, huber, initial_q2_delta,
        )
    return states, covariance, details


@njit(cache=True, nogil=True)
def observation_probes(history, parameters, components, increments, steps, stride):
    """Local, conditional observability for prior-state perturbations, with no assimilation."""
    n = len(components)
    signatures = np.empty((len(history), steps // stride, n))
    baseline_state = np.empty((len(history), n))
    scratch = np.empty((5, 10))
    for row in range(len(history)):
        h, theta = history[row], parameters[row]
        split = len(h) - 1 - steps
        anchor = equilibrium(h[0], theta)
        for step in range(split):
            advance(anchor, h[step, 1:], theta, 70., 5, scratch)
            anchor[0] = h[step + 1, 0] / GLUCOSE
        states = np.empty((n + 1, 10))
        for axis in range(n):
            states[axis] = anchor
            states[axis, components[axis]] += increments[axis]
            baseline_state[row, axis] = anchor[components[axis]]
        states[n] = anchor
        for step in range(split, len(h) - 1):
            for axis in range(n + 1):
                advance(states[axis], h[step, 1:], theta, 70., 5, scratch)
            if (step + 1 - split) % stride == 0:
                slot = (step + 1 - split) // stride - 1
                for axis in range(n):
                    signatures[row, slot, axis] = (states[axis, 0] - states[n, 0]) * GLUCOSE
            for axis in range(n + 1):
                states[axis, 0] = h[step + 1, 0] / GLUCOSE
    return signatures, baseline_state
