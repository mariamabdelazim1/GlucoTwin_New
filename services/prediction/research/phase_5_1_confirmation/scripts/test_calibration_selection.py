#!/usr/bin/env python3
"""Regression checks for exact calibration loss/iterate association."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve()
PHASE51 = HERE.parents[1]
PHASE5 = HERE.parents[2] / "phase_5_calibration"
sys.path.insert(0, str(PHASE5 / "scripts"))

from common import calibrate, build_model, is_strict_finite_improvement, load_contract  # noqa: E402
from evaluate import matched_validation  # noqa: E402


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    require(is_strict_finite_improvement(.9, 1.0), "finite improvement was rejected")
    require(not is_strict_finite_improvement(1.0, 1.0), "equal loss replaced the earlier candidate")
    require(not is_strict_finite_improvement(float("nan"), 1.0), "nonfinite candidate replaced the finite best")
    loaded, frame, _ = load_contract()
    model = build_model(loaded).eval()
    for parameter in model.parameters():
        parameter.requires_grad_(False)
    _, records, groups = matched_validation(frame)
    adult = records[records.patient_id == "adult#003"].sort_values("origin").iloc[0]
    group = groups[(adult.dataset, adult.patient_id)]
    cutoff = pd.Timestamp(adult.origin)

    one = calibrate(model, group, cutoff, "P2", 7, 1.0, lambda_p=.001,
                    max_iterations=1, lr=.05, max_episodes=28)
    require(one["success"], "one-update calibration failed")
    require(one["updates_completed"] == 1, "final update was not completed")
    require([x["iteration"] for x in one["evaluated_candidates"]] == [0, 1],
            "initial and final post-update states were not both evaluated")
    selected = next(x for x in one["evaluated_candidates"]
                    if x["iteration"] == one["iterations"])
    require(np.array_equal(np.asarray(selected["delta"]), np.asarray(one["delta"])),
            "saved delta is not the evaluated selected delta")
    require(math.isclose(selected["loss"], one["final_loss"], rel_tol=1e-7, abs_tol=1e-8),
            "saved loss is not the evaluated selected loss")

    tied = calibrate(model, group, cutoff, "P2", 7, 1.0, lambda_p=.001,
                     max_iterations=1, lr=0.0, max_episodes=28)
    require(tied["success"], "zero-learning-rate calibration failed")
    require(tied["iterations"] == 0 and tied["zero_retained"],
            "initial zero correction did not win an exact tie")
    require(np.array_equal(tied["delta"], np.zeros(3)),
            "nonzero correction was retained without improvement")

    full = calibrate(model, group, cutoff, "P2", 7, 1.0, lambda_p=.001,
                     max_iterations=30, lr=.05, max_episodes=28)
    require(full["success"], "adult#003 full calibration failed")
    require(full["iterations"] == 0 and full["zero_retained"],
            "adult#003 should retain zero when no update beats its initial loss")
    require(np.array_equal(full["delta"], np.zeros(3)),
            "adult#003 retained the old mismatched nonzero correction")
    require(math.isclose(full["final_loss"], full["recomputed_best_loss"],
                         rel_tol=1e-6, abs_tol=1e-7),
            "independent objective recomputation did not reproduce best loss")
    require(len(full["evaluated_candidates"]) == full["updates_completed"] + 1,
            "not every optimizer state, including the final update, was evaluated")

    output = {
        "passed": True,
        "checks": 15,
        "patient": "adult#003",
        "initial_loss": full["initial_loss"],
        "selected_loss": full["final_loss"],
        "recomputed_loss": full["recomputed_best_loss"],
        "best_iteration": full["iterations"],
        "updates_completed": full["updates_completed"],
        "selected_delta": full["delta"].tolist(),
    }
    results = PHASE51 / "results"
    results.mkdir(parents=True, exist_ok=True)
    (results / "regression_test_results.json").write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
