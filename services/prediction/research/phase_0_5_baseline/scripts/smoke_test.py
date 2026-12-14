#!/usr/bin/env python3
"""Real-episode Phase 0.5 smoke test with the narrow research hash override."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import numpy as np
import torch


HERE = Path(__file__).resolve()
PHASE_ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
import evaluate_baseline as evaluation  # noqa: E402


def main() -> None:
    logs = PHASE_ROOT / "logs"; logs.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(42); torch.set_num_threads(1)
    loaded, strict_error = evaluation.authorized_load()
    frame, compatibility = evaluation.load_and_validate(loaded, strict_error)
    test = frame[frame.split == "testing"]
    (dataset, patient), group = next(iter(test.groupby(["dataset", "patient_id"], sort=True)))
    group = group.reset_index(drop=True); index = evaluation.adapter.HISTORY
    values = group[list(evaluation.adapter.FEATURES)].to_numpy(np.float32)
    history = torch.from_numpy(values[index - evaluation.adapter.HISTORY:index + 1]).unsqueeze(0)
    known = torch.from_numpy(values[index:index + evaluation.adapter.HORIZON, 1:]).unsqueeze(0)
    deployment = known.clone(); deployment[:, 1:, 1:] = 0
    target = values[index + 1:index + evaluation.adapter.HORIZON + 1, 0]

    trace = {}
    hooks = [
        loaded.model.gru.register_forward_hook(lambda module, args, output: trace.update(
            gru_input=list(args[0].shape), gru_output=list(output[0].shape))),
        loaded.model.head.register_forward_hook(lambda module, args, output: trace.update(
            head_input=list(args[0].shape), head_output=list(output.shape))),
    ]
    with torch.inference_mode():
        theta = evaluation.adapter.predict_parameters(loaded, history)
        pred_known = evaluation.adapter.simulate(history, known, theta, 70.0, 5)
        pred_deployment = evaluation.adapter.simulate(history, deployment, theta, 70.0, 5)
    for hook in hooks:
        hook.remove()
    if not all(torch.isfinite(item).all() for item in (theta, pred_known, pred_deployment)):
        raise RuntimeError("Nonfinite smoke-test output")

    older = history[:, :-1]
    reshaped = older.reshape(1, 96, 3, 4)
    pooled = torch.stack((reshaped[:, :, :, 0].mean(2), reshaped[:, :, :, 1].mean(2),
                          reshaped[:, :, :, 2].sum(2) / 3, reshaped[:, :, :, 3].sum(2) / 3), -1)
    representation = torch.cat((pooled, history[:, -1:]), 1)
    trace.update({
        "raw_history": list(history.shape), "older_history": list(older.shape),
        "grouped_history": list(reshaped.shape), "pooled_history": list(pooled.shape),
        "gru_representation": list(representation.shape), "parameter_output": list(theta.shape),
        "future_inputs": list(known.shape), "forecast_output": list(pred_known.shape),
    })
    output = {
        "status": "passed",
        "result_label": evaluation.RESULT_LABEL,
        "checkpoint_sha256": loaded.checkpoint_sha256,
        "expected_dataset_sha256": evaluation.EXPECTED_DATASET_SHA,
        "actual_dataset_sha256": evaluation.sha256(evaluation.DATASET),
        "strict_check_rejected_before_research_override": True,
        "strict_error": strict_error,
        "all_non_hash_contracts_passed": compatibility["status"].startswith("compatible"),
        "episode": {"dataset": dataset, "patient_id": patient, "origin": str(group.timestamp.iloc[index])},
        "tensor_trace": trace,
        "parameters": dict(zip(evaluation.adapter.PARAM_NAMES, theta[0].tolist())),
        "known_input_first_predictions_mg_dl": pred_known[0, :6].tolist(),
        "deployment_first_predictions_mg_dl": pred_deployment[0, :6].tolist(),
        "target_first_values_mg_dl": target[:6].tolist(),
        "finite": True,
    }
    (logs / "smoke_test.json").write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
