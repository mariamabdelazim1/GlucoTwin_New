"""Constrained ten-state UKF using the unchanged Hovorka transition."""
from __future__ import annotations

from dataclasses import dataclass
import math
import time

import numpy as np
import torch

from bolus_optimization.physiology import (
    KE_PER_MIN, K12_PER_MIN, MG_DL_PER_MMOL_L, STATE_NAMES,
    VG_L_PER_KG, VI_L_PER_KG, advance_state,
)

STATE_SCALES = torch.tensor(
    [12.0, 12.0, 120.0, 120.0, 8.0, 0.004, 0.012, 0.08, 8.0, 8.0],
    dtype=torch.float64,
)


@dataclass(frozen=True)
class UKFConfig:
    name: str
    p0_multiplier: float
    q_multiplier: float
    measurement_sd_mg_dl: float
    alpha: float
    beta: float = 2.0
    kappa: float = 0.0


@dataclass
class UKFResult:
    state: torch.Tensor
    covariance: torch.Tensor
    innovations_mg_dl: np.ndarray
    nis: np.ndarray
    runtime_seconds: float
    psd_repairs: int
    cholesky_repairs: int
    state_projections: int
    transition_failures: int
    missing_updates: int
    fallback_count: int


def glucose_measurement(state: torch.Tensor, weight_kg: float = 70.0) -> torch.Tensor:
    return state[..., 0] / (VG_L_PER_KG * weight_kg) * MG_DL_PER_MMOL_L


def equilibrium_state(glucose_mg_dl: torch.Tensor, first_inputs: torch.Tensor,
                      theta: torch.Tensor, weight_kg: float = 70.0) -> torch.Tensor:
    """The exact pre-replay state used by the existing hard-alignment initializer."""
    basal_m_u_min = first_inputs[:, 0] * 1000 / 60
    insulin = basal_m_u_min / (KE_PER_MIN * VI_L_PER_KG * weight_kg)
    si1, si2, si3, tmax_i = theta[:, 0], theta[:, 1], theta[:, 2], theta[:, 3]
    x1, x2, x3 = si1 * insulin, si2 * insulin, si3 * insulin
    q1 = glucose_mg_dl / MG_DL_PER_MMOL_L * (VG_L_PER_KG * weight_kg)
    zero = torch.zeros_like(q1)
    return torch.stack((q1, x1 * q1 / (K12_PER_MIN + x2),
                        basal_m_u_min * tmax_i, basal_m_u_min * tmax_i,
                        insulin, x1, x2, x3, zero, zero), dim=-1)


def sigma_weights(config: UKFConfig, n: int = 10):
    lam = config.alpha ** 2 * (n + config.kappa) - n
    scale = n + lam
    if scale <= 0:
        raise ValueError("UKF sigma-point scale must be positive")
    wm = torch.full((2 * n + 1,), 1 / (2 * scale), dtype=torch.float64)
    wc = wm.clone(); wm[0] = lam / scale
    wc[0] = wm[0] + (1 - config.alpha ** 2 + config.beta)
    return wm, wc, scale


def sigma_points(mean: torch.Tensor, covariance: torch.Tensor, config: UKFConfig):
    wm, wc, scale = sigma_weights(config, mean.shape[-1])
    chol, info = torch.linalg.cholesky_ex(covariance * scale)
    if bool((info > 0).any()):
        raise torch.linalg.LinAlgError("covariance Cholesky failed after repair")
    offsets = chol.transpose(-1, -2)
    points = torch.cat((mean[:, None, :], mean[:, None, :] + offsets,
                        mean[:, None, :] - offsets), dim=1)
    return points, wm.to(mean.device), wc.to(mean.device)


def _repair_psd(covariance: torch.Tensor, minimum: float = 1e-12):
    covariance = (covariance + covariance.transpose(-1, -2)) / 2
    eigenvalues, eigenvectors = torch.linalg.eigh(covariance)
    repaired = eigenvalues < minimum
    clipped = torch.clamp(eigenvalues, min=minimum)
    covariance = eigenvectors @ torch.diag_embed(clipped) @ eigenvectors.transpose(-1, -2)
    return covariance, int(repaired.any(dim=1).sum().item())


def _project_states(states: torch.Tensor):
    invalid = states < 0
    count = int(invalid.sum().item())
    states = torch.clamp(states, min=0)
    states[..., 0] = torch.clamp(states[..., 0], min=1e-8)
    return states, count


def run_ukf(glucose_history: torch.Tensor, replay_inputs: torch.Tensor,
            theta: torch.Tensor, config: UKFConfig, weight_kg: float = 70.0,
            substeps: int = 5) -> UKFResult:
    """Filter 72 completed intervals; the last update is at forecast origin."""
    started = time.perf_counter()
    glucose = glucose_history.to(torch.float64)
    inputs = replay_inputs.to(torch.float64)
    parameters = theta.to(torch.float64)
    if glucose.ndim != 2 or glucose.shape[1] != 73:
        raise ValueError("glucose_history must be (batch,73)")
    if inputs.shape != (len(glucose), 72, 3) or parameters.shape != (len(glucose), 7):
        raise ValueError("UKF replay shapes are inconsistent")
    batch, n = len(glucose), 10
    mean = equilibrium_state(glucose[:, 0], inputs[:, 0], parameters, weight_kg)
    p0_sd = STATE_SCALES * config.p0_multiplier
    q_sd = STATE_SCALES * config.q_multiplier
    covariance = torch.diag(p0_sd.square()).expand(batch, n, n).clone()
    process = torch.diag(q_sd.square()).expand(batch, n, n)
    measurement_variance = config.measurement_sd_mg_dl ** 2
    innovations, nis = [], []
    psd_repairs = cholesky_repairs = projections = transition_failures = 0
    missing_updates = fallbacks = 0
    for interval in range(72):
        covariance, repaired = _repair_psd(covariance); psd_repairs += repaired
        try:
            points, wm, wc = sigma_points(mean, covariance, config)
        except torch.linalg.LinAlgError:
            cholesky_repairs += batch
            covariance = covariance + torch.eye(n, dtype=torch.float64)[None] * 1e-9
            covariance, repaired = _repair_psd(covariance); psd_repairs += repaired
            points, wm, wc = sigma_points(mean, covariance, config)
        points, projected = _project_states(points); projections += projected
        flat = points.reshape(-1, n)
        repeated_theta = parameters[:, None, :].expand(-1, 2 * n + 1, -1).reshape(-1, 7)
        repeated_inputs = inputs[:, interval:interval + 1, :].expand(-1, 2 * n + 1, -1).reshape(-1, 3)
        advanced = advance_state(flat, repeated_theta, repeated_inputs, weight_kg, substeps)
        propagated = advanced.state.reshape(batch, 2 * n + 1, n)
        valid = advanced.validity.valid_mask.reshape(batch, 2 * n + 1)
        if not bool(valid.all()):
            transition_failures += int((~valid).sum().item())
            fallbacks += int((~valid.all(dim=1)).sum().item())
            propagated = torch.where(valid[..., None], propagated, points)
        predicted_mean = torch.sum(wm[None, :, None] * propagated, dim=1)
        delta = propagated - predicted_mean[:, None, :]
        predicted_covariance = torch.einsum("s,bsi,bsj->bij", wc, delta, delta) + process
        predicted_covariance, repaired = _repair_psd(predicted_covariance); psd_repairs += repaired
        measured_sigma = glucose_measurement(propagated, weight_kg)
        predicted_measurement = torch.sum(wm[None, :] * measured_sigma, dim=1)
        measurement_delta = measured_sigma - predicted_measurement[:, None]
        innovation_covariance = torch.sum(wc[None, :] * measurement_delta.square(), dim=1) + measurement_variance
        cross = torch.einsum("s,bsi,bs->bi", wc, delta, measurement_delta)
        observation = glucose[:, interval + 1]
        finite_observation = torch.isfinite(observation) & (observation > 0)
        innovation = observation - predicted_measurement
        gain = cross / innovation_covariance[:, None]
        updated_mean = predicted_mean + gain * innovation[:, None]
        updated_covariance = predicted_covariance - torch.einsum("bi,bj,b->bij", gain, gain, innovation_covariance)
        missing_updates += int((~finite_observation).sum().item())
        mean = torch.where(finite_observation[:, None], updated_mean, predicted_mean)
        covariance = torch.where(finite_observation[:, None, None], updated_covariance, predicted_covariance)
        mean, projected = _project_states(mean); projections += projected
        covariance, repaired = _repair_psd(covariance); psd_repairs += repaired
        innovations.append(torch.where(finite_observation, innovation, torch.nan).cpu().numpy())
        nis.append(torch.where(finite_observation, innovation.square() / innovation_covariance, torch.nan).cpu().numpy())
    return UKFResult(mean.to(torch.float32), covariance.to(torch.float32),
        np.stack(innovations, axis=1), np.stack(nis, axis=1),
        time.perf_counter() - started, psd_repairs, cholesky_repairs, projections,
        transition_failures, missing_updates, fallbacks)


def state_names():
    return tuple(STATE_NAMES)
