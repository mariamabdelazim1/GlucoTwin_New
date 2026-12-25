"""Phase 5.5 pointwise objectives on top of P3's T4 trajectory loss."""
from __future__ import annotations

import torch
from torch.nn.functional import huber_loss

from common import parameter_prior, pointwise_forecast_loss, range_masks, range_weight_tensor, weighted_forecast_loss
from transition_loss import A1_MULTIPLIERS, auxiliary_loss, include_origin


def falling_steps(target, origin, noise_floor):
    changes = include_origin(target, origin).diff(dim=1)
    return changes, changes <= -noise_floor


def falling_loss(prediction, target, origin, noise_floor, scale):
    actual, falling = falling_steps(target, origin, noise_floor)
    predicted = include_origin(prediction, origin).diff(dim=1)
    shortfall = (predicted - actual).relu() / scale
    penalty = huber_loss(shortfall, torch.zeros_like(shortfall), reduction="none", delta=1.0)
    return (penalty * falling).sum() / falling.sum().clamp_min(1)


def point_loss(prediction, target, multipliers, low_overprediction=None):
    if low_overprediction is None:
        return weighted_forecast_loss(prediction, target, multipliers)
    weights = range_weight_tensor(target, multipliers)
    overshoot = range_masks(target)["low"] & (prediction > target)
    weights = weights * torch.where(overshoot, low_overprediction, 1.0)
    return (pointwise_forecast_loss(prediction, target) * weights).sum() / weights.sum()


class RecoveryObjective:
    def __init__(self, settings, shape, shape_coefficient, falling, identity):
        self.multipliers = {**A1_MULTIPLIERS, "low": settings.get("low", 1.0),
                            "high": settings.get("high", 2.0) / 2.0}
        self.low_overprediction = settings.get("low_overprediction")
        self.shape = shape
        self.shape_coefficient = shape_coefficient
        self.falling = falling if settings.get("falling_trend") else None
        self.signature = {"run": identity, "settings": settings, "T4": shape,
                          "T4_coefficient": shape_coefficient, "falling": self.falling}

    def __call__(self, prediction, target, theta, origin):
        forecast = point_loss(prediction, target, self.multipliers, self.low_overprediction)
        forecast = forecast + self.shape_coefficient * auxiliary_loss("T4", prediction, target, origin, self.shape)
        if self.falling is not None:
            forecast = forecast + self.falling["coefficient"] * falling_loss(
                prediction, target, origin, self.falling["noise_floor_mg_dl_per_step"], self.falling["scale_mg_dl"],
            )
        prior = parameter_prior(theta)
        return forecast + prior, forecast, prior
