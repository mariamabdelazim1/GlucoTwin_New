"""Horizon-specific endpoint selection and convex, continuous forecast blending."""
from __future__ import annotations

import numpy as np

from horizon_correction import MINUTES

ANCHORS = (0, 30, 60, 120)
SOURCES = ("S3", "C4", "A0")


def transition_fraction(position, kind):
    x = np.clip(position, 0., 1.)
    if kind == "linear":
        return x
    if kind == "cubic":
        return x*x*(3. - 2.*x)
    if kind == "quintic":
        return x**3*(10. - 15.*x + 6.*x*x)
    if kind == "cosine":
        return (1. - np.cos(np.pi*x)) / 2.
    raise ValueError(f"Unsupported interpolation: {kind}")


def weights(kind, minutes=MINUTES):
    """S3 through 30m, C4 at 60m, A0 at 120m, in the convex hull."""
    t = np.asarray(minutes, dtype=float)
    if not np.isfinite(t).all() or ((t < 0.) | (t > 120.)).any():
        raise ValueError("Horizon outside the locked 0–120-minute forecast")
    first = transition_fraction((t-30.)/30., kind)
    second = transition_fraction((t-60.)/60., kind)
    return np.stack((1. - first, first - second, second), axis=-1)


def combine(origin, sources, kind):
    """Return all 24 points. H1 uses direct endpoint selection and linear interpolation."""
    shape = (len(origin), len(MINUTES))
    data = np.stack([sources[name] for name in SOURCES], axis=-1).astype(float)
    if data.shape != (*shape, 3) or not np.isfinite(data).all() or (data <= 0.).any():
        raise ValueError("Expected positive finite, matched 24-point frozen trajectories")
    if kind == "endpoints":
        anchors = np.column_stack((origin, data[:, 5, 0], data[:, 11, 1], data[:, 23, 2]))
        output = np.empty(shape)
        for index, (left, right) in enumerate(zip(ANCHORS, ANCHORS[1:])):
            take = (MINUTES > left) & (MINUTES <= right)
            fraction = (MINUTES[take] - left) / (right - left)
            output[:, take] = anchors[:, index:index+1] * (1. - fraction) + anchors[:, index+1:index+2] * fraction
    else:
        mix = weights(kind)
        if not np.allclose(mix.sum(axis=-1), 1., atol=1e-12, rtol=0.) or (mix < -1e-12).any():
            raise AssertionError("Blend left the convex hull")
        output = (data * mix[None, :, :]).sum(axis=-1)
        if ((output < data.min(axis=-1)-1e-9) | (output > data.max(axis=-1)+1e-9)).any():
            raise AssertionError("Blended glucose overshot the frozen paths")
    for idx, source in ((5, 0), (11, 1), (23, 2)):
        np.testing.assert_array_equal(output[:, idx], data[:, idx, source])
    if not np.isfinite(output).all() or (output <= 0.).any():
        raise ValueError("Nonphysical glucose value")
    return output


def smoothness(origin, path, target, sources, jump_limit):
    """Discrete smoothness and seam checks; glucose predictions alone do not establish physiology."""
    def with_origin(values):
        return np.column_stack((origin, values)).astype(float)

    trajectory = with_origin(path)
    velocity = np.diff(trajectory, axis=1) / 5.
    acceleration = np.diff(velocity, axis=1) / 5.
    actual = with_origin(target)
    actual_velocity = np.diff(actual, axis=1) / 5.
    actual_acceleration = np.diff(actual_velocity, axis=1) / 5.
    parent = np.stack([with_origin(sources[name]) for name in SOURCES], axis=-1)
    rate_envelope = np.max(np.abs(np.diff(parent, axis=1) / 5.), axis=-1)
    level_low, level_high = parent.min(axis=-1), parent.max(axis=-1)
    outside = (trajectory < level_low - 1e-8) | (trajectory > level_high + 1e-8)
    max_step = np.abs(velocity).max(axis=1)
    # A diagnostic threshold fitted from development observed increments.
    return {
        "windows": len(path), "velocity_mae_mg_dl_min": np.abs(velocity-actual_velocity).mean(),
        "acceleration_mae_mg_dl_min2": np.abs(acceleration-actual_acceleration).mean(),
        "mean_abs_velocity_mg_dl_min": np.abs(velocity).mean(),
        "mean_abs_acceleration_mg_dl_min2": np.abs(acceleration).mean(),
        "p99_max_step_mg_dl": np.quantile(max_step, .99)*5.,
        "max_step_mg_dl": max_step.max()*5.,
        "large_step_windows": int((max_step*5. > jump_limit).sum()),
        "velocity_exceeds_parent_rate_windows": int((np.abs(velocity)>rate_envelope+1e-8).any(axis=1).sum()),
        "outside_parent_envelope_windows": int(outside.any(axis=1).sum()),
        "outside_parent_envelope_fraction": outside[:,1:].mean(),
        "seam30_mean_abs_acceleration": np.abs(acceleration[:,5]).mean(),
        "seam60_mean_abs_acceleration": np.abs(acceleration[:,11]).mean(),
        "nonfinite_or_nonpositive_windows": int((~np.isfinite(path) | (path<=0.)).any(axis=1).sum()),
    }
