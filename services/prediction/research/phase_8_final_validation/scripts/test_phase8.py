#!/usr/bin/env python3
import json
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve(); ROOT = HERE.parents[1]; RESULTS = ROOT / "results"


def main():
    checks = {}
    config = json.loads((ROOT / "experiment_config.json").read_text())
    checks["protocol_locked"] = config["protocol_locked_before_test_load"] is True
    checks["models_locked"] = config["models"] == ["A0", "P2_fixed"]
    checks["horizons_locked"] = config["forecast_horizons_minutes"] == [5, 30, 60, 90, 120, 180, 240] and config["open_loop_horizons_hours"] == [2, 4, 6, 12, 24, 48]
    checks["calibration_locked"] = config["calibration"]["max_updates"] == 30 and config["calibration"]["max_episodes"] == 28 and config["calibration"]["parameters"] == ["tmax_i", "tmax_g", "egp0"]
    counts = json.loads((RESULTS / "evaluation_counts.json").read_text())
    checks["matched_test_counts"] = counts["patients"] == 6 and counts["forecast_origins"] == 12366 and counts["open_loop_episodes"] == 144 and counts["identical_eligible_origins"]
    checks["no_leakage_or_failures"] = not counts["future_cgm_corrections"] and counts["calibration_failures"] == counts["numerical_failures"] == 0
    temporal = pd.read_csv(RESULTS / "temporal_integrity.csv")
    checks["temporal_integrity"] = bool(temporal[["latest_calibration_target_at_or_before_origin", "correction_not_applied_retroactively", "open_loop_not_retroactive"]].all().all() and not temporal.future_cgm_used.any())
    calibration = pd.read_csv(RESULTS / "calibration.csv")
    checks["loss_reproduction"] = bool(np.allclose(calibration.selected_loss, calibration.recomputed_loss, rtol=1e-6, atol=1e-7))
    checks["zero_bound_saturation"] = bool((calibration.bound_saturation == 0).all())
    cf = json.loads((RESULTS / "counterfactual_reference_manifest.json").read_text())
    checks["independent_factual_reproduction"] = cf["all_factual_minutes_exact"] and cf["patients"] == 6 and cf["scenarios_per_patient"] == 11
    acceptance = json.loads((RESULTS / "acceptance_criteria.json").read_text())
    checks["failed_acceptance_recorded"] = not acceptance["all_acceptance_criteria_pass"]
    optimizer = json.loads((RESULTS / "optimizer_support_audit.json").read_text())
    checks["optimizer_blockers_explicit"] = optimizer["phase_8c_status"] == "blocked" and not optimizer["optimizer_code_modified"]
    result = {"passed": sum(checks.values()), "total": len(checks), "checks": checks}
    (RESULTS / "regression_test_results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    if not all(checks.values()): raise SystemExit(1)


if __name__ == "__main__": main()
