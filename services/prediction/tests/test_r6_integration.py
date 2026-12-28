from pathlib import Path
import sys

import numpy as np
import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from r6_model import CHECKPOINT_SHA, MODEL_VERSION, R6Model, live_inputs
from forecast_server import glucose_forecast


@pytest.fixture(scope="module")
def model():
    torch.set_num_threads(1)
    return R6Model()


def inputs():
    history = [[130., 1., 0., 0.] for _ in range(289)]
    return {"history": history, "consumed": [0.] * 289, "future": [[1., 0., 0.] for _ in range(24)]}


def test_default_packaged_checkpoint_and_no_history_personalization(model):
    result = glucose_forecast(model.final, inputs(), model)
    assert result["modelVersion"] == MODEL_VERSION
    assert result["checkpointVersion"] == CHECKPOINT_SHA
    assert len(result["values"]) == 24
    assert result["personalization"]["residualResponses"] == 0
    assert result["personalization"]["gastricResponses"] == 0
    assert np.isfinite(result["values"]).all()


def test_r6_rejects_unseen_future_events_and_mismatched_history(model):
    request = inputs()
    request["future"][1][1] = 1.
    with pytest.raises(ValueError, match="deployment"):
        glucose_forecast(model.final, request, model)
    request = inputs()
    request["personalizationHistory"] = [[130., 1., 0., 0., 0.] for _ in range(290)]
    request["personalizationHistory"][-1][0] = 150.
    with pytest.raises(ValueError, match="differs"):
        glucose_forecast(model.final, request, model)


def test_released_ledger_does_not_include_incomplete_forecasts():
    past = np.zeros((345, 5), np.float32)
    past[:, 0] = np.arange(345) + 100
    past[:, 1] = 1
    frame, records, history, _, future, target = live_inputs(past)
    assert records.origin.iloc[-1] == frame.timestamp.iloc[-1]
    assert (records.origin.iloc[:-1] + __import__("pandas").Timedelta(minutes=120) <= records.origin.iloc[-1]).all()
    assert (target[-1] == past[-1, 0]).all()
    assert not future[:, 1:, 1:].any()
    assert np.array_equal(history[-1], past[-289:, :4])


def test_numerical_fallback_reports_a0(model, monkeypatch):
    def broken(*args):
        raise RuntimeError("numerical failure")
    monkeypatch.setattr(model, "forecast", broken)
    response = glucose_forecast(model.final, inputs(), model)
    assert response["modelVersion"] == "gru-hovorka-final-v1"
    assert response["checkpointVersion"] == model.final.checkpoint_sha256
    assert response["fallbackReason"] == "r6_numerical_failure"


def test_inference_manifest_rejects_tampering(tmp_path, monkeypatch):
    import r6_model
    (tmp_path / "manifest.json").write_text("{}")
    monkeypatch.setattr(r6_model, "ASSETS", tmp_path)
    with pytest.raises(ValueError, match="manifest SHA-256 mismatch"):
        r6_model.verify_assets()
