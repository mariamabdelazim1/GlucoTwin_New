"""Independent Phase 3 losses attached only to the research training loop."""
from __future__ import annotations

import torch
from torch.nn.functional import huber_loss, relu

from common import parameter_prior, pointwise_forecast_loss, range_masks, range_weight_tensor, weighted_forecast_loss

A1_MULTIPLIERS = {"low": 1.0, "normal": 1.0, "high": 1.0}


def include_origin(values, origin):
    return torch.cat((origin[:, None], values), dim=1)


def transition_mask(target, origin):
    return range_masks(origin)["normal"][:, None] & ~range_masks(target)["normal"]


def auxiliary_loss(name, prediction, target, origin, settings):
    predicted_path = include_origin(prediction, origin)
    actual_path = include_origin(target, origin)
    if name == "T4":
        terms = []
        for minutes, scale in settings["interval_scales_mg_dl"].items():
            lag = int(minutes) // 5
            predicted_change = predicted_path[:, lag:] - predicted_path[:, :-lag]
            actual_change = actual_path[:, lag:] - actual_path[:, :-lag]
            terms.append(huber_loss(predicted_change / scale, actual_change / scale, delta=1.0))
        return torch.stack(terms).mean()

    predicted_change = predicted_path.diff(dim=1)
    actual_change = actual_path.diff(dim=1)
    scale = settings["step_scale_mg_dl"]
    if name == "T2":
        return huber_loss(predicted_change / scale, actual_change / scale, delta=1.0)
    if name == "T3":
        mask = actual_change.abs() >= settings["noise_floor_mg_dl"]
        opposite_motion = relu(-actual_change.sign() * predicted_change / scale)
        return (0.5 * opposite_motion.square() * mask).sum() / mask.sum().clamp_min(1)
    raise ValueError(f"Unknown auxiliary objective {name}")


class TransitionObjective:
    def __init__(self, name, settings, coefficient, configuration_sha256):
        self.name = name
        self.settings = settings
        self.coefficient = coefficient
        self.signature = {"name": name, "settings": settings, "coefficient": coefficient,
                          "configuration_sha256": configuration_sha256}

    def __call__(self, prediction, target, theta, origin):
        if self.name == "T1":
            weights = range_weight_tensor(target, A1_MULTIPLIERS)
            weights = weights * torch.where(transition_mask(target, origin), self.settings["multiplier"], 1.0)
            forecast = (pointwise_forecast_loss(prediction, target) * weights).sum() / weights.sum()
        else:
            forecast = weighted_forecast_loss(prediction, target, A1_MULTIPLIERS)
            forecast = forecast + self.coefficient * auxiliary_loss(
                self.name, prediction, target, origin, self.settings,
            )
        prior = parameter_prior(theta)
        return forecast + prior, forecast, prior
