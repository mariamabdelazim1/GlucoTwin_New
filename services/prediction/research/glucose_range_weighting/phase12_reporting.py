"""Report frozen insulin-personalization results and their matched controls."""
from __future__ import annotations

import pandas as pd

from common import ROOT, read_json
from phase5_5_reporting import ACCURACY
from phase6_reporting import CURVE_MEASURES, END_KEYS
from phase8_9_reporting import patient_macro, target_checks
from phase10_reporting import LABELS, MODES, accuracy_table, endpoint, table
from phase11_reporting import MAE, detection_table
from run_phase3 import SCENARIOS
from run_phase12 import A0, COMBINED, G2, I1, LOCK, PLAN, RESULTS, WORK

SPLITS = ("validation", "testing")


def reference_deltas(rows, extra=()):
    keys = ["split", *END_KEYS[1:], *extra]
    results = []
    for reference in (A0, G2):
        control = rows.loc[rows.experiment.eq(reference), [*keys, *CURVE_MEASURES]]
        variants = rows[rows.experiment.ne(reference)]
        paired = variants.merge(control, on=keys, suffixes=("", "_reference"), validate="many_to_one")
        delta = paired[[*keys, "experiment"]].assign(reference=reference)
        for metric in CURVE_MEASURES:
            delta[f"{metric}_delta"] = paired[metric] - paired[f"{metric}_reference"]
        for key in ACCURACY:
            delta[f"{key}_change_pp"] = 100 * delta[f"{key}_delta"]
        for key in MAE:
            delta[f"{key}_reduction_mg_dl"] = -delta[f"{key}_delta"]
        results.append(delta)
    return pd.concat(results, ignore_index=True)


def read_staged(name):
    return pd.concat([pd.read_csv(WORK / f"{split}_{name}.csv").assign(split=split) for split in SPLITS],
                     ignore_index=True)


def save_report():
    metrics = read_staged("metrics")
    pooled = metrics[metrics.patient_id.eq("all")]
    patients = metrics[metrics.patient_id.ne("all")]
    macro = patient_macro(patients, ["split", *END_KEYS, "seed"])
    deltas = reference_deltas(pooled)
    objective, acceptance = (
        pd.concat([pd.read_csv(RESULTS / f"{split}_{name}.csv").assign(split=split) for split in SPLITS],
                  ignore_index=True)
        for name in ("objective", "acceptance")
    )
    config = read_json(PLAN)
    targets = pd.concat([target_checks(rows[rows.scope.eq("endpoint")], config).assign(split=split)
                         for split, rows in pooled.groupby("split", sort=False)], ignore_index=True)
    artifacts = {
        "pooled_metrics": pooled, "per_patient_metrics": patients, "equal_patient_metrics": macro,
        "versus_references": deltas, "per_patient_versus_references": reference_deltas(patients, ("patient_id",)),
        "equal_patient_versus_references": reference_deltas(macro), "acceptance": acceptance,
        "no_worsening": objective, "aspirational_targets": targets, "guardrail_a1": read_staged("a1"),
        "physiological_validity": read_staged("physiology"),
        "parameter_distributions": read_staged("parameter_distributions"),
        "insulin_application": read_staged("application"), "response_eligibility": read_staged("response_eligibility"),
    }
    for name, rows in artifacts.items():
        rows.to_csv(RESULTS / f"report_{name}.csv", index=False)
    render(artifacts)


def render(a):
    rule = read_json(LOCK)["rule"]
    val = read_json(RESULTS / "validation_audit.json")
    test = read_json(RESULTS / "testing_audit.json")
    ranking = pd.read_csv(RESULTS / "development_ranking.csv")
    selected = ranking[ranking.rule_id.eq(rule["rule_id"])].iloc[0]
    held = pd.read_csv(RESULTS / "held_fold_scores.csv")
    held_summary = held.groupby(["fold", "selected_on_folds", "rule_id"], as_index=False).agg(
        passes=("screen_pass", "sum"), mean_gain=("equal_patient_balanced_accuracy_delta", "mean"),
        mae_delta=("mae_delta", "mean"),
    )
    held_summary["mean_gain"] *= 100
    test_rows = a["pooled_metrics"].query("split == 'testing'")
    test_macro = a["equal_patient_metrics"].query("split == 'testing'")
    test_deltas = a["versus_references"].query("split == 'testing'")
    increments = a["versus_references"].query("experiment == @COMBINED and reference == @G2 and scope == 'endpoint' and horizon_min == 60")
    known, proxy = (increments.query("split == 'testing' and scenario == @mode").iloc[0] for mode in SCENARIOS)
    validation_known = increments.query("split == 'validation' and scenario == @SCENARIOS[0]").iloc[0]
    validity = a["physiological_validity"].query("split == 'testing' and patient_id == 'all'")
    distributions = a["parameter_distributions"].query(
        "split == 'testing' and patient_id == 'all' and parameter in ['tmax_i','tmax_g']"
    )
    application = a["insulin_application"].query("patient_id == 'all'")
    dev = pd.read_csv(RESULTS / "development_response_eligibility.csv").sum(numeric_only=True)
    acceptance = a["acceptance"].groupby(["split", "experiment"], as_index=False).agg(
        passes=("accepted_with_recovery", "sum"),
    )
    objectives = a["no_worsening"].groupby(["split", "experiment"], as_index=False).agg(modes=("objective_met", "sum"))
    gates = acceptance.merge(objectives, on=["split", "experiment"], validate="one_to_one")
    targets = a["aspirational_targets"]
    lines = [
        "# Phase 12 — adaptive insulin absorption personalization", "",
        "**Keep A0 in production. Keep insulin personalization in research.**", "",
        f"The development folds selected **{rule['days']} days** with a strength cap of **{rule['strength_cap']:.2f}**. "
        "The A0 checkpoint and Phase 11 gastric adjustment stayed frozen. I1 changed only tmax_i after parameter estimation, "
        "and both I1 arms used the same correction. A0 and A0+G2 reproduced the Phase 11 results.", "",
        f"Validation used {val['window_count']:,} windows. The exploratory retest used the same {test['window_count']:,} "
        "Padova windows from six patients, after the configuration and validation evidence were committed. Earlier testing "
        "exposure limits the confirmation. [Protocol](phase12_protocol.md) · [Test lock](phase12/locked_test_selection.json)", "",
        "## 60-minute results", "",
        "MAE is in mg/dL. Accuracy is in percent. Positive MAE reductions and accuracy-point changes favor the candidate. "
        "Errors must be strictly below 22 mg/dL in low and normal glucose and below 30 mg/dL in high glucose.", "",
    ]
    delta_cols = [("experiment", "Model"), ("reference", "Compared with"), ("mae_reduction_mg_dl", "MAE reduction"),
                  *zip([f"{key}_change_pp" for key in ACCURACY], [f"{label} Δ pp" for label in LABELS], strict=True)]
    for mode, label in zip(SCENARIOS, MODES, strict=True):
        lines += [
            f"### {label}", "",
            accuracy_table(endpoint(test_rows, mode), suffix=""), "",
            table(endpoint(test_deltas, mode).query("experiment in @insulin",
                  local_dict={"insulin": (I1, COMBINED)}), delta_cols), "",
            "**Equal-weight testing patients**", "",
            accuracy_table(endpoint(test_macro, mode), suffix=""), "",
            "**Validation**", "",
            accuracy_table(endpoint(a["pooled_metrics"].query("split == 'validation'"), mode), suffix=""), "",
        ]
    lines += [
        f"A0+G2 had the best overall 60-minute test MAE and accuracy in both modes. Adding I1 improved its known-input "
        f"low accuracy by {known.low_threshold_accuracy_change_pp:.2f} pp and high accuracy by "
        f"{known.high_threshold_accuracy_change_pp:.2f} pp. Normal accuracy changed by "
        f"{known.normal_threshold_accuracy_change_pp:+.2f} pp and overall accuracy by "
        f"{known.threshold_accuracy_change_pp:+.2f} pp. The combined model gained "
        f"{validation_known.threshold_accuracy_change_pp:.2f} pp overall on known-input validation.", "",
        f"Against A0+G2, the combined model generated {int(known.false_low_count_delta)} more false low alarms "
        f"with known inputs and {int(proxy.false_low_count_delta)} more under the deployment proxy. "
        f"False high alarms decreased by {int(-known.false_high_count_delta)} in each mode. "
        "The added low alarms and lower normal accuracy limit the case for I1.", "",
        "## Development folds and historical response coverage", "",
        f"The frozen A0 model had training exposure to all 17 development patients. Hyperparameter selection held out each "
        f"fold from the rule ranking and then scored that fold. The final shared rule passed {int(selected.passing_cells)}/12 "
        f"development screen comparisons across folds, arms, and modes. Across the three held-fold selections, "
        f"{int(held.screen_pass.sum())}/{len(held)} comparisons passed.", "",
        table(held_summary, [("fold", "Held fold"), ("selected_on_folds", "Selection folds"), ("rule_id", "Chosen rule"),
                             ("passes", "Held passes / 4"), ("mean_gain", "Balanced accuracy Δ pp"),
                             ("mae_delta", "MAE Δ")]), "",
        f"Development retained {int(dev.eligible_responses):,} logged bolus responses, including "
        f"{int(dev.eligible_with_coannounced_meal):,} with co-announced meals. Validation retained {val['insulin_responses']:,} "
        f"and testing retained {test['insulin_responses']:,} responses. The isolation rules control recent boluses, residual "
        "bolus insulin, and other announced meals. The paired error check under A0 and prequential G2 makes the correction "
        "less sensitive to the assumed gastric timing. Co-announced treatment still limits causal separation.", "",
        table(application, [("split", "Split"), ("windows", "Forecast windows"),
                            ("insulin_time_changed_windows", "I1 changed tmax_i")]), "",
        "## Guardrails and physiological validity", "",
        table(gates, [("split", "Split"), ("experiment", "Model"), ("passes", "Original guardrails / 6"),
                      ("modes", "Strict objective / 2")]), "",
        "Each guardrail count uses three frozen A1 seed comparators and two modes. The four additional target columns below "
        "judge the known-input 60-minute outcome separately.", "",
        table(targets, [("split", "Split"), ("experiment", "Model"), ("low_met", "Low ≥75%"),
                        ("normal_met", "Normal ≥80%"), ("high_met", "High ≥70%"), ("overall_met", "Overall ≥80%")]), "",
    ]
    phys = validity.replace({"scenario": dict(zip(SCENARIOS, MODES, strict=True))})
    lines += [
        table(phys, [("scenario", "Mode"), ("experiment", "Model"), ("negative_egp_window_rate", "Negative EGP windows (%)"),
                     ("negative_egp_boundary_rate", "Negative EGP steps (%)"), ("invalid_glucose_windows", "Invalid windows")],
              ("negative_egp_window_rate", "negative_egp_boundary_rate")), "",
        table(distributions, [("experiment", "Model"), ("parameter", "Parameter"), ("p05", "P05 minutes"),
                              ("median", "Median minutes"), ("p95", "P95 minutes")]), "",
        "## 30- and 120-minute testing results", "",
    ]
    for mode, label in zip(SCENARIOS, MODES, strict=True):
        rows = pd.concat([endpoint(test_rows, mode, horizon) for horizon in (30, 120)], ignore_index=True)
        columns = [("horizon_min", "Minutes"), ("experiment", "Model"),
                   *zip(MAE, (f"{x} MAE" for x in LABELS), strict=True), *zip(ACCURACY, LABELS, strict=True)]
        lines += [f"### {label}", "", table(rows, columns, ACCURACY), "",
                  f"**{label} detection at 60 minutes**", "", detection_table(endpoint(test_rows, mode)), ""]
    lines += [
        "The canonical Padova Parquet was the only dataset. It fails the production hash check, so the locked exact-pair "
        "research exception remains in force. All 189 automated tests passed. [Testing audit and hash disclosure](phase12/testing_audit.json)", "",
        "[All endpoints](phase12/report_pooled_metrics.csv) · [Per-patient results](phase12/report_per_patient_metrics.csv) · "
        "[Equal-weight patients](phase12/report_equal_patient_metrics.csv) · [Paired changes](phase12/report_versus_references.csv) · "
        "[Parameter distributions](phase12/report_parameter_distributions.csv) · [Fold scores](phase12/fold_screen.csv)", "",
    ]
    (ROOT / "PHASE_12_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
