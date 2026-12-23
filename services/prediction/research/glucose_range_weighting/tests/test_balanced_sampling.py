from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import torch
from torch.utils.data import TensorDataset

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from balanced_sampling import BalancedBatchSampler, allocate_batch
from common import WindowBundle, effective_weights, read_json, CONFIG_PATH
from phase2_reporting import ENDPOINT_MEASURES, aggregate_across_seeds, paired_comparison


def windows(split="development"):
    sixty = torch.tensor([69.0] * 7 + [70.0, 180.0, 120.0] * 25 + [181.0] * 7)
    targets = torch.full((len(sixty), 24), 120.0)
    targets[:, 11] = sixty
    return WindowBundle(TensorDataset(torch.zeros(len(sixty)), torch.zeros(len(sixty)), targets),
                        pd.DataFrame({"split": [split] * len(sixty)}), pd.DataFrame())


@pytest.mark.parametrize("mix", [(15, 70, 15), (20, 60, 20)])
def test_exact_quotas_and_original_update_budget(mix):
    development = windows()
    sampler = BalancedBatchSampler(development, 20, mix, seed=42)
    batches = list(sampler)
    assert len(batches) == len(sampler) == 5
    assert sum(map(len, batches)) == len(development.dataset)
    assert len(batches[-1]) == 9
    for batch in batches:
        targets = development.dataset.tensors[2][batch, 11]
        actual = ((targets < 70).sum(), ((targets >= 70) & (targets <= 180)).sum(), (targets > 180).sum())
        assert tuple(map(int, actual)) == allocate_batch(len(batch), mix)
    assert sum(sampler.epoch_counts) == len(development.dataset)
    assert len(sampler.pools[1]) == 75


def test_sampler_reproducible_at_resume_epoch():
    first = BalancedBatchSampler(windows(), 20, (20, 60, 20), seed=123)
    resumed = BalancedBatchSampler(windows(), 20, (20, 60, 20), seed=123)
    alternate = BalancedBatchSampler(windows(), 20, (20, 60, 20), seed=2026)
    initial = list(first)
    for sampler in (first, resumed, alternate):
        sampler.set_epoch(5)
    fifth = list(first)
    assert initial != fifth
    assert fifth == list(resumed)
    assert fifth != list(alternate)


@pytest.mark.parametrize("split", ["validation", "testing"])
def test_rejects_non_development_windows(split):
    with pytest.raises(ValueError, match="requires development"):
        BalancedBatchSampler(windows(split), 20, (15, 70, 15), seed=42)


def test_control_and_w1_effective_weights():
    original = read_json(CONFIG_PATH)["experiments"]
    assert effective_weights(original["A1"]) == {"low": 1.0, "normal": 1.0, "high": 2.0}
    assert effective_weights(original["W1"]) == {"low": 1.25, "normal": 1.0, "high": 3.0}


def test_deltas_match_seed_and_correct_loss_control():
    values = {"A1": 0, "W1": 1, "S1": 2, "S2": 3, "W1+S1": 2, "W1+S2": 3}
    rows = [{"experiment": name, "horizon_min": 60, "seed": seed, "scenario": "known_inputs",
             **dict.fromkeys(ENDPOINT_MEASURES, 10 * seed + value)}
            for seed in (42, 123, 2026) for name, value in values.items()]
    output = paired_comparison(pd.DataFrame(rows).sample(frac=1, random_state=42))
    means = aggregate_across_seeds(output, ["experiment", "reference"], ["mae"]).set_index("experiment")
    assert means.loc["S1", "reference"] == "A1"
    assert means.loc["W1+S1", "reference"] == "W1"
    assert means.loc["S1", "mae_mean"] == 2.0
    assert means.loc["W1+S1", "mae_mean"] == 1.0
    assert means.loc["W1+S1", "mae_std"] == 0.0
    assert np.all(means.seed_count == 3)
