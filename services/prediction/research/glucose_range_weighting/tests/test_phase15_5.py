from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import WindowBundle
from run_phase15_5 import evaluation_role


def test_frozen_evaluation_role_preserves_source_and_customer_windows():
    frame = pd.DataFrame({"dataset": ["PadovaBaseline"], "patient_id": ["a"], "split": ["testing"]})
    records = frame.assign(origin=pd.Timestamp("2028-01-01"))
    bundle = WindowBundle(object(), records, pd.DataFrame())
    role_frame, role_windows = evaluation_role(frame, bundle)

    assert role_windows.dataset is bundle.dataset
    assert role_frame.split.tolist() == role_windows.records.split.tolist() == ["validation"]
    assert frame.split.tolist() == bundle.records.split.tolist() == ["testing"]
    pd.testing.assert_series_equal(role_windows.records.origin, bundle.records.origin)


def test_frozen_evaluation_role_rejects_mixed_cohorts_and_patient_mismatch():
    frame = pd.DataFrame({"dataset": ["PadovaBaseline"], "patient_id": ["a"], "split": ["testing"]})
    bundle = WindowBundle(object(), frame.assign(patient_id="b"), pd.DataFrame())
    with pytest.raises(ValueError, match="same verified patients"):
        evaluation_role(frame, bundle)

    mixed = pd.concat([frame, frame.assign(patient_id="b", split="validation")])
    with pytest.raises(ValueError, match="testing-only"):
        evaluation_role(mixed, bundle)
