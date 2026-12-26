"""Causal encoder features and an optional differentiable physiology penalty."""
from __future__ import annotations

import torch
from torch import nn
from torch.nn import functional as F

from common import FEATURES, optimize, research_loss
from history_preprocessing import ORIGINAL_CHANNELS, history_features

EXTRA_NAMES = {
    "velocity": ("velocity_5m", "velocity_15m", "acceleration_5m", "acceleration_15m"),
    "iob": ("bolus_iob_u", "basal_iob_u"),
    "cob": ("cob_40m_g", "cob_80m_g"),
}
GROUPS = ((3, 4), (0, 1, 2), (5, 6))


def active_amount(events, tau, offsets):
    """Causal two-stage retention. Events are already in U or grams."""
    ratio = offsets.to(events.dtype) * 5. / tau
    weights = (1. + ratio) * torch.exp(-ratio)
    return F.conv1d(F.pad(events[:, None], (len(weights) - 1, 0)),
                    weights.flip(0)[None, None])[:, 0]


def encoder_features(history, extras):
    tokens, _ = history_features(history, 0, None)
    if not extras:
        return tokens, None
    anchor = torch.cat((torch.arange(2, optimize.HISTORY, 3, device=history.device),
                        torch.tensor([optimize.HISTORY], device=history.device)))
    channels, availability = [], []
    for extra in extras:
        if extra == "velocity":
            glucose = history[..., 0]
            for order in (1, 2):
                for lag in (1, 3):
                    current, previous = glucose[:, anchor], glucose[:, (anchor - lag).clamp_min(0)]
                    if order == 1:
                        value = (current - previous) / (5. * lag)
                    else:
                        earliest = glucose[:, (anchor - 2*lag).clamp_min(0)]
                        value = (current - 2.*previous + earliest) / (5. * lag)**2
                    valid = anchor >= lag * order
                    channels.append(value.masked_fill(~valid, 0.))
                    availability.append(valid)
            continue
        offsets = torch.arange(73, device=history.device)
        if extra == "iob":
            # Only basal intervals already completed count toward basal IOB.
            basal = F.pad(history[:, :-1, 1] / 12., (1, 0))
            streams = (active_amount(history[..., 2], 55., offsets), active_amount(basal, 55., offsets))
        elif extra == "cob":
            streams = tuple(active_amount(history[..., 3], tau, offsets) for tau in (40., 80.))
        else:
            raise ValueError(f"Unknown historical feature group {extra}")
        channels.extend(stream[:, anchor] for stream in streams)
        availability.extend(torch.ones_like(anchor, dtype=torch.bool) for _ in streams)
    return torch.cat((tokens, torch.stack(channels, -1)), -1), torch.stack(availability, -1)


@torch.inference_mode()
def fit_normalization(frame, windows, extras):
    if set(frame.split) != {"development"} or set(windows.records.split) != {"development"}:
        raise ValueError("Fold normalization is restricted to development patients")
    if set(frame.patient_id) != set(windows.records.patient_id):
        raise ValueError("Normalization frame and windows differ in patient coverage")
    values = frame.loc[frame.source_minute_count.eq(5), FEATURES].to_numpy("float64")
    result = {"mean": values.mean(axis=0).tolist(), "scale": values.std(axis=0).clip(1e-6).tolist(),
              "fit_patients": sorted(frame.patient_id.unique())}
    if not extras:
        return result
    n = sum(len(EXTRA_NAMES[name]) for name in extras)
    total = torch.zeros(n, dtype=torch.float64)
    squared = torch.zeros_like(total)
    counts = torch.zeros_like(total)
    for batch in windows.dataset.tensors[0].split(512):
        tokens, valid = encoder_features(batch, extras)
        features = tokens[..., ORIGINAL_CHANNELS:].double()
        total += features.sum(dim=(0, 1))
        squared += features.square().sum(dim=(0, 1))
        counts += valid.sum(dim=0) * len(batch)
    mean = total / counts
    scale = (squared / counts - mean.square()).clamp_min(0.).sqrt().clamp_min(1e-6)
    if not torch.isfinite(mean).all() or not torch.isfinite(scale).all():
        raise ValueError("Invalid fold feature normalization")
    result.update(extra_mean=mean.tolist(), extra_scale=scale.tolist(), extra_valid_count=counts.int().tolist())
    return result


class GroupHeads(nn.Module):
    def __init__(self, original):
        super().__init__()
        n = original[0].in_features
        self.heads = nn.ModuleList(nn.Sequential(nn.Linear(n, width), nn.SiLU(), nn.Linear(width, len(group)))
                                   for width, group in zip((18, 28, 18), GROUPS, strict=True))
        original_bias = original[-1].bias.detach()
        for network, group in zip(self.heads, GROUPS, strict=True):
            nn.init.zeros_(network[-1].weight)
            with torch.no_grad():
                network[-1].bias.copy_(original_bias[list(group)])
        self.order = (2, 3, 4, 0, 1, 5, 6)

    def forward(self, encoding):
        return torch.cat([head(encoding) for head in self.heads], dim=-1)[:, self.order]


class FeatureEncoder(nn.Module):
    def __init__(self, core, extras, normalization):
        super().__init__()
        self.core = core
        self.extras = tuple(extras)
        self.register_buffer("extra_mean", torch.tensor(normalization["extra_mean"], dtype=torch.float32))
        self.register_buffer("extra_scale", torch.tensor(normalization["extra_scale"], dtype=torch.float32))
        prior = self.core.gru
        with torch.random.fork_rng(devices=[]):
            expanded = nn.GRU(ORIGINAL_CHANNELS + len(self.extra_mean), prior.hidden_size,
                              num_layers=prior.num_layers, batch_first=True, dropout=prior.dropout)
        weight = torch.zeros_like(expanded.weight_ih_l0)
        weight[:, :ORIGINAL_CHANNELS] = prior.weight_ih_l0.detach()
        expanded.load_state_dict({**prior.state_dict(), "weight_ih_l0": weight})
        self.core.gru = expanded

    def forward(self, history):
        tokens, valid = encoder_features(history, self.extras)
        original = (tokens[..., :ORIGINAL_CHANNELS] - self.core.mean) / self.core.scale
        extra = ((tokens[..., ORIGINAL_CHANNELS:] - self.extra_mean) / self.extra_scale).masked_fill(~valid, 0.)
        hidden, _ = self.core.gru(torch.cat((original, extra), dim=-1))
        estimate = self.core.head(torch.cat((hidden[:, -1], hidden.mean(1)), dim=-1))
        return torch.exp(self.core.lower + torch.sigmoid(estimate) * (self.core.upper - self.core.lower))


class ParameterFactory:
    def __init__(self, recipe, normalization, identity):
        self.recipe = recipe
        self.normalization = normalization
        self.signature = {**identity, "recipe": recipe, "normalization": normalization,
                          "initialization": "cold_start_nominal_physiology"}

    def __call__(self, _final):
        model = optimize.ParameterGRU(self.normalization["mean"], self.normalization["scale"])
        if self.recipe["grouped_heads"]:
            with torch.random.fork_rng(devices=[]):
                model.head = GroupHeads(model.head)
        if self.recipe["extras"]:
            return FeatureEncoder(model, self.recipe["extras"], self.normalization)
        return model


def physiological_penalty(x3, prediction, egp_weight, glucose_weight):
    # EGP/EGP_basal = 1 - X3. Normalizing by EGP_basal prevents lowering egp0
    # from hiding a negative fraction. Use the full replay and forecast trace.
    egp = torch.relu(x3 - 1.).square().mean()
    glucose = (torch.relu(1. - prediction) / 50.).square().mean()
    return egp_weight * egp + glucose_weight * glucose


class PhysiologyObjective:
    """Capture differentiable states from the original integrator inside one research run."""

    def __init__(self, advance, multipliers, settings):
        self.advance = advance
        self.multipliers = multipliers
        self.signature = settings
        self.boundaries = []

    def record(self, *args, **kwargs):
        state = self.advance(*args, **kwargs)
        self.boundaries.append(state[:, 7])
        return state

    def __call__(self, prediction, target, theta, _origin_glucose):
        if len(self.boundaries) != 72 + optimize.HORIZON:
            raise ValueError("The physiology loss requires exactly one original simulator trace")
        trace = torch.stack(self.boundaries, dim=1)
        self.boundaries.clear()
        total, point, prior = research_loss(prediction, target, theta, self.multipliers)
        penalty = physiological_penalty(trace, prediction, self.signature["negative_egp_weight"],
                                        self.signature["nonpositive_glucose_weight"])
        return total + penalty, point, prior
