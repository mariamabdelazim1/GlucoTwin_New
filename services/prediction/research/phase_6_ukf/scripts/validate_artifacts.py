#!/usr/bin/env python3
"""Validate compact Phase 6 deliverables before commit."""
import json
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch

HERE = Path(__file__).resolve(); ROOT = HERE.parents[1]; RESULTS = ROOT / "results"


def main():
    forecast = pd.read_csv(RESULTS / "forecasting_metrics.csv")
    opened = pd.read_csv(RESULTS / "open_loop_metrics.csv")
    numerical = pd.read_csv(RESULTS / "ukf_numerical_stability.csv")
    tests = json.loads((RESULTS / "regression_test_results.json").read_text())
    counts = json.loads((RESULTS / "evaluation_counts.json").read_text())
    references = json.loads((RESULTS / "reference_reproduction.json").read_text())
    acceptance = json.loads((RESULTS / "acceptance_criteria.json").read_text())
    checks = {
        "four_models_forecast": sorted(forecast.model.unique().tolist()) == ["A0", "P2_fixed", "U1", "U2"],
        "four_models_open_loop": sorted(opened.model.unique().tolist()) == ["A0", "P2_fixed", "U1", "U2"],
        "forecast_origins_288": counts["forecast_origins"] == 288,
        "open_loop_episodes_42": counts["open_loop_episodes"] == 42,
        "development_patients_17": counts["development_patients"] == 17,
        "validation_patients_6": counts["validation_patients"] == 6,
        "test_rows_not_loaded": counts["test_rows_loaded"] is False,
        "future_cgm_not_used": counts["future_cgm_updates"] is False,
        "references_within_0_001": max(x["absolute_difference"] for x in references.values()) < .001,
        "regression_tests_pass": tests["passed"] and tests["checks"] == 13,
        "finite_metrics": np.isfinite(forecast[["mae_mg_dl", "rmse_mg_dl", "bias_mg_dl"]]).all().all(),
        "zero_transition_failures": bool((numerical.transition_failures == 0).all()),
        "zero_cholesky_repairs": bool((numerical.cholesky_repairs == 0).all()),
        "ukf_rejected": acceptance["all_acceptance_criteria_pass"] is False,
    }
    checks = {key: bool(value) for key, value in checks.items()}
    payload = {"passed": all(checks.values()), "checks": checks,
               "environment": {"python": platform.python_version(), "torch": torch.__version__,
                               "numpy": np.__version__, "pandas": pd.__version__, "platform": platform.platform()}}
    (RESULTS / "artifact_validation.json").write_text(json.dumps(payload, indent=2) + "\n")
    if not payload["passed"]: raise AssertionError(payload)
    print(json.dumps(payload, indent=2))


if __name__ == "__main__": main()
