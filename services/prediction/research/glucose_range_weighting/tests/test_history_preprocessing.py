from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest
import torch
from torch.utils.data import TensorDataset

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import WindowBundle, adapter, build_model, read_json
from history_preprocessing import HistoryEncoder, fit_extension, history_features, token_durations
from run_phase5 import PHASE5_PREPARATION


def synthetic():
    row = torch.arange(289, dtype=torch.float32)
    glucose = 95 + 30 * torch.sin(row / 6) + row / 20
    basal = 0.05 * (row % 7) + 0.4
    bolus = torch.where(row % 11 == 0, 2., 0.)
    carbs = torch.where(row % 31 == 0, 28., 0.)
    history = torch.stack((glucose, basal, bolus, carbs), dim=-1)
    return history.unsqueeze(0).repeat(2, 1, 1)


@pytest.mark.parametrize(("raw", "tokens"), [(0, 97), (12, 105), (36, 121), (288, 289)])
def test_history_partition_and_event_conservation(raw, tokens):
    history = synthetic()
    features, _ = history_features(history, raw, None)
    widths = torch.tensor(token_durations(raw))
    assert widths.shape == (tokens,) and features.shape == (2, tokens, 4)
    assert widths.sum() == 1440 and widths[-1] == 0
    assert widths.eq(5).sum() == raw
    torch.testing.assert_close(features[:, -1], history[:, -1])
    if raw:
        torch.testing.assert_close(features[:, -(raw + 1):], history[:, -(raw + 1):])
    torch.testing.assert_close((features[..., 1] * widths / 60).sum(dim=1),
                               (history[:, :-1, 1] / 12).sum(dim=1))
    torch.testing.assert_close((features[..., 2:] * widths[None, :, None] / 5).sum(dim=1),
                               history[:, :-1, 2:].sum(dim=1))
    if raw < 288:
        torch.testing.assert_close(features[:, 0], history[:, :3].mean(dim=1))


def test_p1_tokenization_matches_legacy_recent_raw():
    history = synthetic()
    legacy = adapter.ParameterGRU(torch.zeros(4), torch.ones(4), recent_raw=True).eval()
    traces = []
    with legacy.gru.register_forward_pre_hook(lambda _, args: traces.append(args[0])):
        with torch.inference_mode():
            legacy(history)
    torch.testing.assert_close(history_features(history, 12, None)[0], traces[0], rtol=0, atol=0)


def test_p4_slopes_include_boundary_and_exclude_later_rows():
    history = synthetic()
    feature, valid = history_features(history, 0, "slopes")
    origin = history[:, -1, 0]
    for column, minutes in enumerate((5, 15, 30)):
        lag = minutes // 5
        torch.testing.assert_close(feature[:, -1, 4 + column], (origin - history[:, -1 - lag, 0]) / minutes)
    assert valid[0].tolist() == [True, False, False]
    altered = history.clone()
    altered[:, 3:, 0] += 200
    torch.testing.assert_close(history_features(altered, 0, "slopes")[0][:, 0], feature[:, 0], rtol=0, atol=0)
    with pytest.raises(ValueError, match="origin row"):
        history_features(torch.cat((history, history[:, -1:]), dim=1), 0, "slopes")


def test_p5_uses_only_each_bin_and_treats_boundary_as_singleton():
    history = synthetic()
    feature, _ = history_features(history, 0, "bin_statistics")
    first = history[:, :3, 0]
    expected = torch.stack((first[:, 2] - first[:, 0], first.amin(dim=1), first.amax(dim=1),
                            first.std(dim=1, correction=0)), dim=1)
    torch.testing.assert_close(feature[:, 0, 4:], expected)
    origin = history[:, -1, 0]
    torch.testing.assert_close(feature[:, -1, 4:], torch.stack((origin * 0, origin, origin, origin * 0), dim=1))
    altered = history.clone()
    altered[:, 3:] *= 5
    torch.testing.assert_close(history_features(altered, 0, "bin_statistics")[0][:, 0], feature[:, 0], rtol=0, atol=0)


def test_normalization_ignores_missing_slopes_and_rejects_other_splits():
    histories = synthetic()
    development = WindowBundle(TensorDataset(histories), pd.DataFrame({"split": ["development", "development"]}),
                               pd.DataFrame())
    fitted = fit_extension(development, "slopes", batch_size=1)
    features, mask = history_features(histories, 0, "slopes")
    values = features[..., 4:].double()
    means = [float(values[:, mask[:, col], col].mean()) for col in range(3)]
    assert fitted["mean"] == pytest.approx(means)
    assert fitted["valid_tokens"] == [194, 192, 190]
    for split in ("validation", "testing"):
        development.records["split"] = split
        with pytest.raises(ValueError, match="development"):
            fit_extension(development, "slopes", batch_size=1)


@pytest.mark.parametrize(("name", "extra"), [("P4", "slopes"), ("P5", "bin_statistics")])
def test_expanded_weights_start_at_zero_preserve_a0_and_learn(name, extra):
    settings = read_json(PHASE5_PREPARATION)["normalization"][name]
    final = adapter.load_final_model()
    original = build_model(final).eval()
    core = build_model(final)
    saved_rng = torch.get_rng_state().clone()
    expanded = HistoryEncoder(core, 0, extra, settings).eval()
    assert torch.equal(torch.get_rng_state(), saved_rng)
    for key, weight in original.state_dict().items():
        actual = expanded.core.state_dict()[key]
        if key == "gru.weight_ih_l0":
            assert actual[:, 4:].count_nonzero() == 0
            actual = actual[:, :4]
        torch.testing.assert_close(actual, weight, rtol=0, atol=0)
    history = synthetic()
    prediction = expanded(history)
    torch.testing.assert_close(prediction, original(history), atol=1e-6, rtol=1e-5)
    prediction.sum().backward()
    assert expanded.core.gru.weight_ih_l0.grad[:, 4:].count_nonzero() > 0
