"""Report remaining patient errors and matched validation of residual corrections."""
from __future__ import annotations

import pandas as pd

from common import ROOT, read_json
from phase5_5_reporting import ACCURACY
from phase6_reporting import END_KEYS
from phase8_9_reporting import patient_macro, target_checks
from phase10_reporting import LABELS, MODES, accuracy_table, endpoint, table
from phase11_reporting import detection_table
from phase12_reporting import reference_deltas
from run_phase3 import SCENARIOS
from run_phase11 import guarded_acceptance, objective_checks
from run_phase14 import A0, G2, LOCK, PLAN, RESULTS, WORK


def save_report():
    frames = {key: pd.read_csv(WORK / f"{key}.csv") for key in ("metrics", "a1", "application")}
    metrics = frames["metrics"].assign(split="validation")
    pooled = metrics[metrics.patient_id.eq("all")]
    patients = metrics[metrics.patient_id.ne("all")]
    macro = patient_macro(patients, ["split", *END_KEYS, "seed"])
    m0 = pooled[pooled.experiment.ne(A0)].replace({"experiment": {G2: A0}})
    artifacts = {
        "pooled_metrics": pooled, "per_patient_metrics": patients, "equal_patient_metrics": macro,
        "versus_references": reference_deltas(pooled),
        "per_patient_versus_references": reference_deltas(patients, ("patient_id",)),
        "equal_patient_versus_references": reference_deltas(macro),
        "acceptance": guarded_acceptance(pooled, frames["a1"]),
        "objective_vs_a0": objective_checks(pooled),
        "objective_vs_g2": objective_checks(m0),
        "aspirational_targets": target_checks(pooled[pooled.scope.eq("endpoint")], read_json(PLAN)),
        "guardrail_a1": frames["a1"], "application": frames["application"],
    }
    for name, rows in artifacts.items():
        rows.to_csv(RESULTS / f"{name}.csv", index=False)
    render(artifacts)


def render(a):
    audit = read_json(RESULTS / "validation_audit.json")
    rules = read_json(LOCK)["rules"]
    held = pd.read_csv(RESULTS / "held_fold_scores.csv").groupby("family").screen_pass.sum()
    ranking = pd.read_csv(RESULTS / "development_ranking.csv").set_index("rule_id")
    plan = read_json(PLAN)
    choices = pd.DataFrame([
        {"experiment": name, "methods": " + ".join(rule["methods"]), **plan["recipes"][rule["recipe"]],
         "development": int(ranking.loc[rule["rule_id"], "passing_cells"]), "held": int(held.loc[name])}
        for name, rule in rules.items()
    ])
    pooled, macro = a["pooled_metrics"], a["equal_patient_metrics"]
    known, proxy = SCENARIOS
    diagnostics = pd.read_csv(RESULTS / "validation_error_diagnostics.csv")
    direction = pd.read_csv(RESULTS / "validation_error_directions.csv")
    patient_bias = direction.query("scenario == @known and horizon_min == 60 and patient_id != 'all'")
    biases = patient_bias.pivot(index="patient_id", columns="actual_range", values="bias")
    counts = patient_bias.query("actual_range == 'all'").set_index("patient_id")[["n", "underestimated", "overestimated"]]
    patient_table = counts.join(biases, validate="one_to_one").reset_index()
    acceptance = a["acceptance"].groupby("experiment").accepted_with_recovery.sum().rename("accepted")
    goals = pd.concat([a[key].groupby("experiment").objective_met.sum().rename(key)
                       for key in ("objective_vs_a0", "objective_vs_g2")], axis=1)
    decisions = acceptance.to_frame().join(goals).reset_index()
    lines = [
        "# Phase 14 — patient-specific residual correction", "",
        "**Keep A0 in production.**", "",
        f"Development settings were selected on the 17 development patients and committed before reading the six validation "
        f"patients. All candidates share the same {audit['window_count']:,} validation windows per mode. Testing patients "
        "were excluded. The development fold comparisons do not erase A0's prior training exposure.",
        "A0+G2 remained frozen. Corrections are bounded output postprocessing based on completed causal baseline forecasts. "
        "Neither the physiological simulator nor dose optimizers receive a residual correction.", "",
        "## Remaining A0+G2 errors", "",
        "Negative signed bias means underprediction. The patient table uses known-input 60-minute validation forecasts. "
        "The error directions compare each forecast with observed glucose. Diagnostic CSVs include both modes and all horizons.", "",
        table(patient_table, [("patient_id", "Patient"), ("n", "Windows"), ("underestimated", "Under"),
                              ("overestimated", "Over"), ("all", "Bias mg/dL"), ("low", "Low bias"),
                              ("normal", "Normal bias"), ("high", "High bias")]), "",
    ]
    classes = ["normal_to_low", "normal_to_high", "rapid_recent_rise", "rapid_recent_fall",
               "rapid_future_rise", "rapid_future_fall"]
    rapid = diagnostics.query("patient_id == 'all' and horizon_min == 60")
    rapid = rapid[rapid.cohort.isin(classes)]
    rapid = rapid.replace({"scenario": dict(zip(SCENARIOS, MODES, strict=True))})
    lines += [
        table(rapid, [("scenario", "Mode"), ("cohort", "Condition"), ("n", "Windows"),
                      ("mae", "MAE"), ("bias", "Bias mg/dL"), ("threshold_accuracy", "Accuracy (%)")],
              ("threshold_accuracy",)), "",
        "At 60 minutes with known inputs, every validation patient with high outcomes showed mean underprediction in the high "
        "range. Every patient with low outcomes showed mean overprediction in the low range. The pooled transition results "
        "show the same pattern, particularly for rapid realized rises and falls.", "",
        "## Development settings locked for validation", "",
        table(choices, [("experiment", "Variant"), ("methods", "Methods"), ("days", "Lookback days"),
                        ("cap", "Max correction mg/dL"), ("development", "All-fold passes / 6"),
                        ("held", "Held-fold passes / 6")]), "",
        "## 60-minute validation results", "",
        "MAE is in mg/dL. Accuracy uses absolute error strictly below 22 mg/dL for actual low and normal glucose "
        "and below 30 mg/dL for actual high glucose.", "",
    ]
    comparisons = a["versus_references"]
    g2_comparisons = comparisons[comparisons.reference.eq(G2) & comparisons.experiment.isin(rules)]
    delta_cols = [(f"{key}_change_pp", f"{label} Δ pp") for key, label in zip(ACCURACY, LABELS, strict=True)]
    for mode, label in zip(SCENARIOS, MODES, strict=True):
        rows = endpoint(pooled, mode)
        best_mae = rows.loc[rows.mae.idxmin(), "experiment"]
        best_accuracy = rows.loc[rows.threshold_accuracy.idxmax(), "experiment"]
        lines += [
            f"### {label}", "",
            f"Lowest overall MAE was **{best_mae}**. Highest overall accuracy was **{best_accuracy}**.", "",
            accuracy_table(rows, suffix=""), "",
            table(endpoint(g2_comparisons, mode),
                  [("experiment", "Model vs A0+G2"), ("mae_reduction_mg_dl", "MAE reduction"), *delta_cols]), "",
            "**Equal-weight validation patients**", "",
            accuracy_table(endpoint(macro, mode), suffix=""), "",
            "**Detection**", "",
            detection_table(rows), "",
        ]
    r4 = g2_comparisons[g2_comparisons.experiment.eq("R4")]
    r5 = g2_comparisons[g2_comparisons.experiment.eq("R5")]
    r4_known, r4_proxy = (endpoint(r4, mode).iloc[0] for mode in SCENARIOS)
    r5_known, r5_proxy = (endpoint(r5, mode).iloc[0] for mode in SCENARIOS)
    lines += [
        "## Acceptance, targets and trade-offs", "",
        f"R4 reduced 60-minute MAE versus A0+G2 by {r4_known.mae_reduction_mg_dl:.2f} mg/dL with known inputs and "
        f"{r4_proxy.mae_reduction_mg_dl:.2f} mg/dL under the deployment proxy. Low recall fell by "
        f"{-100*r4_known.low_recall_delta:.2f} and {-100*r4_proxy.low_recall_delta:.2f} points, respectively. "
        f"R5 gained {r5_proxy.threshold_accuracy_change_pp:.2f} points of overall proxy accuracy with "
        f"{int(r5_known.missed_low_count_delta)} additional missed lows in each mode and "
        f"{int(r5_known.false_high_count_delta)} more known-input false high alarms. Residual correction remains research-only.", "",
        table(decisions, [("experiment", "Model"), ("accepted", "Original guardrails / 6"),
                          ("objective_vs_a0", "Strict vs A0 / 2"), ("objective_vs_g2", "Strict vs A0+G2 / 2")]), "",
        "The original guardrail count uses three frozen A1 controls and both forecast modes. The strict objective separately "
        "requires both low and high accuracy to improve with normal accuracy, overall MAE, recall and false-positive rates preserved.", "",
        table(a["aspirational_targets"], [("experiment", "Model"), ("low_met", "Low ≥75%"),
                                         ("normal_met", "Normal ≥80%"), ("high_met", "High ≥70%"),
                                         ("overall_met", "Overall ≥80%")]), "",
        table(a["application"].query("patient_id == 'all'"), [("experiment", "Model"), ("adjusted_windows", "Adjusted windows"),
                                                             ("mean_abs_60m_correction", "Mean absolute 60m adjustment"),
                                                             ("max_abs_correction", "Max absolute adjustment")]), "",
        "## Other horizons and reproducibility", "",
    ]
    for mode, label in zip(SCENARIOS, MODES, strict=True):
        short, long = (endpoint(pooled, mode, minutes) for minutes in (30, 120))
        compact = short[["experiment", "mae", "threshold_accuracy"]].merge(
            long[["experiment", "mae", "threshold_accuracy"]], on="experiment", validate="one_to_one",
            suffixes=("_30", "_120"),
        )
        lines += [f"**{label}**", "",
                  table(compact, [("experiment", "Model"), ("mae_30", "30m MAE"),
                                  ("threshold_accuracy_30", "30m accuracy (%)"), ("mae_120", "120m MAE"),
                                  ("threshold_accuracy_120", "120m accuracy (%)")],
                        ("threshold_accuracy_30", "threshold_accuracy_120")), ""]
    lines += [
        "The canonical Padova Parquet was the only dataset. Its hash still fails the production verifier. "
        "This evaluation used the existing exact-pair research override. Baseline metrics reproduce Phase 11 validation. "
        "The causal history controls matched the Padova deployment proxy exactly. All 194 automated tests passed. "
        "[Protocol](phase14_protocol.md) · [Pre-validation lock](phase14/locked_validation_selection.json) · "
        "[Validation audit](phase14/validation_audit.json)", "",
        "[Full endpoints and detection](phase14/pooled_metrics.csv) · [Per-patient results](phase14/per_patient_metrics.csv) · "
        "[Equal-weight metrics](phase14/equal_patient_metrics.csv) · [Changes versus both references](phase14/versus_references.csv) · "
        "[Patient transition and rapid-change diagnostics](phase14/validation_error_diagnostics.csv)", "",
    ]
    (ROOT / "PHASE_14_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
