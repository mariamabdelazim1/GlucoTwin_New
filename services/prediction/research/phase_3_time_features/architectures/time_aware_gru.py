"""Matched four-feature and cyclical-time seven-output GRU architectures."""
from __future__ import annotations
import copy
import torch
from torch import nn


class OriginalFourFeature(nn.Module):
    input_features = ("cgm_mg_dl", "basal_rate_u_per_hour", "bolus_u", "carbs_g")

    def __init__(self, native: nn.Module):
        super().__init__(); self.native = native

    def forward(self, history: torch.Tensor, clock: torch.Tensor | None = None) -> torch.Tensor:
        return self.native(history)


class TimeAwareGRU(nn.Module):
    input_features = ("cgm_mg_dl", "basal_rate_u_per_hour", "bolus_u", "carbs_g", "time_sin", "time_cos")

    def __init__(self, baseline: nn.Module):
        super().__init__()
        self.recent_raw = bool(baseline.recent_raw)
        self.register_buffer("mean", baseline.mean.detach().clone())
        self.register_buffer("scale", baseline.scale.detach().clone())
        self.register_buffer("lower", baseline.lower.detach().clone())
        self.register_buffer("upper", baseline.upper.detach().clone())
        self.gru = nn.GRU(6, 64, num_layers=2, batch_first=True, dropout=.1)
        with torch.no_grad():
            self.gru.weight_ih_l0.zero_()
            self.gru.weight_ih_l0[:, :4].copy_(baseline.gru.weight_ih_l0)
            for name in ["weight_hh_l0", "bias_ih_l0", "bias_hh_l0", "weight_ih_l1", "weight_hh_l1", "bias_ih_l1", "bias_hh_l1"]:
                getattr(self.gru, name).copy_(getattr(baseline.gru, name))
        self.head = copy.deepcopy(baseline.head)

    def forward(self, history: torch.Tensor, clock: torch.Tensor) -> torch.Tensor:
        if tuple(clock.shape[1:]) != (97, 2):
            raise ValueError(f"Clock must have shape (batch,97,2); got {tuple(clock.shape)}")
        raw_steps = 12 if self.recent_raw else 0
        older = history[:, :-1-raw_steps] if raw_steps else history[:, :-1]
        past = older.reshape(len(history), older.shape[1] // 3, 3, 4)
        pooled = torch.stack((past[:, :, :, 0].mean(2), past[:, :, :, 1].mean(2), past[:, :, :, 2].sum(2)/3, past[:, :, :, 3].sum(2)/3), -1)
        original = torch.cat((pooled, history[:, -(raw_steps+1):]), 1)
        features = torch.cat(((original-self.mean)/self.scale, clock), -1)
        output, _ = self.gru(features)
        encoding = torch.cat((output[:, -1], output.mean(1)), 1)
        return torch.exp(self.lower + torch.sigmoid(self.head(encoding))*(self.upper-self.lower))

    @property
    def clock_input_weights(self) -> torch.Tensor:
        return self.gru.weight_ih_l0[:, 4:6]
