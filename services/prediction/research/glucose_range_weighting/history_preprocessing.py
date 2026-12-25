"""Research-only history tokenization and A0-compatible GRU initialization."""
from __future__ import annotations

import torch
from torch import nn

from common import build_model

COMPLETED = 288
ORIGINAL_CHANNELS = 4
SLOPE_MINUTES = (5, 15, 30)
EXTRA_NAMES = {
    "slopes": tuple(f"cgm_slope_{minutes}m_mg_dl_min" for minutes in SLOPE_MINUTES),
    "bin_statistics": ("within_bin_change_mg_dl", "within_bin_min_mg_dl",
                       "within_bin_max_mg_dl", "within_bin_sd_mg_dl"),
}


def token_durations(raw_steps: int) -> tuple[int, ...]:
    """Elapsed minutes represented by completed bins/rows, plus zero at the origin."""
    if not 0 <= raw_steps <= COMPLETED or (COMPLETED - raw_steps) % 3:
        raise ValueError("History must partition into complete 15- and five-minute tokens")
    return (15,) * ((COMPLETED - raw_steps) // 3) + (5,) * raw_steps + (0,)


def history_features(history, raw_steps: int, extra: str | None):
    """Return the four legacy channels and any causal feature extension."""
    if history.ndim != 3 or tuple(history.shape[1:]) != (COMPLETED + 1, ORIGINAL_CHANNELS):
        raise ValueError("Expected 288 completed five-minute rows and one origin row")
    token_durations(raw_steps)
    if extra is not None and raw_steps:
        raise ValueError("Feature extensions use the original 15-minute layout")
    older = COMPLETED - raw_steps
    grouped = history[:, :older].reshape(len(history), older // 3, 3, ORIGINAL_CHANNELS)
    if older:
        pooled = torch.stack((grouped[..., 0].mean(2), grouped[..., 1].mean(2),
                              grouped[..., 2].sum(2) / 3, grouped[..., 3].sum(2) / 3), dim=-1)
        features = torch.cat((pooled, history[:, older:]), dim=1)
    else:
        features = history
    if extra is None:
        return features, None

    glucose = history[..., 0]
    if extra == "slopes":
        anchor = torch.cat((torch.arange(2, COMPLETED, 3, device=history.device),
                            torch.tensor([COMPLETED], device=history.device)))
        minutes = torch.tensor(SLOPE_MINUTES, device=history.device)
        lagged = anchor[:, None] - minutes[None, :] // 5
        valid = lagged >= 0
        values = (glucose[:, anchor, None] - glucose[:, lagged.clamp_min(0)]) / minutes
    elif extra == "bin_statistics":
        bins = grouped[..., 0]
        summaries = torch.stack((bins[..., -1] - bins[..., 0], bins.amin(dim=-1),
                                 bins.amax(dim=-1), bins.std(dim=-1, correction=0)), dim=-1)
        origin = glucose[:, -1]
        zero = torch.zeros_like(origin)
        boundary = torch.stack((zero, origin, origin, zero), dim=-1)
        values = torch.cat((summaries, boundary[:, None]), dim=1)
        valid = torch.ones(values.shape[1:], dtype=torch.bool, device=history.device)
    else:
        raise ValueError(f"Unknown history extension {extra}")
    return torch.cat((features, values.masked_fill(~valid, 0)), dim=-1), valid


@torch.inference_mode()
def fit_extension(development, extra: str, batch_size: int) -> dict:
    if set(development.records.split) != {"development"} or len(development.records) != len(development.dataset):
        raise ValueError("Extension normalization requires aligned development windows")
    names = EXTRA_NAMES[extra]
    totals = torch.zeros(len(names), dtype=torch.float64)
    squared = torch.zeros_like(totals)
    counts = torch.zeros(len(names), dtype=torch.int64)
    histories = development.dataset.tensors[0]
    for history in histories.split(batch_size):
        features, valid = history_features(history, 0, extra)
        values = features[..., ORIGINAL_CHANNELS:].double()
        totals += values.sum(dim=(0, 1))
        squared += values.square().sum(dim=(0, 1))
        counts += valid.sum(dim=0) * len(history)
    mean = totals / counts
    scale = (squared / counts - mean.square()).clamp_min(0).sqrt().clamp_min(1e-6)
    if (counts == 0).any() or not torch.isfinite(mean).all() or not torch.isfinite(scale).all():
        raise ValueError("Invalid development normalization")
    return {"names": list(names), "mean": mean.tolist(), "scale": scale.tolist(),
            "valid_tokens": counts.tolist(), "development_windows": len(histories)}


class HistoryEncoder(nn.Module):
    def __init__(self, core, raw_steps, extra, normalization):
        super().__init__()
        self.core = core
        self.raw_steps = raw_steps
        self.extra = extra
        if raw_steps:
            durations = token_durations(raw_steps)
            # Preserve the baseline's 96:1 history-to-boundary readout mass.
            # The boundary weight is architectural, not additional elapsed time.
            readout_weight = torch.tensor((*durations[:-1], 15), dtype=torch.float32)
            self.register_buffer("readout_weight", readout_weight / readout_weight.sum())
        if extra is not None:
            prior = self.core.gru
            prior_state = prior.state_dict()
            # Match the A0 initialization RNG path after expanding the first input projection.
            with torch.random.fork_rng(devices=[]):
                wider = nn.GRU(ORIGINAL_CHANNELS + len(EXTRA_NAMES[extra]), prior.hidden_size,
                               num_layers=prior.num_layers, batch_first=prior.batch_first, dropout=prior.dropout)
            expanded = wider.weight_ih_l0.new_zeros(wider.weight_ih_l0.shape)
            expanded[:, :ORIGINAL_CHANNELS] = prior_state["weight_ih_l0"]
            wider.load_state_dict({**prior_state, "weight_ih_l0": expanded}, strict=True)
            self.core.gru = wider
            self.register_buffer("extra_mean", torch.tensor(normalization["mean"], dtype=torch.float32))
            self.register_buffer("extra_scale", torch.tensor(normalization["scale"], dtype=torch.float32))

    def forward(self, history):
        features, valid = history_features(history, self.raw_steps, self.extra)
        normalized = (features[..., :ORIGINAL_CHANNELS] - self.core.mean) / self.core.scale
        if self.extra is not None:
            new = (features[..., ORIGINAL_CHANNELS:] - self.extra_mean) / self.extra_scale
            normalized = torch.cat((normalized, new.masked_fill(~valid, 0)), dim=-1)
        output, _ = self.core.gru(normalized)
        average = ((output * self.readout_weight[None, :, None]).sum(dim=1)
                   if self.raw_steps else output.mean(dim=1))
        encoding = torch.cat((output[:, -1], average), dim=1)
        return torch.exp(self.core.lower + torch.sigmoid(self.core.head(encoding)) *
                         (self.core.upper - self.core.lower))


class PreprocessingFactory:
    def __init__(self, settings, normalization, signature):
        self.settings = settings
        self.normalization = normalization
        self.signature = {**signature, "settings": settings, "normalization": normalization}

    def __call__(self, final):
        return HistoryEncoder(build_model(final), self.settings["raw_completed_steps"],
                              self.settings["extra"], self.normalization)
