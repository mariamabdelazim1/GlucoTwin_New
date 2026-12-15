#!/usr/bin/env python3
import hashlib
import json
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve()
ROOT = HERE.parents[1]
RESULTS = ROOT / "results"
RESEARCH = ROOT.parent


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    checks = {}
    regression = json.loads((RESULTS / "regression_test_results.json").read_text())
    checks["selection_regression_tests_pass"] = regression["passed"] is True and regression["checks"] == 8

    cv = pd.read_csv(RESULTS / "development_cv_scores.csv")
    means = cv[cv.fold.astype(str) == "mean"]
    checks["all_six_configurations_evaluated"] = len(means) == 6
    checks["all_candidate_development_scores_negative"] = bool((means.weighted_score < 0).all())
    locked = json.loads((RESULTS / "locked_selection.json").read_text())
    checks["best_development_candidate_is_v2_r2"] = locked["family"] == "V2" and locked["configuration"]["name"] == "R2"

    counts = json.loads((RESULTS / "development_counts.json").read_text())
    checks["development_scope_is_patient_disjoint"] = counts["patients"] == 17 and sorted(counts["folds"].values()) == [3, 3, 3, 4, 4]
    checks["development_temporal_integrity"] = not counts["test_rows_loaded"] and not counts["future_cgm_updates"]
    scope = json.loads((RESULTS / "validation_scope.json").read_text())
    checks["validation_scope_matches_phase_7"] = scope["patients"] == 6 and scope["forecast_origins"] == 288 and scope["open_loop_episodes"] == 42
    checks["validation_marked_previously_exposed"] = scope["validation_previously_exposed"] and not scope["independent_confirmation"]
    checks["validation_temporal_integrity"] = not scope["test_rows_loaded"] and not scope["future_cgm_updates"]

    random_dev = pd.read_csv(RESULTS / "randomized_clock_controls.csv")
    random_v3 = pd.read_csv(RESULTS / "development_v3_randomized_clock_controls.csv")
    random_val = pd.read_csv(RESULTS / "validation_randomized_clock_controls.csv")
    checks["five_random_controls_per_required_comparison"] = len(random_dev) == 5 and len(random_v3) == 5 and all(random_val.groupby("family").size() == 5)
    stability = pd.read_csv(RESULTS / "profile_period_stability.csv")
    stability_v3 = pd.read_csv(RESULTS / "v3_profile_period_stability.csv")
    checks["second_period_profiles_cover_all_development_patients"] = stability.patient_id.nunique() == stability_v3.patient_id.nunique() == 17
    checks["no_profile_bound_saturation"] = int(stability[["first_bound_saturation", "second_bound_saturation"]].sum().sum() + stability_v3[["first_bound_saturation", "second_bound_saturation"]].sum().sum()) == 0

    answers = json.loads((RESULTS / "explicit_answers.json").read_text())
    checks["phase_8_baseline_is_p2_fixed"] = answers["phase_8_candidate"] == "P2_fixed"
    checks["phase_7_1_acceptance_rejected"] = not json.loads((RESULTS / "validation_acceptance.json").read_text())["all_phase_7_1_acceptance_pass"]

    phase7_counts = json.loads((RESEARCH / "phase_7_time_varying" / "results" / "evaluation_counts.json").read_text())
    checkpoint = RESEARCH.parent / "baseline" / "model.pt"
    integrity = {
        "checkpoint_expected_sha256": phase7_counts["checkpoint_sha256"],
        "checkpoint_path": str(checkpoint),
        "checkpoint_present": checkpoint.exists(),
        "checkpoint_actual_sha256": sha256(checkpoint) if checkpoint.exists() else None,
        "authorized_dataset_hash_override_scope": counts["compatibility"]["override_scope"],
        "strict_production_check_rejected_as_expected": counts["compatibility"]["strict_production_check_result"] == "rejected_as_expected",
    }
    integrity["checkpoint_matches"] = integrity["checkpoint_actual_sha256"] == integrity["checkpoint_expected_sha256"]
    (RESULTS / "source_integrity.json").write_text(json.dumps(integrity, indent=2) + "\n")
    checks["frozen_checkpoint_verified"] = integrity["checkpoint_matches"]
    checks["override_remains_dataset_hash_only"] = integrity["authorized_dataset_hash_override_scope"] == "dataset file hash only"

    result = {"passed": sum(checks.values()), "total": len(checks), "checks": checks}
    (RESULTS / "artifact_validation.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    if not all(checks.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
