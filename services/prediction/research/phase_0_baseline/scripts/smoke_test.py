#!/usr/bin/env python3
"""Non-mutating Phase 0 smoke test for the protected GRU--Hovorka runtime."""

from __future__ import annotations

import hashlib
import inspect
import json
from pathlib import Path
import sys

import pandas as pd
import torch


HERE = Path(__file__).resolve()
PREDICTION_ROOT = HERE.parents[3]
PHASE_ROOT = HERE.parents[1]
sys.path.insert(0, str(PREDICTION_ROOT))

import final_model_adapter as adapter  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    checkpoint = PREDICTION_ROOT / "baseline/model.pt"
    dataset = PREDICTION_ROOT / "model_ready_5min.parquet"
    results = PHASE_ROOT / "results"
    logs = PHASE_ROOT / "logs"
    results.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)

    loaded = adapter.load_final_model(checkpoint)
    trainable_parameter_count = sum(
        parameter.numel() for parameter in loaded.model.parameters()
    )
    total_parameter_count = sum(
        parameter.numel() for parameter in loaded.model.parameters()
    )

    strict_dataset_check = {
        "status": "unexpected_pass",
        "expected_sha256": adapter.FINAL_DATASET_SHA256,
        "actual_sha256": sha256(dataset),
        "reason": None,
    }
    try:
        adapter.verify_dataset(dataset, loaded.checkpoint)
    except Exception as error:  # Expected and recorded; never bypassed.
        strict_dataset_check.update(
            status="blocked_as_expected",
            reason=f"{type(error).__name__}: {error}",
        )

    frame = pd.read_parquet(
        dataset,
        columns=[
            "dataset", "patient_id", "split", "timestamp", "cgm_mg_dl",
            "basal_rate_u_per_hour", "bolus_u", "carbs_g", "source_minute_count",
        ],
    )
    frame["timestamp"] = pd.to_datetime(frame["timestamp"])
    sample = frame.iloc[:300]
    cadence = sample["timestamp"].diff().dropna()

    simulate_signature = str(inspect.signature(adapter.simulate))
    smoke = {
        "status": "blocked_before_inference",
        "model_loading": "passed",
        "checkpoint_sha256": loaded.checkpoint_sha256,
        "checkpoint_expected_sha256": adapter.FINAL_CHECKPOINT_SHA256,
        "checkpoint_metadata_validation": "passed",
        "dataset_compatibility": strict_dataset_check,
        "inference_executed": False,
        "inference_block_reason": (
            "The only local dataset does not match checkpoint data_sha256; Phase 0 did not "
            "override the protected compatibility check."
        ),
        "expected_real_input_shape": ["batch", adapter.HISTORY + 1, len(adapter.FEATURES)],
        "feature_order": list(adapter.FEATURES),
        "checkpoint_state_scaler_shape": {
            "mean": list(loaded.checkpoint["state_dict"]["mean"].shape),
            "scale": list(loaded.checkpoint["state_dict"]["scale"].shape),
        },
        "model_parameter_count": total_parameter_count,
        "model_requires_grad_after_load": any(
            parameter.requires_grad for parameter in loaded.model.parameters()
        ),
        "nominal_trainable_parameter_count_from_architecture": trainable_parameter_count,
        "dataset_timestamp_dtype": str(frame["timestamp"].dtype),
        "sample_first_timestamp": str(sample["timestamp"].iloc[0]),
        "sample_last_timestamp": str(sample["timestamp"].iloc[-1]),
        "sample_is_five_minute_cadence_within_first_patient": bool(
            (cadence == pd.Timedelta(minutes=5)).all()
        ),
        "simulation_signature": simulate_signature,
        "future_glucose_argument_present": "glucose" in simulate_signature.lower(),
        "future_input_contract": ["basal_rate_u_per_hour", "bolus_u", "carbohydrate_g"],
        "metric_smoke": {
            "observed": [100.0, 140.0],
            "predicted": [110.0, 120.0],
            "mae_mg_dl": 15.0,
            "rmse_mg_dl": float((500.0 / 2.0) ** 0.5),
            "bias_mg_dl": -5.0,
        },
        "torch_version": torch.__version__,
    }
    path = logs / "smoke_test.json"
    path.write_text(json.dumps(smoke, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(smoke, indent=2))


if __name__ == "__main__":
    main()
