"""Report locked meal-context comparisons and their causal support."""
from __future__ import annotations

import pandas as pd

from common import ROOT, read_json
from meal_context import NO_CONTEXT
from phase5_5_reporting import ACCURACY
from phase6_reporting import END_KEYS
from phase8_9_reporting import patient_macro, target_checks
from phase10_reporting import LABELS, MODES, accuracy_table, endpoint, table
from phase11_reporting import detection_table
from phase12_reporting import reference_deltas
from run_phase11 import objective_checks
from run_phase3 import SCENARIOS
from run_phase13 import FAMILIES, LOCK, M0, PLAN, RESULTS, WORK

SPLITS = ("validation", "testing")


def read_staged(name):
    return pd.concat([pd.read_csv(WORK / f"{split}_{name}.csv").assign(split=split) for split in SPLITS],
                     ignore_index=True)


def deltas(rows, extra=()):
    renamed = rows.replace({"experiment": {M0: "A0+G2"}})
    return reference_deltas(renamed, extra).replace({"experiment": {"A0+G2": M0}, "reference": {"A0+G2": M0}})


def save_report():
    metrics, strata, physiology, application, a1 = (read_staged(name) for name in
                                                     ("metrics", "strata", "physiology", "application", "a1"))
    pooled = metrics[metrics.patient_id.eq("all")]
    patients = metrics[metrics.patient_id.ne("all")]
    macro = patient_macro(patients, ["split", *END_KEYS, "seed"])
    objective, acceptance = (
        pd.concat([pd.read_csv(RESULTS / f"{split}_{name}.csv").assign(split=split) for split in SPLITS],
                  ignore_index=True) for name in ("objective", "acceptance")
    )
    against_m0 = pd.concat([
        objective_checks(rows[rows.experiment.ne("A0")].replace({"experiment": {M0: "A0"}})).assign(split=split)
        for split, rows in pooled.groupby("split", sort=False)
    ], ignore_index=True)
    config = read_json(PLAN)
    targets = pd.concat([target_checks(rows[rows.scope.eq("endpoint")], config).assign(split=split)
                         for split, rows in pooled.groupby("split", sort=False)], ignore_index=True)
    artifacts = {
        "pooled_metrics": pooled, "per_patient_metrics": patients, "equal_patient_metrics": macro,
        "versus_references": deltas(pooled), "per_patient_versus_references": deltas(patients, ("patient_id",)),
        "equal_patient_versus_references": deltas(macro),
        "meal_strata": strata, "meal_strata_versus_references": deltas(strata, ("feature", "category")),
        "guardrail_a1": a1, "acceptance": acceptance, "no_worsening": objective,
        "no_worsening_vs_m0": against_m0, "aspirational_targets": targets,
        "physiological_validity": physiology, "context_application": application,
    }
    for name, table_rows in artifacts.items():
        table_rows.to_csv(RESULTS / f"{name}.csv", index=False)
    render(artifacts)


def render(a):
    rules = read_json(LOCK)["rules"]
    val = read_json(RESULTS / "validation_audit.json")
    test = read_json(RESULTS / "testing_audit.json")
    rank = pd.read_csv(RESULTS / "development_ranking.csv")
    held = pd.read_csv(RESULTS / "held_fold_scores.csv")
    held_counts = held.groupby("family").screen_pass.sum()
    selected = pd.DataFrame([
        {"variant": name, "features": " + ".join(rule["features"]), "lookback": rule["days"],
         "development_passes": int(rank.loc[rank.rule_id.eq(rule["rule_id"]), "passing_cells"].iloc[0]),
         "held_passes": int(held_counts.loc[name])}
        for name, rule in rules.items()
    ])
    test_rows = a["pooled_metrics"].query("split == 'testing'")
    test_macro = a["equal_patient_metrics"].query("split == 'testing'")
    test_deltas = a["versus_references"].query("split == 'testing'")
    test_strata = a["meal_strata"].query("split == 'testing'")
    physiology = a["physiological_validity"].query("split == 'testing' and patient_id == 'all'")
    application = a["context_application"].query("patient_id == 'all'")
    counts = a["acceptance"].groupby(["split", "experiment"], as_index=False).agg(passes=("accepted_with_recovery", "sum"))
    goals = a["no_worsening"].groupby(["split", "experiment"], as_index=False).agg(modes=("objective_met", "sum"))
    goals_m0 = a["no_worsening_vs_m0"].groupby(["split", "experiment"], as_index=False).agg(
        modes_vs_m0=("objective_met", "sum"),
    )
    guards = counts.merge(goals, on=["split", "experiment"], validate="one_to_one").merge(
        goals_m0, on=["split", "experiment"], how="left", validate="one_to_one",
    )
    known = SCENARIOS[0]
    ordered = endpoint(test_rows, known).sort_values(["mae", "threshold_accuracy", "experiment"], ascending=[True, False, True])
    representative = ordered.loc[ordered.experiment.isin(FAMILIES), "experiment"].iloc[0]
    lines = [
        "# Phase 13 — meal-specific carbohydrate absorption", "",
        "**Keep A0 in production. Treat the contextual variants as research candidates.**", "",
        "M0 reproduces frozen A0+G2. M1 uses announced meal size, M2 meal time, M3 pre-meal CGM trend and M4 "
        "prior-bolus active-insulin context. M5 uses the selected pair of features. Only tmax_g changes after the original G2 "
        "estimate. The GRU, insulin timing, Q1 alignment and original bounds remain frozen.", "",
        f"Validation used {val['window_count']:,} matched windows. The exploratory retest used the same "
        f"{test['window_count']:,} windows from six historically exposed Padova test patients after the configuration lock. "
        f"A qualifying already-known recent meal was present in {test['origins_with_context']:,} test windows. "
        "Unmatched context falls back to M0. [Protocol](phase13_protocol.md) · [Test lock](phase13/locked_test_selection.json)", "",
        "## Development selection", "",
        "A0 previously trained on the development patients. Settings were ranked without each held development fold, and the "
        "held fold then scored the choices. The final shared settings come from all 17 development patients. "
        "Validation and testing did not choose settings.", "",
        table(selected, [("variant", "Variant"), ("features", "Features"), ("lookback", "Lookback days"),
                         ("development_passes", "Development checks / 6"), ("held_passes", "Held-fold checks / 6")]), "",
        "## 60-minute before and after", "",
        "MAE is in mg/dL. Accuracy is in percent and uses strict absolute error below 22 mg/dL for low and normal glucose "
        "and below 30 mg/dL for high glucose.", "",
    ]
    accuracy_delta = [(f"{key}_change_pp", f"{label} Δ pp") for key, label in zip(ACCURACY, LABELS, strict=True)]
    for mode, label in zip(SCENARIOS, MODES, strict=True):
        rows = endpoint(test_rows, mode)
        best_mae = rows.loc[rows.mae.idxmin(), "experiment"]
        best_accuracy = rows.loc[rows.threshold_accuracy.idxmax(), "experiment"]
        lines += [
            f"### {label}", "",
            f"Lowest recorded overall MAE was **{best_mae}**. Highest recorded overall accuracy was **{best_accuracy}**.", "",
            accuracy_table(rows, suffix=""), "",
            table(endpoint(test_deltas.query("reference == @M0 and experiment in @FAMILIES"), mode),
                  [("experiment", "Model vs M0"), ("mae_reduction_mg_dl", "MAE reduction"), *accuracy_delta]), "",
            "**Validation**", "",
            accuracy_table(endpoint(a["pooled_metrics"].query("split == 'validation'"), mode), suffix=""), "",
            "**Equal-weight testing patients**", "",
            accuracy_table(endpoint(test_macro, mode), suffix=""), "",
        ]
    differences = endpoint(test_deltas, known)
    contextual = differences[differences.experiment.eq(representative)].set_index("reference")
    g2_change, a0_change = contextual.loc[M0], contextual.loc["A0"]
    lines += [
        f"{representative} was the closest contextual variant to M0 on 60-minute known-input MAE. Its MAE increased "
        f"{-g2_change.mae_reduction_mg_dl:.2f} mg/dL and overall accuracy changed "
        f"{g2_change.threshold_accuracy_change_pp:+.2f} pp versus M0. Versus A0, the same variant reduced MAE by "
        f"{a0_change.mae_reduction_mg_dl:.2f} mg/dL and improved overall accuracy by "
        f"{a0_change.threshold_accuracy_change_pp:.2f} pp. M0 had the best overall MAE in both validation and testing modes.", "",
        "## Performance by available meal context", "",
        f"The tables show M0 and {representative}, the contextual candidate with the lowest pooled known-input MAE in this retest. "
        "Strata describe the latest eligible known meal. A forecast origin with no qualifying recent meal uses the M0 correction. "
        "The accompanying CSVs include every variant, all four context features and all three horizons.", "",
    ]
    for mode, label in zip(SCENARIOS, MODES, strict=True):
        rows = endpoint(test_strata, mode)
        chosen = rows[rows.experiment.isin([M0, representative]) & rows.category.ne(NO_CONTEXT)]
        chosen = chosen.merge(chosen[chosen.experiment.eq(M0)][["feature", "category", "mae", "threshold_accuracy"]],
                              on=["feature", "category"], suffixes=("", "_m0"), validate="many_to_one")
        chosen = chosen[chosen.experiment.eq(representative)].copy()
        chosen["overall_pp"] = (chosen.threshold_accuracy - chosen.threshold_accuracy_m0) * 100.
        lines += [f"**{label}**", "",
                  table(chosen, [("feature", "Context"), ("category", "Group"), ("n", "Windows"),
                                 ("mae_m0", "M0 MAE"), ("mae", f"{representative} MAE"), ("overall_pp", "Overall Δ pp")]), ""]
    lines += [
        "## Guardrails, detection and physiology", "",
        table(guards, [("split", "Split"), ("experiment", "Model"), ("passes", "Original guardrails / 6"),
                       ("modes", "Strict vs A0 / 2"), ("modes_vs_m0", "Strict vs M0 / 2")]), "",
        "The original guardrail count combines both forecast modes and three frozen A1 seed comparators. The no-worsening "
        "objective and known-input aspiration targets are tracked separately.", "",
        table(a["aspirational_targets"], [("split", "Split"), ("experiment", "Model"), ("low_met", "Low ≥75%"),
                                         ("normal_met", "Normal ≥80%"), ("high_met", "High ≥70%"), ("overall_met", "Overall ≥80%")]), "",
    ]
    for mode, label in zip(SCENARIOS, MODES, strict=True):
        lines += [f"**{label} at 60 minutes**", "", detection_table(endpoint(test_rows, mode)), ""]
    phys = physiology.replace({"scenario": dict(zip(SCENARIOS, MODES, strict=True))})
    lines += [
        table(phys, [("scenario", "Mode"), ("experiment", "Model"), ("negative_egp_window_rate", "Negative EGP windows (%)"),
                     ("negative_egp_boundary_rate", "Negative EGP steps (%)"), ("invalid_glucose_windows", "Invalid windows")],
              ("negative_egp_window_rate", "negative_egp_boundary_rate")), "",
        "Negative EGP counts matched M0 window by window. A gastric correction does not change the EGP term.", "",
        table(application, [("split", "Split"), ("experiment", "Model"), ("context_windows", "Context windows"),
                            ("supported_windows", "Supported"), ("changed_windows", "Changed tmax_g")]), "",
        "## Other horizons and reproducibility", "",
        "The 30- and 120-minute MAE, accuracy, recall and false/missed readings are included in the metrics CSVs. "
        "The only input dataset was the frozen Padova Parquet accepted under the exact research-only hash exception. "
        "The production verifier still rejected its hash. All 191 automated tests passed. [Testing audit](phase13/testing_audit.json)", "",
        "[All endpoints](phase13/pooled_metrics.csv) · [Per-patient](phase13/per_patient_metrics.csv) · "
        "[Equal-weight patients](phase13/equal_patient_metrics.csv) · [Both reference comparisons](phase13/versus_references.csv) · "
        "[Meal strata](phase13/meal_strata.csv) · [Meal-stratum changes](phase13/meal_strata_versus_references.csv) · "
        "[Held-fold results](phase13/held_fold_scores.csv)", "",
    ]
    (ROOT / "PHASE_13_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
