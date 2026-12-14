"""Population and weak-information-direction penalties in log-parameter space."""

from __future__ import annotations

import torch


def population_penalty(theta: torch.Tensor, log_center: torch.Tensor, log_scale: torch.Tensor) -> torch.Tensor:
    z = (torch.log(theta) - log_center) / log_scale.clamp_min(0.05)
    return z.square().mean()


def weak_direction_penalty(theta: torch.Tensor, log_reference: torch.Tensor, matrix: torch.Tensor) -> torch.Tensor:
    delta = torch.log(theta) - log_reference
    return torch.einsum("bi,ij,bj->b", delta, matrix, delta).mean()
