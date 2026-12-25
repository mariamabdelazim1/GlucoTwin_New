from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from run_phase10_5 import verify_proxy, verify_test_rows


def test_reserved_split_audit_requires_disjoint_complete_available_rows():
    frame = pd.DataFrame({
        "dataset": "PadovaBaseline", "patient_id": ["p1", "p1"], "split": "testing",
        "timestamp": pd.date_range("2024-02-01", periods=2, freq="5min"),
        "cgm_mg_dl": 100., "basal_rate_u_per_hour": 1., "bolus_u": 0., "carbs_g": 0.,
        "source_minute_count": 5,
    })
    frame["cgm_measurement_timestamp"] = frame.timestamp
    lock = {"test_patients": ["p1"], "test_rows": 2}
    pd.testing.assert_frame_equal(verify_test_rows(frame, lock), frame)
    with pytest.raises(ValueError, match="locked complete"):
        verify_test_rows(frame.assign(split="validation"), lock)
    delayed = frame.cgm_measurement_timestamp + pd.Timedelta(minutes=1)
    with pytest.raises(ValueError, match="unavailable"):
        verify_test_rows(frame.assign(cgm_measurement_timestamp=delayed), lock)


def test_padova_deployment_proxy_requires_exact_original_scheduled_basal():
    known = torch.zeros((2, 24, 3), dtype=torch.float32)
    known[:, :, 0] = torch.tensor([[1.], [2.]])
    known[:, :, 1:] = 5.
    windows = SimpleNamespace(dataset=SimpleNamespace(tensors=(None, known)))
    assert len(verify_proxy(windows)) == 64
    known[0, 1, 0] = 2.
    with pytest.raises(AssertionError, match="scheduled basal differs"):
        verify_proxy(windows)
