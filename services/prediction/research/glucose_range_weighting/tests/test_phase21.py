"""Pretrained initialization and immutable horizon endpoint checks."""
from types import SimpleNamespace
from pathlib import Path
import sys

import numpy as np
import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import optimize
from evaluate_phase21 import h2_path, h2_validity
from train_phase21 import PretrainedFactory, initial_parity


@pytest.mark.parametrize("extras", [(), ("iob",), ("cob",), ("iob", "cob")])
def test_initialization_preserves_learned_a0_predictions_and_weights(extras):
    model = optimize.ParameterGRU(torch.tensor([120., 1., .05, .3]), torch.ones(4))
    with torch.no_grad():
        model.head[-1].weight.normal_(std=.07)
    snapshot = {name: value.clone() for name, value in model.state_dict().items()}
    final = SimpleNamespace(checkpoint={"state_dict": snapshot, "config": {"recent_raw": False}})
    inputs = torch.rand(4, 289, 4)
    inputs[..., 0] = 100. + 70. * inputs[..., 0]
    normalization = {"extra_mean": [1.] * (2 * len(extras)), "extra_scale": [2.] * (2 * len(extras))}
    factory = PretrainedFactory({"extras": list(extras)}, normalization, {})
    assert initial_parity(final, factory, inputs) < 1e-4
    for key, value in model.state_dict().items():
        torch.testing.assert_close(final.checkpoint["state_dict"][key], value, atol=0., rtol=0.)


def test_h2_uses_new_c4_and_s3_but_frozen_a0_endpoint():
    a0 = np.broadcast_to(np.linspace(120., 155., 24), (3, 24)).copy()
    c4, s3 = a0 + 10., a0 - 10.
    original = a0.copy()
    hybrid = h2_path(a0[:, 0], c4, s3, a0)
    np.testing.assert_array_equal(hybrid[:, 5], s3[:, 5])
    np.testing.assert_array_equal(hybrid[:, 11], c4[:, 11])
    np.testing.assert_array_equal(hybrid[:, 23], original[:, 23])
    np.testing.assert_array_equal(a0, original)
    assert np.all(hybrid[:, 12:23] > a0[:, 12:23])


def test_h2_egp_does_not_count_inactive_source():
    a0_negative = np.zeros((2, 24), dtype=bool)
    fitted_negative = np.zeros_like(a0_negative)
    a0_negative[:, :12] = True
    fitted_negative[:, 23] = True
    counts, _ = h2_validity(a0_negative, fitted_negative, np.zeros(2), np.zeros(2))
    np.testing.assert_array_equal(counts, np.zeros(2))
    a0_negative[:, 23] = True
    fitted_negative[:, 0] = True
    counts, _ = h2_validity(a0_negative, fitted_negative, np.zeros(2), np.zeros(2))
    np.testing.assert_array_equal(counts, np.full(2, 2))
