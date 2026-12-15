"""Smooth periodic time-varying SI/EGP0 profiles and Hovorka simulation."""
from __future__ import annotations

import hashlib
import math
import time

import numpy as np
import pandas as pd
import torch

BLOCK_LABELS = ("00-06", "06-12", "12-18", "18-24")
LOWER_MULTIPLIER = .8
UPPER_MULTIPLIER = 1.2


def bounded_mean_one_profile(raw: torch.Tensor) -> torch.Tensor:
    """Map four unconstrained values to [0.8,1.2] with exact arithmetic mean 1."""
    deviation = .2 * torch.tanh(raw)
    deviation = deviation - deviation.mean(dim=-1, keepdim=True)
    maximum = deviation.abs().amax(dim=-1, keepdim=True)
    scale = torch.clamp(.2 / torch.clamp(maximum, min=1e-12), max=1.)
    return 1 + deviation * scale


def periodic_multiplier(block_values: torch.Tensor, timestamps) -> torch.Tensor:
    """Raised-cosine interpolation between six-hour block centers, including midnight."""
    timestamps = pd.to_datetime(np.asarray(timestamps).reshape(-1))
    minutes = torch.tensor([x.hour * 60 + x.minute + x.second / 60 for x in timestamps],
                           dtype=block_values.dtype, device=block_values.device)
    position = torch.remainder(minutes - 180., 1440.) / 360.
    left = torch.floor(position).long() % 4
    fraction = position - torch.floor(position)
    weight = .5 - .5 * torch.cos(math.pi * fraction)
    if block_values.ndim == 1:
        right = (left + 1) % 4
        return block_values[left] * (1 - weight) + block_values[right] * weight
    if block_values.shape[0] != len(timestamps):
        raise ValueError("batched profiles must match timestamp count")
    row = torch.arange(len(timestamps), device=block_values.device); right = (left + 1) % 4
    return block_values[row, left] * (1 - weight) + block_values[row, right] * weight


def temporal_theta(base: torch.Tensor, si_profile: torch.Tensor, egp_profile: torch.Tensor,
                   timestamps) -> tuple[torch.Tensor, int]:
    si = periodic_multiplier(si_profile, timestamps)
    egp = periodic_multiplier(egp_profile, timestamps)
    theta = torch.cat((base[:, :3] * si[:, None], base[:, 3:5],
                       base[:, 5:6] * egp[:, None], base[:, 6:7]), dim=1)
    lower = torch.tensor([.0002, .00005, .001, 15., 10., .002, .001], dtype=theta.dtype, device=theta.device)
    upper = torch.tensor([.02, .005, .1, 180., 180., .05, .03], dtype=theta.dtype, device=theta.device)
    saturation = int(((theta <= lower) | (theta >= upper)).sum().item())
    return torch.clamp(theta, lower, upper), saturation


def simulate_time_varying(optimize, histories: torch.Tensor, replay_inputs: torch.Tensor,
                          future_inputs: torch.Tensor, base_theta: torch.Tensor,
                          origins, si_blocks: torch.Tensor, egp_blocks: torch.Tensor,
                          weight: float = 70., substeps: int = 5):
    """Q1-aligned replay followed by deterministic future simulation with clock-varying theta."""
    batch = len(histories); origins = pd.to_datetime(np.asarray(origins))
    if si_blocks.ndim == 1: si_blocks = si_blocks[None].expand(batch, -1)
    if egp_blocks.ndim == 1: egp_blocks = egp_blocks[None].expand(batch, -1)
    replay_start = origins - pd.Timedelta(hours=6)
    first_theta, saturation = temporal_theta(base_theta, si_blocks, egp_blocks, replay_start)
    si1, si2, si3, tmax_i = first_theta[:, 0], first_theta[:, 1], first_theta[:, 2], first_theta[:, 3]
    basal_m_u_min = replay_inputs[:, 0, 0] * 1000 / 60
    insulin = basal_m_u_min / (.138 * .12 * weight)
    x1, x2, x3 = si1 * insulin, si2 * insulin, si3 * insulin
    q1 = histories[:, 0] / 18.01559 * (.16 * weight); zero = torch.zeros_like(q1)
    state = torch.stack((q1, x1 * q1 / (.066 + x2), basal_m_u_min * tmax_i,
                         basal_m_u_min * tmax_i, insulin, x1, x2, x3, zero, zero), -1)
    for interval in range(72):
        timestamp = replay_start + pd.to_timedelta(interval * 5, unit="m")
        theta, count = temporal_theta(base_theta, si_blocks, egp_blocks, timestamp); saturation += count
        state = optimize.advance(state, theta, replay_inputs[:, interval], weight, substeps)
        observed = histories[:, interval + 1] / 18.01559 * (.16 * weight)
        state = torch.cat((observed[:, None], state[:, 1:]), -1)
    predictions = []
    for interval in range(future_inputs.shape[1]):
        timestamp = origins + pd.to_timedelta(interval * 5, unit="m")
        theta, count = temporal_theta(base_theta, si_blocks, egp_blocks, timestamp); saturation += count
        state = optimize.advance(state, theta, future_inputs[:, interval], weight, substeps)
        predictions.append(state[:, 0] / (.16 * weight) * 18.01559)
    return torch.stack(predictions, 1), state, saturation


def deterministic_offset_minutes(dataset, patient_id, origin):
    payload = f"{dataset}|{patient_id}|{pd.Timestamp(origin).isoformat()}".encode()
    choices = [180, 360, 540, 720, 900, 1080, 1260]
    return choices[int(hashlib.sha256(payload).hexdigest()[:8], 16) % len(choices)]
