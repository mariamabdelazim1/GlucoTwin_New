from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_phase19_6 as stage


def fixture():
    final, reference = object(), object()
    frame = pd.DataFrame({"dataset": ["PadovaBaseline"], "patient_id": ["a"], "split": ["validation"]})
    data = SimpleNamespace(final=final, frame=frame, compatibility={"loaded_split": "testing", "testing_rows_loaded": True})
    windows = SimpleNamespace(records=frame.copy())
    identity = {"window_count": 1}
    prior = ({"windows": {"validation": 10881}}, 1, 2, 3, final, reference, {}, {})
    return data, windows, identity, prior


def test_verified_role_reuses_frozen_preparation_and_only_expected_loaders():
    data, windows, identity, prior = fixture()

    def frozen(split, plan, s3_plan, s3_rule, cplan, adapted, clock):
        assert split == "validation"
        assert adapted[0]["windows"]["validation"] == 1
        assert stage.phase14.load_split(data.final, "validation") is data
        assert stage.phase55.load_validation(prior[5], data) == (windows, identity)
        with pytest.raises(ValueError, match="Unexpected data access"):
            stage.phase14.load_split(data.final, "development")
        with pytest.raises(ValueError, match="Unexpected window access"):
            stage.phase55.load_validation(object(), data)
        return SimpleNamespace(data=data, windows=windows)

    old_loader = stage.phase14.load_split
    old_windows = stage.phase55.load_validation
    with patch.object(stage.phase195, "prepare", frozen):
        current = stage.prepare_verified_test(data, windows, identity, {}, {}, {}, {}, prior, {})
    assert current.data is data and current.windows is windows
    assert prior[0]["windows"]["validation"] == 10881
    assert stage.phase14.load_split is old_loader
    assert stage.phase55.load_validation is old_windows


def test_retest_role_rejects_unverified_or_mixed_inputs():
    data, windows, identity, prior = fixture()
    data.compatibility["testing_rows_loaded"] = False
    with pytest.raises(ValueError, match="verified testing-only"):
        stage.prepare_verified_test(data, windows, identity, {}, {}, {}, {}, prior, {})
    data.compatibility["testing_rows_loaded"] = True
    data.frame.loc[0, "split"] = "development"
    with pytest.raises(ValueError, match="verified testing-only"):
        stage.prepare_verified_test(data, windows, identity, {}, {}, {}, {}, prior, {})
