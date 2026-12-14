"""Matched seven-output experimental control."""

from __future__ import annotations

import torch
from torch import nn


class OriginalControl(nn.Module):
    """The native ParameterGRU with an auxiliary-output training interface."""

    coordinate_names = ("log_si1", "log_si2", "log_si3", "log_tmax_i", "log_tmax_g", "log_egp0", "log_f01")

    def __init__(self, native_model: nn.Module):
        super().__init__()
        self.native = native_model

    def forward(self, history: torch.Tensor) -> torch.Tensor:
        return self.native(history)

    def forward_with_aux(self, history: torch.Tensor):
        theta = self(history)
        return theta, {"residuals": torch.zeros_like(theta[:, :3]), "shared_log_multiplier": torch.zeros_like(theta[:, 0])}
