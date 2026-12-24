"""Development-window scoring, fixed per-epoch weights, and mining audits."""
from __future__ import annotations

import math

import numpy as np
import torch

from common import HORIZON_INDEX, RANGES, parameter_prior, pointwise_forecast_loss, range_labels, range_weight_tensor
from transition_loss import A1_MULTIPLIERS, auxiliary_loss
import optimize


def require_development(windows):
    if set(windows.records.split) != {"development"} or len(windows.records) != len(windows.dataset):
        raise ValueError("Hard-example mining requires aligned development windows")


@torch.inference_mode()
def development_scores(model, windows, batch_size):
    """Full known-input scan with no shuffle, gradients, or training RNG draws."""
    require_development(windows)
    was_training = model.training
    model.eval()
    try:
        history, inputs, target = windows.dataset.tensors
        chunks = []
        for start in range(0, len(windows.dataset), batch_size):
            window = slice(start, start + batch_size)
            theta = model(history[window])
            prediction = optimize.simulate(history[window], inputs[window], theta, 70.0, 5)
            chunks.append((prediction - target[window]).abs().mean(dim=1).cpu())
        scores = torch.cat(chunks)
        if not torch.isfinite(scores).all():
            raise ValueError("Development difficulty scores contain nonfinite values")
        return scores
    finally:
        model.train(was_training)


def hardest_mask(scores, fraction, groups=None):
    scores = np.asarray(scores)
    if scores.ndim != 1 or not np.isfinite(scores).all() or not 0 < fraction <= 1:
        raise ValueError("Difficulty selection requires finite scores and a valid fraction")
    if groups is not None:
        groups = np.asarray(groups)
        if groups.shape != scores.shape or not set(groups).issubset(RANGES):
            raise ValueError("Difficulty strata must be aligned low, normal, or high labels")
    strata = [np.arange(len(scores))] if groups is None else [np.flatnonzero(groups == name) for name in RANGES]
    mask = np.zeros(len(scores), dtype=bool)
    for indexes in strata:
        order = np.argsort(-scores[indexes], kind="stable")
        mask[indexes[order[:math.floor(fraction * len(indexes))]]] = True
    return torch.from_numpy(mask)


class MiningObjective:
    def __init__(self, development, initial_scores, settings, phase4_settings, batch_size, shape_settings=None,
                 shape_coefficient=None, *, provenance):
        require_development(development)
        self.development = development
        self.initial_scores = initial_scores
        self.settings = settings
        self.hard_fraction = phase4_settings["hard_fraction"]
        self.outlier_fraction = phase4_settings["outlier_audit_fraction"]
        self.batch_size = batch_size
        self.shape_settings = shape_settings
        self.shape_coefficient = shape_coefficient
        self.signature = {**provenance, **settings, "shape_coefficient": shape_coefficient}
        target = development.dataset.tensors[2][:, HORIZON_INDEX[60]].numpy()
        self.ranges = range_labels(target)
        self.epochs = 0
        self.hard_count = torch.zeros(len(target), dtype=torch.int16)
        self.extreme_count = torch.zeros_like(self.hard_count)
        self.hard = torch.zeros(len(target), dtype=torch.bool)

    def state_dict(self):
        return {"epochs": self.epochs, "hard_count": self.hard_count,
                "extreme_count": self.extreme_count, "previous_hard": self.hard}

    def load_state_dict(self, state):
        self.epochs = state["epochs"]
        self.hard_count = state["hard_count"]
        self.extreme_count = state["extreme_count"]
        self.hard = state["previous_hard"]

    def start_epoch(self, model, epoch):
        if epoch != self.epochs + 1:
            raise ValueError("Mining audit and training checkpoint epochs disagree")
        self.scores = self.initial_scores if epoch == 1 else development_scores(model, self.development, self.batch_size)
        self.seen = torch.zeros_like(self.hard)
        previous = self.hard
        strata = self.ranges if self.settings["within_range"] else None
        self.hard = hardest_mask(self.scores, self.hard_fraction, strata)
        self.extreme = hardest_mask(self.scores, self.outlier_fraction)
        self.overlap = float((self.hard & previous).sum() / self.hard.sum()) if self.epochs else None
        self.epochs = epoch
        self.hard_count += self.hard
        self.extreme_count += self.extreme
        self.mass = np.zeros(5, dtype=np.float64)

    def __call__(self, prediction, target, theta, origin, indexes):
        if self.seen[indexes].any() or indexes.unique().numel() != indexes.numel():
            raise AssertionError("Mining loader repeated development windows within an epoch")
        self.seen[indexes] = True
        base = range_weight_tensor(target, A1_MULTIPLIERS)
        mine = torch.where(self.hard[indexes, None], self.settings["hard_multiplier"], 1.0)
        combined_weights = base * mine
        pointwise = pointwise_forecast_loss(prediction, target)
        weighted_points = combined_weights * pointwise
        forecast = weighted_points.sum() / combined_weights.sum()
        with torch.no_grad():
            # Match the per-example aggregation used by the existing epoch loss log.
            n = len(indexes)
            extreme = self.extreme[indexes]
            unweighted = base * pointwise
            self.mass += [
                float(forecast.detach()) * n,
                float(weighted_points[self.hard[indexes]].sum() / combined_weights.sum()) * n,
                float(weighted_points[extreme].sum() / combined_weights.sum()) * n,
                float(unweighted.sum() / base.sum()) * n,
                float(unweighted[extreme].sum() / base.sum()) * n,
            ]
        if self.shape_coefficient is not None:
            forecast = forecast + self.shape_coefficient * auxiliary_loss(
                "T4", prediction, target, origin, self.shape_settings,
            )
        prior = parameter_prior(theta)
        return forecast + prior, forecast, prior

    def finish_epoch(self):
        if not self.seen.all():
            raise AssertionError("Mining loader omitted development windows")
        scores = self.scores.numpy()
        hard = self.hard.numpy()
        extreme = self.extreme.numpy()
        return {
            "windows": len(scores), "hard_windows": int(hard.sum()), "extreme_windows": int(extreme.sum()),
            "hard_fraction": float(hard.mean()), "previous_hard_overlap": self.overlap,
            "score_median": float(np.median(scores)), "score_p99": float(np.quantile(scores, 0.99)),
            "score_max": float(scores.max()), "hard_score_mean": float(scores[hard].mean()),
            "hard_forecast_loss_share": float(self.mass[1] / self.mass[0]),
            "extreme_forecast_loss_share": float(self.mass[2] / self.mass[0]),
            "extreme_base_only_forecast_loss_share": float(self.mass[4] / self.mass[3]),
            "extreme_windows_promoted": int((extreme & hard).sum()),
            **{f"{name}_promoted": int((hard & (self.ranges == name)).sum()) for name in RANGES},
        }

    def persistence(self):
        records = self.development.records
        target = self.development.dataset.tensors[2][:, HORIZON_INDEX[60]].numpy()
        target_slope = (target - records.origin_glucose_mg_dl.to_numpy()) / 60
        origin_ranges = range_labels(records.origin_glucose_mg_dl.to_numpy())
        transition = np.char.add(np.char.add(origin_ranges, "_to_"), self.ranges)
        recent = records.recent_slope_mg_dl_min.to_numpy()
        def slope_group(slope):
            return np.where(slope > 1, "rise", np.where(slope <= -1, "fall", "other"))

        groups = {"all": np.repeat("all", len(records)), "range": self.ranges,
                  "patient": records.patient_id.to_numpy(), "transition_60m": transition,
                  "recent_15m_slope": slope_group(recent), "actual_60m_slope": slope_group(target_slope)}
        rows = []
        counts, extremes = self.hard_count.numpy(), self.extreme_count.numpy()
        repeated = counts >= math.ceil(self.epochs / 2)
        for dimension, labels in groups.items():
            for label in np.unique(labels):
                subset = labels == label
                windows = int(subset.sum())
                repeated_count = int((subset & repeated).sum())
                rows.append({
                    "dimension": dimension, "cohort": str(label), "windows": windows, "epochs": self.epochs,
                    "never_promoted": int((subset & (counts == 0)).sum()),
                    "repeated_promoted": repeated_count, "repeated_rate": repeated_count / windows,
                    "always_promoted": int((subset & (counts == self.epochs)).sum()),
                    "promotion_rate": int(counts[subset].sum()) / (windows * self.epochs),
                    "repeated_extreme": int((subset & (extremes >= math.ceil(self.epochs / 2))).sum()),
                })
        return rows
