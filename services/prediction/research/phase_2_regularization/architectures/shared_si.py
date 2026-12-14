"""Five-coordinate GRU with a hard shared insulin-sensitivity multiplier."""

from __future__ import annotations

import copy
import math
import torch
from torch import nn


class SharedSI(nn.Module):
    coordinate_names = ("log_shared_si_multiplier", "log_tmax_i", "log_tmax_g", "log_egp0", "log_f01")

    def __init__(self, baseline: nn.Module, si_reference, lower, upper):
        super().__init__()
        self.register_buffer("mean", baseline.mean.detach().clone())
        self.register_buffer("scale", baseline.scale.detach().clone())
        self.register_buffer("lower", torch.as_tensor(lower, dtype=torch.float32))
        self.register_buffer("upper", torch.as_tensor(upper, dtype=torch.float32))
        self.register_buffer("si_reference", torch.as_tensor(si_reference, dtype=torch.float32))
        self.recent_raw = bool(baseline.recent_raw)
        self.gru = copy.deepcopy(baseline.gru)
        self.feature = copy.deepcopy(baseline.head[0])
        self.activation = copy.deepcopy(baseline.head[1])
        self.head = nn.Linear(64, 5)
        with torch.no_grad():
            old = baseline.head[2]
            self.head.weight[0].copy_(old.weight[:3].mean(0))
            self.head.bias[0].copy_(old.bias[:3].mean())
            self.head.weight[1:].copy_(old.weight[3:])
            self.head.bias[1:].copy_(old.bias[3:])
        lo = torch.as_tensor(lower[:3]) / self.si_reference
        hi = torch.as_tensor(upper[:3]) / self.si_reference
        multiplier_min, multiplier_max = float(lo.max()), float(hi.min())
        if not (0 < multiplier_min < multiplier_max):
            raise ValueError(f"Empty shared-SI multiplier intersection: {multiplier_min}, {multiplier_max}")
        self.register_buffer("log_multiplier_bounds", torch.tensor([math.log(multiplier_min), math.log(multiplier_max)]))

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
        log_m = self.log_multiplier_bounds[0] + torch.sigmoid(raw[:, 0]) * (self.log_multiplier_bounds[1] - self.log_multiplier_bounds[0])
        si = self.si_reference * torch.exp(log_m[:, None])
        lo, hi = torch.log(self.lower[3:]), torch.log(self.upper[3:])
        remaining = torch.exp(lo + torch.sigmoid(raw[:, 1:]) * (hi - lo))
        theta = torch.cat((si, remaining), 1)
        return theta, {"shared_log_multiplier": log_m, "residuals": torch.zeros_like(si)}

    def forward(self, history):
        return self.forward_with_aux(history)[0]
