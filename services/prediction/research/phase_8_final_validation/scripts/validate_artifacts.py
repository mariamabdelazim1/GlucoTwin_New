#!/usr/bin/env python3
import json
from pathlib import Path
import pandas as pd

HERE = Path(__file__).resolve(); ROOT = HERE.parents[1]; RESULTS = ROOT / "results"


def main():
    checks = {}
    required = ["forecasting_metrics.csv", "open_loop_metrics.csv", "classification_metrics.csv",
        "duration_event_metrics.csv", "calibration.csv", "statistical_comparison.csv", "per_patient_primary.csv",
        "counterfactual_summary.csv", "counterfactual_metrics.csv", "counterfactual_response_metrics.csv",
        "counterfactual_scenarios.csv", "counterfactual_reference_manifest.json", "optimizer_support_audit.json",
        "acceptance_criteria.json", "source_integrity.json", "regression_test_results.json"]
    checks["required_results_present"] = all((RESULTS / name).is_file() for name in required)
    checks["protocol_and_manifests_present"] = all((ROOT / name).is_file() for name in ["locked_evaluation_protocol.md", "experiment_config.json", "counterfactual_scenario_manifest.json"])
    checks["figures_present"] = all((ROOT / "figures" / name).is_file() for name in ["01_forecast_mae.png", "02_open_loop_drift.png", "03_counterfactual_response.png"])
    integrity = json.loads((RESULTS / "source_integrity.json").read_text())
    checks["source_hashes_verified"] = integrity["checkpoint_sha256"].startswith("0b27f4") and integrity["dataset_sha256"].startswith("21e9fd") and integrity["authorized_override_scope"] == "dataset file hash only"
    counts = json.loads((RESULTS / "evaluation_counts.json").read_text())
    checks["test_scope_complete"] = counts["patients"] == 6 and counts["forecast_origins"] == 12366 and counts["open_loop_episodes"] == 144
    checks["matched_origins"] = counts["identical_eligible_origins"] is True
    checks["no_future_cgm"] = counts["future_cgm_corrections"] is False
    checks["no_numerical_or_calibration_failures"] = counts["numerical_failures"] == counts["calibration_failures"] == 0
    forecast = pd.read_csv(RESULTS / "forecasting_metrics.csv")
    checks["all_forecast_models_and_horizons"] = set(forecast.model) == {"A0", "P2_fixed", "persistence", "linear_trend"} and set(forecast.horizon_minutes) == {5, 30, 60, 90, 120, 180, 240}
    opened = pd.read_csv(RESULTS / "open_loop_metrics.csv")
    checks["all_open_models_and_horizons"] = set(opened.model) == {"A0", "P2_fixed"} and set(opened.horizon_hours) == {2, 4, 6, 12, 24, 48}
    primary = pd.read_csv(RESULTS / "per_patient_primary.csv")
    checks["all_six_patient_results"] = primary.patient_id.nunique() == 6 and len(primary) == 6
    temporal = pd.read_csv(RESULTS / "temporal_integrity.csv")
    checks["temporal_integrity"] = bool(temporal[["latest_calibration_target_at_or_before_origin", "correction_not_applied_retroactively", "open_loop_not_retroactive"]].all().all() and not temporal.future_cgm_used.any())
    cf = json.loads((RESULTS / "counterfactual_reference_manifest.json").read_text())
    checks["independent_counterfactual_reference"] = cf["independent_reference"].startswith("simglucose") and cf["all_factual_minutes_exact"]
    cfrows = pd.read_csv(RESULTS / "counterfactual_metrics.csv")
    checks["counterfactual_inventory"] = cfrows.patient_id.nunique() == 6 and len(cfrows) == 132 and set(cfrows.model) == {"A0", "P2_fixed"}
    checks["optimizer_block_status"] = json.loads((RESULTS / "optimizer_support_audit.json").read_text())["phase_8c_status"] == "blocked"
    checks["validation_reference_preserved"] = json.loads((RESULTS / "validation_reference_verification.json").read_text())["exact_source_rows_reused"]
    checks["regression_tests_pass"] = json.loads((RESULTS / "regression_test_results.json").read_text())["passed"] == 12
    checks["acceptance_decision_recorded"] = not json.loads((RESULTS / "acceptance_criteria.json").read_text())["all_acceptance_criteria_pass"]
    result = {"passed": sum(checks.values()), "total": len(checks), "checks": checks}
    (RESULTS / "artifact_validation.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    if not all(checks.values()): raise SystemExit(1)


if __name__ == "__main__": main()
