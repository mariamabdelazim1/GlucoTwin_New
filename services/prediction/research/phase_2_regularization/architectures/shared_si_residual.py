"""Seven-coordinate shared-SI model with two orthogonal zero-sum contrasts."""

from __future__ import annotations

import copy
import math
import torch
from torch import nn


class SharedSIResidual(nn.Module):
    coordinate_names = ("shared_log_si", "si_contrast_1", "si_contrast_2", "log_tmax_i", "log_tmax_g", "log_egp0", "log_f01")

    def __init__(self, baseline: nn.Module, si_reference, lower, upper, residual_limit: float = 0.5):
        super().__init__()
        self.register_buffer("mean", baseline.mean.detach().clone())
        self.register_buffer("scale", baseline.scale.detach().clone())
        self.register_buffer("lower", torch.as_tensor(lower, dtype=torch.float32))
        self.register_buffer("upper", torch.as_tensor(upper, dtype=torch.float32))
        self.register_buffer("si_reference", torch.as_tensor(si_reference, dtype=torch.float32))
        basis = torch.tensor([[1 / math.sqrt(2), 1 / math.sqrt(6)], [-1 / math.sqrt(2), 1 / math.sqrt(6)], [0., -2 / math.sqrt(6)]])
        self.register_buffer("contrast_basis", basis)
        self.residual_limit = float(residual_limit)
        self.recent_raw = bool(baseline.recent_raw)
        self.gru = copy.deepcopy(baseline.gru)
        self.feature = copy.deepcopy(baseline.head[0])
        self.activation = copy.deepcopy(baseline.head[1])
        self.head = nn.Linear(64, 7)
        with torch.no_grad():
            old = baseline.head[2]
            self.head.weight.zero_(); self.head.bias.zero_()
            self.head.weight[0].copy_(old.weight[:3].mean(0)); self.head.bias[0].copy_(old.bias[:3].mean())
            self.head.weight[3:].copy_(old.weight[3:]); self.head.bias[3:].copy_(old.bias[3:])

    def _encoding(self, history):
        raw_steps = 12 if self.recent_raw else 0
        older = history[:, :-1-raw_steps] if raw_steps else history[:, :-1]
        past = older.reshape(len(history), older.shape[1] // 3, 3, 4)
        pooled = torch.stack((past[:, :, :, 0].mean(2), past[:, :, :, 1].mean(2), past[:, :, :, 2].sum(2) / 3,
                              past[:, :, :, 3].sum(2) / 3), -1)
        features = torch.cat((pooled, history[:, -(raw_steps + 1):]), 1)
        output, _ = self.gru((features - self.mean) / self.scale)
        return torch.cat((output[:, -1], output.mean(1)), 1)

    def forward_with_aux(self, history):
        raw = self.head(self.activation(self.feature(self._encoding(history))))
        contrast = torch.tanh(raw[:, 1:3]) * self.residual_limit
        residuals = contrast @ self.contrast_basis.T
        log_ref = torch.log(self.si_reference)
        feasible_low = torch.max(torch.log(self.lower[:3]) - log_ref - residuals, dim=1).values
        feasible_high = torch.min(torch.log(self.upper[:3]) - log_ref - residuals, dim=1).values
        if torch.any(feasible_low >= feasible_high):
            raise RuntimeError("Residual parameterization produced an empty feasible shared interval")
        shared = feasible_low + torch.sigmoid(raw[:, 0]) * (feasible_high - feasible_low)
        si = torch.exp(log_ref + shared[:, None] + residuals)
        lo, hi = torch.log(self.lower[3:]), torch.log(self.upper[3:])
        remaining = torch.exp(lo + torch.sigmoid(raw[:, 3:]) * (hi - lo))
        theta = torch.cat((si, remaining), 1)
        return theta, {"shared_log_multiplier": shared, "residuals": residuals, "contrasts": contrast}

    def forward(self, history):
        return self.forward_with_aux(history)[0]
