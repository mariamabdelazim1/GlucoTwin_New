from __future__ import annotations

import copy
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import torch
from torch.utils.data import DataLoader, TensorDataset

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import WindowBundle, pointwise_forecast_loss, range_weight_tensor
from hard_example_mining import MiningObjective, development_scores, hardest_mask
from transition_loss import A1_MULTIPLIERS, auxiliary_loss
import hard_example_mining as module


def windows(split="development"):
    n = 15
    histories = torch.zeros((n, 289, 4))
    histories[:, :, 0] = 100
    inputs = torch.zeros((n, 24, 3))
    target = torch.tensor([69.] * 5 + [70., 180., 100., 120., 150.] + [181.] * 5)[:, None].expand(-1, 24).clone()
    records = pd.DataFrame({"split": [split] * n, "origin_glucose_mg_dl": [100.] * n,
                            "patient_id": ["p1"] * n, "recent_slope_mg_dl_min": [0.] * n})
    return WindowBundle(TensorDataset(histories, inputs, target), records, pd.DataFrame())


def objective(bundle, *, grouped=False, shape=False):
    return MiningObjective(
        bundle, torch.arange(15, dtype=torch.float32) + 1,
        {"control": "T4" if shape else "A1", "hard_multiplier": 2., "within_range": grouped},
        {"hard_fraction": 0.2, "outlier_audit_fraction": 0.2}, 5,
        {"interval_scales_mg_dl": {"15": 25., "30": 35., "60": 50.}} if shape else None,
        0.21568 if shape else None, provenance={"example": "test"},
    )


def test_stable_global_and_within_range_ranking():
    groups = np.repeat(["low", "normal", "high"], repeats=5)
    scores = np.arange(15)
    assert hardest_mask(scores, 0.2).nonzero().ravel().tolist() == [12, 13, 14]
    assert hardest_mask(scores, 0.2, groups).nonzero().ravel().tolist() == [4, 9, 14]
    assert hardest_mask(np.ones(15), 0.2).nonzero().ravel().tolist() == [0, 1, 2]
    with pytest.raises(ValueError, match="finite"):
        hardest_mask([1, np.nan], 0.2)


def test_scoring_uses_24_detached_steps_and_preserves_rng(monkeypatch):
    bundle = windows()

    class Stub(torch.nn.Module):
        def forward(self, history):
            assert not self.training and not torch.is_grad_enabled()
            return history[:, 0, :1]

    def simulate(history, inputs, theta, *args):
        assert not torch.is_grad_enabled()
        return theta + torch.arange(24, dtype=torch.float32)[None, :]

    monkeypatch.setattr(module.optimize, "simulate", simulate)
    model = Stub().train()
    before = torch.get_rng_state().clone()
    actual = development_scores(model, bundle, batch_size=4)
    predicted = 100 + torch.arange(24, dtype=torch.float32)[None, :]
    expected = (predicted - bundle.dataset.tensors[2]).abs().mean(dim=1)
    torch.testing.assert_close(actual, expected)
    assert not actual.requires_grad and model.training
    assert torch.equal(torch.get_rng_state(), before)
    with pytest.raises(ValueError, match="development"):
        development_scores(model, windows("validation"), batch_size=4)


def test_normalized_mining_preserves_base_high_weight_t4_and_prior():
    bundle = windows()
    plain, shape = objective(bundle), objective(bundle, shape=True)
    plain.start_epoch(None, 1)
    shape.start_epoch(None, 1)
    history, _, target = bundle.dataset.tensors
    origin = history[:, -1, 0]
    predicted = (target + torch.arange(24)[None, :]).clone().requires_grad_()
    theta = torch.ones((len(target), 7))
    idx = torch.arange(len(target))
    base = range_weight_tensor(target, A1_MULTIPLIERS)
    expected_weights = base * torch.where(plain.hard[:, None], 2., 1.)
    assert expected_weights[-1, 0] == 4
    expected = (expected_weights * pointwise_forecast_loss(predicted, target)).sum() / expected_weights.sum()
    total, forecast, prior = plain(predicted, target, theta, origin, idx)
    shape_total, shape_forecast, shape_prior = shape(predicted, target, theta, origin, idx)
    aux = shape.shape_coefficient * auxiliary_loss("T4", predicted, target, origin, shape.shape_settings)
    torch.testing.assert_close(expected, forecast)
    torch.testing.assert_close(shape_total - total, aux)
    torch.testing.assert_close(shape_forecast - forecast, aux)
    torch.testing.assert_close(prior, shape_prior)
    shape_total.backward()
    assert torch.isfinite(predicted.grad).all()
    audit = plain.finish_epoch()
    assert audit["hard_windows"] == 3
    assert audit["extreme_forecast_loss_share"] > audit["extreme_base_only_forecast_loss_share"]


def test_epoch_refresh_uses_previous_model_and_resume_preserves_history(monkeypatch):
    bundle = windows()
    running = objective(bundle, grouped=True)
    running.start_epoch(None, 1)
    assert running.hard.nonzero().ravel().tolist() == [4, 9, 14]
    resumed = objective(bundle, grouped=True)
    resumed.load_state_dict(copy.deepcopy(running.state_dict()))
    sentinel = object()
    calls = []

    def descending(model, development, batch_size):
        calls.append((model, development, batch_size))
        return torch.arange(15, 0, -1, dtype=torch.float32)

    monkeypatch.setattr(module, "development_scores", descending)
    resumed.start_epoch(sentinel, 2)
    assert calls == [(sentinel, bundle, 5)]
    assert resumed.hard.nonzero().ravel().tolist() == [0, 5, 10]
    assert resumed.hard_count.nonzero().ravel().tolist() == [0, 4, 5, 9, 10, 14]
    assert resumed.overlap == 0


def test_indexed_loader_preserves_original_shuffle_and_covers_each_window():
    bundle = windows()
    rows = torch.arange(len(bundle.dataset))
    opts = {"batch_size": 4, "shuffle": True}
    expected = DataLoader(TensorDataset(rows), generator=torch.Generator().manual_seed(42), **opts)
    indexed = TensorDataset(*bundle.dataset.tensors, rows)
    actual = DataLoader(indexed, generator=torch.Generator().manual_seed(42), **opts)
    expected_batches = [batch[0].tolist() for batch in expected]
    actual_batches = [batch[3].tolist() for batch in actual]
    assert actual_batches == expected_batches
    assert sorted(sum(actual_batches, [])) == rows.tolist()
