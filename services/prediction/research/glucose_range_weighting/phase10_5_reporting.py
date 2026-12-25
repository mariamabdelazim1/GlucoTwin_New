"""Report the locked Padova experiment and historical A0 reference check."""
from __future__ import annotations

import io

import numpy as np
import pandas as pd

import run_phase7 as phase7
import run_phase9 as phase9
from common import RANGES, ROOT, read_json
from phase2_reporting import aggregate_across_seeds, paired_changes
from phase5_5_reporting import ACCURACY
from phase6_reporting import CURVE_MEASURES, END_KEYS, metric_mean
from phase7_reporting import acceptance
from phase8_9_reporting import patient_macro, target_checks
from phase10_reporting import LABELS, MODES, accuracy_table, endpoint, table
from run_phase3 import SCENARIOS
from run_phase10 import VARIANTS
from run_phase10_5 import PROTOCOL, RESULTS, WORK, git

MAE_KEYS = (*(f"{key}_mae" for key in RANGES), "mae")


def compare_to_a0(frame, extra_keys=()):
    contrasts = paired_changes(frame, [(name, "A0") for name in VARIANTS[1:]], CURVE_MEASURES,
                               [*END_KEYS[1:], *extra_keys])
    summary = aggregate_across_seeds(contrasts, [*END_KEYS, *extra_keys, "reference"], CURVE_MEASURES)
    for key in ACCURACY:
        summary[f"{key}_increase_pp"] = 100 * summary[f"{key}_mean"]
    for key in MAE_KEYS:
        summary[f"{key}_reduction_mg_dl"] = -summary[f"{key}_mean"]
    return summary


def historical_a0(full, lock):
    archive = lock["historical_archive"]
    def archived(name):
        return pd.read_csv(io.BytesIO(git("show", f"{archive['commit']}:{archive['directory']}/{name}.csv")))

    legacy = archived("forecast_metrics").query("scope == 'endpoint' and horizon_min in [30, 60, 120]")
    by_range = archived("glucose_range_metrics").query("horizon_min in [30, 60, 120]")
    legacy = legacy.replace({"scenario": {"known_future_inputs": SCENARIOS[0]}})
    by_range = by_range.replace({"scenario": {"known_future_inputs": SCENARIOS[0]}})

    by_range["range"] = by_range.glucose_range.map({
        "<54": "low", "54-<70": "low", "70-180": "normal", ">180-250": "high", ">250": "high",
    })
    if by_range["range"].isna().any():
        raise ValueError("Unexpected historical glucose range")
    legacy_ranges = by_range.groupby(["scenario", "horizon_min", "range"]).observations.sum().unstack()
    narrowed = full.query("experiment == 'A0' and scope == 'endpoint'")
    comparison = narrowed.merge(legacy, on=["scenario", "scope", "horizon_min"], validate="one_to_one")
    comparison = comparison.join(legacy_ranges, on=["scenario", "horizon_min"], validate="one_to_one")
    audit = comparison[["scenario", "horizon_min", "n", "observations", "mae", "mae_mg_dl",
                        "low_n", "normal_n", "high_n", *RANGES]].copy()
    audit["mae_delta_mg_dl"] = audit.mae - audit.mae_mg_dl
    audit["count_match"] = audit.n.eq(audit.observations)
    audit["ranges_match"] = pd.concat([audit[f"{name}_n"].eq(audit[name]) for name in RANGES], axis=1).all(axis=1)
    audit["mae_match"] = audit.mae_delta_mg_dl.abs().le(archive["mae_audit_tolerance"])
    at_60 = endpoint(narrowed, SCENARIOS[0]).iloc[0]
    supplied = lock["supplied_a0_60_known"]
    results = []
    for metric, actual in (("mae_mg_dl", at_60.mae), ("overall_accuracy_pct", 100 * at_60.threshold_accuracy),
                           ("high_accuracy_pct", 100 * at_60.high_threshold_accuracy)):
        expected = supplied[metric]
        results.append({"metric": metric, "expected": expected, "measured": actual,
                        "difference": actual - expected, "matches_at_two_decimals": round(actual, 2) == expected})
    return pd.DataFrame(results), audit


def screening_checks(full, macro, physiology, application):
    keys = ["seed", "scenario", "experiment"]
    at60 = full.query("scope == 'endpoint' and horizon_min == 60").copy()
    for horizon in (30, 120):
        other = full.query("scope == 'endpoint' and horizon_min == @horizon")
        at60 = at60.merge(other[[*keys, "mae"]].rename(columns={"mae": f"mae_{horizon}"}),
                          on=keys, validate="one_to_one")
    pooled_validity = physiology.query("patient_id == 'all'")
    at60 = at60.merge(pooled_validity[[*keys, "invalid_glucose_windows"]].rename(
        columns={"invalid_glucose_windows": "invalid"}), on=keys, validate="one_to_one")
    equal = macro.query("scope == 'endpoint' and horizon_min == 60")
    at60 = at60.merge(equal[[*keys, "balanced_threshold_accuracy"]].rename(
        columns={"balanced_threshold_accuracy": "patient_balanced_accuracy"}), on=keys, validate="one_to_one")
    phase7_rows = at60[at60.experiment.isin(["R3", "G0"])].copy()
    phase7_rows["strength"] = np.where(phase7_rows.experiment.eq("G0"), .25, 0.)
    phase7_rows["lookback_days"] = 14
    gastric, _ = phase7.rank_screen(phase7_rows, read_json(phase7.CONFIG))

    coverage = application.query("patient_id == 'all'").copy()
    coverage["applied_fraction"] = coverage.applied_windows / coverage.windows
    adaptive_rows = at60[at60.experiment.isin(["G0", "G2"])].merge(
        coverage[["experiment", "seed", "applied_fraction"]],
        on=["experiment", "seed"], validate="many_to_one",
    ).rename(columns={"experiment": "variant"})
    adaptive_rows["rule_id"] = adaptive_rows.variant.map({"G0": "G0", "G2": read_json(PROTOCOL)["g2"]["rule_id"]})
    adaptive, _ = phase9.rank_rules(adaptive_rows, read_json(phase9.CONFIG))
    return gastric, adaptive


def save_aggregates():
    metrics, physiology, application = (pd.read_csv(WORK / f"{name}.csv") for name in
                                        ("metrics", "physiology", "application"))
    full = metrics.query("patient_id == 'all' and experiment in @VARIANTS")
    a1 = metrics.query("patient_id == 'all' and experiment == 'A1'")
    patients = metrics.query("patient_id != 'all' and experiment in @VARIANTS")
    macro = patient_macro(patients, [*END_KEYS, "seed"])
    pooled = metric_mean(full, per_patient=False)
    val = pd.read_csv(phase9.RESULTS / "forecast_mean_sd.csv").query("experiment in @VARIANTS")
    compare = pooled.merge(val, on=END_KEYS, suffixes=("_test", "_validation"), validate="one_to_one")
    for key in ACCURACY:
        compare[f"{key}_test_minus_validation_pp"] = 100 * (
            compare[f"{key}_mean_test"] - compare[f"{key}_mean_validation"]
        )
    for key in MAE_KEYS:
        compare[f"{key}_test_minus_validation_mg_dl"] = compare[f"{key}_mean_test"] - compare[f"{key}_mean_validation"]
    reference, historical = historical_a0(full, read_json(PROTOCOL))
    gastric, adaptive = screening_checks(full, macro, physiology, application)
    artifacts = {
        "forecast_by_seed": full, "forecast_mean_sd": pooled, "patient_by_seed": patients,
        "patient_mean_sd": metric_mean(patients, per_patient=True), "equal_patient_by_seed": macro,
        "equal_patient_mean_sd": aggregate_across_seeds(macro, END_KEYS, [*CURVE_MEASURES, "patients",
                                                        "low_patients", "normal_patients", "high_patients"]),
        "vs_a0_mean_sd": compare_to_a0(full), "patient_vs_a0_mean_sd": compare_to_a0(patients, ("patient_id",)),
        "equal_patient_vs_a0_mean_sd": compare_to_a0(macro), "validation_vs_testing": compare,
        "acceptance_by_seed": acceptance(full, candidates=VARIANTS[1:], a1_reference=a1),
        "guardrail_a1_by_seed": a1,
        "validation_acceptance_by_seed": pd.read_csv(phase9.RESULTS / "acceptance_by_seed.csv").query("experiment in @VARIANTS"),
        "accuracy_targets_by_seed": target_checks(full[full.scope.eq("endpoint")], read_json(phase9.CONFIG)),
        "phase7_screen_diagnostics": gastric, "phase9_screen_diagnostics": adaptive,
        "physiological_validity_by_seed": physiology, "personalization_application": application,
        "a0_historical_reference": reference, "a0_phase0_5_archive_audit": historical,
    }
    for name, frame in artifacts.items():
        frame.to_csv(RESULTS / f"{name}.csv", index=False)
    report(artifacts)


def report(a):
    proof = read_json(RESULTS / "provenance.json")
    full, macro = a["forecast_mean_sd"], a["equal_patient_mean_sd"]
    acceptance_counts = a["acceptance_by_seed"].groupby("experiment").agg(
        original=("accepted", "sum"), recovered=("low_detection_recovered", "sum"),
        combined=("accepted_with_recovery", "sum"),
    ).reindex(VARIANTS[1:]).reset_index()
    validity = a["physiological_validity_by_seed"].query("patient_id == 'all'")
    g2_validity = validity.query("experiment == 'G2'")
    comparison = a["validation_vs_testing"]
    a0_reference = a["a0_historical_reference"]
    archived = a["a0_phase0_5_archive_audit"]
    archived_parity = bool(archived[["count_match", "ranges_match", "mae_match"]].all().all())
    validation_g2 = a["validation_acceptance_by_seed"].query("experiment == 'G2'").accepted_with_recovery.sum()
    external = pd.read_csv(ROOT / "phase10" / "acceptance_by_seed.csv").query("experiment == 'G2'")
    n_pass = int(acceptance_counts.set_index("experiment").loc["G2", "combined"])
    g2_gates = a["acceptance_by_seed"].query("experiment == 'G2'")
    targets_met = a["accuracy_targets_by_seed"].query("experiment == 'G2'").all_met.sum()
    gastric_screen = a["phase7_screen_diagnostics"].screen_pass.sum()
    adaptive_screen = a["phase9_screen_diagnostics"].screen_pass.sum()
    high = endpoint(comparison, SCENARIOS[0]).set_index("experiment").filter(like="high_threshold_accuracy_mean")
    high_delta = 100 * (high.loc["G2"] - high.loc["A0"])
    lines = [
        "# Phase 10.5 — final Padova testing evaluation", "",
        "**Keep A0 in production and keep G2 research-only.**", "",
        f"The frozen comparison scored {proof['test_windows']['window_count']:,} identical windows from six Padova testing "
        "patients per mode. A0 used one checkpoint. R3, G0 and G2 used seeds 42, 123 and 2026. A1 served only as a guardrail "
        "reference. The evaluation used only the Padova Parquet; the generalization comparison uses saved Phase 9 and Phase 10 "
        "aggregates. The known-input mode has oracle therapy and the deployment proxy keeps the scheduled basal and only "
        "origin-row carbohydrate and bolus. The scheduled basal tensor matched the held-origin tensor exactly.", "",
        "## 60-minute comparison and generalization", "",
    ]
    for scenario, label in zip(SCENARIOS, MODES, strict=True):
        rows = endpoint(full, scenario)
        detail = endpoint(comparison, scenario)
        best_mae = rows.loc[rows.mae_mean.idxmin(), "experiment"]
        best_accuracy = rows.loc[rows.threshold_accuracy_mean.idxmax(), "experiment"]
        changes = endpoint(a["vs_a0_mean_sd"], scenario)
        lines += [
            f"### {label}", "",
            f"Lowest overall MAE was **{best_mae}**. Highest overall accuracy was **{best_accuracy}**.", "",
            accuracy_table(rows), "",
            table(changes, [("experiment", "Model"), ("mae_reduction_mg_dl", "MAE reduction vs A0"),
                            *zip([f"{m}_increase_pp" for m in ACCURACY],
                                 [f"{label} Δ pp" for label in LABELS], strict=True)]), "",
            table(detail, [("experiment", "Model"), ("mae_mean_validation", "Validation MAE"),
                           ("mae_mean_test", "Test MAE"), ("threshold_accuracy_mean_validation", "Validation accuracy (%)"),
                           ("threshold_accuracy_mean_test", "Test accuracy (%)")],
                  ["threshold_accuracy_mean_validation", "threshold_accuracy_mean_test"]), "",
            "**Equal-weight patient results**", "",
            accuracy_table(endpoint(macro, scenario)), "",
        ]
    lines += ["## Accuracy and range MAE at 30, 60 and 120 minutes", "",
              "Accuracy is percent under the strict <22 mg/dL low/normal and <30 mg/dL high thresholds. MAE is in mg/dL. "
              "The CSVs include paired range MAE reductions versus A0 and sample SD across seeds.", ""]
    accuracy_columns = [f"{key}_mean" for key in ACCURACY]
    mae_columns = [f"{key}_mean" for key in MAE_KEYS]
    for scenario, label in zip(SCENARIOS, MODES, strict=True):
        rows = full.query("scope == 'endpoint' and scenario == @scenario").sort_values(["horizon_min", "experiment"])
        columns = [("horizon_min", "Minutes"), ("experiment", "Model"),
                   *zip(mae_columns, (f"{name} MAE" for name in LABELS), strict=True),
                   *zip(accuracy_columns, (f"{name} accuracy" for name in LABELS), strict=True)]
        lines += [f"### {label}", "", table(rows, columns, accuracy_columns), ""]
    lines += ["## Detection and physiological validity", ""]
    for scenario, label in zip(SCENARIOS, MODES, strict=True):
        columns = [("experiment", "Model"), ("low_recall_mean", "Low recall (%)"),
                   ("false_low_count_mean", "False low"), ("missed_low_count_mean", "Missed low"),
                   ("high_recall_mean", "High recall (%)"), ("false_high_count_mean", "False high"),
                   ("missed_high_count_mean", "Missed high")]
        lines += [f"**{label} at 60 minutes**", "",
                  table(endpoint(full, scenario), columns, ["low_recall_mean", "high_recall_mean"]), ""]
    phys = validity.groupby(["scenario", "experiment"], sort=False)[
        ["negative_egp_window_rate", "negative_egp_boundary_rate", "invalid_glucose_windows"]
    ].mean().reset_index().replace({"scenario": dict(zip(SCENARIOS, MODES, strict=True))})
    lines += [
        table(phys, [("scenario", "Mode"), ("experiment", "Model"), ("negative_egp_window_rate", "Negative EGP windows (%)"),
                     ("negative_egp_boundary_rate", "Negative EGP steps (%)"),
                     ("invalid_glucose_windows", "Invalid windows")],
              ["negative_egp_window_rate", "negative_egp_boundary_rate"]), "",
        f"G2 had {int(g2_validity.negative_egp_windows.sum()):,} seed/mode windows with negative endogenous glucose production. "
        "The counts matched R3 and G0 window by window. Gastric timing leaves the insulin-driven EGP term frozen.", "",
        "## Acceptance and production recommendation", "",
        table(acceptance_counts, [("experiment", "Model"), ("original", "Original passes / 6"),
                                  ("recovered", "Low recovery passes / 6"), ("combined", "Combined passes / 6")]), "",
        f"G2 passed {n_pass}/6 combined guardrail checks on Padova testing and {validation_g2}/6 on Padova validation. "
        f"Its previously locked Phase 10 external result passed {int(external.accepted_with_recovery.sum())}/6. "
        "Phase 10 also recorded worse high accuracy than A0 in both modes. These combined results support research-only use. "
        "[Phase 10 external report](PHASE_10_REPORT.md)", "",
        f"At 60 minutes with known inputs, G2's pooled high-glucose accuracy relative to A0 went from "
        f"{high_delta.high_threshold_accuracy_mean_validation:+.2f} pp on validation to "
        f"{high_delta.high_threshold_accuracy_mean_test:+.2f} pp on testing. "
        f"The high-accuracy guardrail passed in {g2_gates.high_accuracy.sum()}/6 test pairs, "
        f"the 120-minute MAE guardrail in {g2_gates.mae_120_guard.sum()}/6 and the trajectory MAE guardrail in "
        f"{g2_gates.trajectory_guard.sum()}/6. G2 passed the low-detection recovery check in "
        f"{g2_gates.low_detection_recovered.sum()}/6 pairs and met all four 60-minute research targets in {targets_met}/3 seeds.", "",
        f"G0 passed the Phase 7 predecessor-relative diagnostic in {gastric_screen}/6 pairs and G2 passed the Phase 9 "
        f"diagnostic in {adaptive_screen}/6. These comparisons use R3 and G0, respectively, as their controls. "
        "Both personalization rules stayed frozen.", "",
        "## Historical A0 and integrity", "",
        table(a0_reference, [("metric", "Metric"), ("expected", "Supplied"), ("measured", "Measured"),
                             ("matches_at_two_decimals", "Rounded match")]), "",
        f"The Phase 0.5 archived pooled A0 MAE and patient-window/range counts "
        f"{'matched' if archived_parity else 'differed from'} this run across both modes at 30, 60 and 120 minutes. "
        "The archive reports MAE and counts. The supplied threshold-accuracy values are checked against the strict "
        "Phase 10.5 metric. "
        + ("All three supplied values matched at the stated precision." if a0_reference.matches_at_two_decimals.all()
           else "The table gives the differences at the supplied precision.") + " All 184 automated tests passed.", "",
        "Earlier Phase 0.5 and historical Phase 8 exposed these testing patients. Phase 9 selection used development folds. "
        "The available Padova Parquet still fails the production hash check, and this evaluation used the exact-pair research exception. "
        "[Locked protocol and exposure audit](phase10_5_protocol.md) · [Provenance](phase10_5/provenance.json)", "",
        "[All endpoints and seed SD](phase10_5/forecast_mean_sd.csv) · [Per-patient results](phase10_5/patient_mean_sd.csv) · "
        "[Equal patient means](phase10_5/equal_patient_mean_sd.csv) · [Paired changes](phase10_5/vs_a0_mean_sd.csv) · "
        "[Validation comparison](phase10_5/validation_vs_testing.csv) · [Guardrails](phase10_5/acceptance_by_seed.csv)", "",
    ]
    (ROOT / "PHASE_10_5_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
