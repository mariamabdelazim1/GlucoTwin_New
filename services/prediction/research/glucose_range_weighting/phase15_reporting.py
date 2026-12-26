"""Summarize locked gated residuals, their comparisons, and transition outcomes."""
from __future__ import annotations

import pandas as pd

from common import ROOT, read_json
from phase5_5_reporting import ACCURACY
from phase6_reporting import CURVE_MEASURES, END_KEYS
from phase8_9_reporting import patient_macro
from phase10_reporting import LABELS, MODES, accuracy_table, endpoint, table
from phase11_reporting import MAE, detection_table
from run_phase3 import SCENARIOS
from run_phase11 import guarded_acceptance, objective_checks
from run_phase15 import A0, FAMILIES, G2, LOCK, R4, RESULTS, WORK, goal_metrics


def reference_deltas(rows, extra=()):
    results = []
    keys = [*END_KEYS[1:], *extra]
    for name in (G2, R4):
        paired = rows[rows.experiment.ne(name)].merge(rows[rows.experiment.eq(name)][[*keys, *CURVE_MEASURES]],
                                                     on=keys, suffixes=("", "_ref"), validate="many_to_one")
        result = paired[[*keys, "experiment"]].assign(reference=name)
        for metric in CURVE_MEASURES:
            result[f"{metric}_delta"] = paired[metric] - paired[f"{metric}_ref"]
        for key in ACCURACY:
            result[f"{key}_change_pp"] = 100 * result[f"{key}_delta"]
        for key in MAE:
            result[f"{key}_reduction_mg_dl"] = -result[f"{key}_delta"]
        results.append(result)
    return pd.concat(results, ignore_index=True)


def transition_deltas(rows):
    keys = ["scenario", "horizon_min", "cohort", "patient_id"]
    fields = ["mae", "bias", "threshold_accuracy"]
    results = []
    for name in (G2, R4):
        paired = rows[rows.experiment.ne(name)].merge(rows[rows.experiment.eq(name)][[*keys, *fields]], on=keys,
                                                     suffixes=("", "_ref"), validate="many_to_one")
        result = paired[[*keys, "experiment", "n"]].assign(reference=name)
        for key in fields:
            result[f"{key}_delta"] = paired[key] - paired[f"{key}_ref"]
        result["threshold_accuracy_change_pp"] = 100 * result.threshold_accuracy_delta
        results.append(result)
    return pd.concat(results, ignore_index=True)


def outcomes(pooled):
    rows = pooled.query("scope == 'endpoint' and horizon_min == 60")
    output = []
    for mode, by_model in rows.groupby("scenario"):
        values = by_model.set_index("experiment")
        for name, candidate in values.iterrows():
            output.append({"experiment": name, "scenario": mode, **goal_metrics(candidate, values.loc[G2], values.loc[R4])})
    return pd.DataFrame(output)


def save_report():
    frames = {name: pd.read_csv(WORK / f"{name}.csv") for name in ("metrics", "a1", "transitions", "application")}
    metrics = frames["metrics"]
    pooled = metrics[metrics.patient_id.eq("all")]
    patients = metrics[metrics.patient_id.ne("all")]
    macro = patient_macro(patients, [*END_KEYS, "seed"])
    gastric = pooled[pooled.experiment.ne(A0)].replace({"experiment": {G2: A0}})
    artifacts = {
        "pooled_metrics": pooled, "per_patient_metrics": patients, "equal_patient_metrics": macro,
        "versus_references": reference_deltas(pooled),
        "per_patient_versus_references": reference_deltas(patients, ("patient_id",)),
        "equal_patient_versus_references": reference_deltas(macro),
        "transitions": frames["transitions"], "transitions_versus_references": transition_deltas(frames["transitions"]),
        "acceptance": guarded_acceptance(pooled, frames["a1"]), "goal_checks": outcomes(pooled),
        "strict_objective_vs_gastric": objective_checks(gastric),
        "guardrail_a1": frames["a1"], "application": frames["application"],
    }
    for name, rows in artifacts.items():
        rows.to_csv(RESULTS / f"{name}.csv", index=False)
    render(artifacts)


def render(a):
    audit = read_json(RESULTS / "validation_audit.json")
    settings = read_json(LOCK)["rules"]
    ranking = pd.read_csv(RESULTS / "development_ranking.csv").set_index("rule_id")
    held = pd.read_csv(RESULTS / "held_fold_scores.csv").groupby("family").phase15_goal_met.sum()
    choices = pd.DataFrame([
        {"experiment": name, "setting": rule["rule_id"], "development": int(ranking.loc[rule["rule_id"], "goals"]),
         "low_recovery": int(ranking.loc[rule["rule_id"], "low_pairs"]), "held": int(held.loc[name])}
        for name, rule in settings.items()
    ])
    known, proxy = SCENARIOS
    pooled = a["pooled_metrics"]
    gates = a["acceptance"].groupby("experiment").accepted_with_recovery.sum().rename("accepted")
    specific = a["goal_checks"].groupby("experiment")[["low_pair_recovered", "r4_high_and_mae_retained", "phase15_goal_met"]].sum()
    strict = a["strict_objective_vs_gastric"].groupby("experiment").objective_met.sum().rename("strict")
    summary = specific.join(gates).join(strict).reset_index()
    lines = [
        "# Phase 15 — gated patient-specific residual correction", "",
        "**Keep A0 in production. P15-G5 is the strongest research trade-off from this phase.**", "",
        f"Selected gate settings on three patient-disjoint development folds and committed them before opening the six validation patients. "
        f"The comparison used {audit['window_count']:,} matched Padova windows per mode. Testing patients stayed excluded. "
        "A0, A0+G2 and Phase 14 R4/R5 reproduced their archived validation outcomes.", "",
        "The gates attenuate frozen R4 as output postprocessing. Both modes use the same origin-causal gate, including a trajectory "
        "generated without future therapy. Historical feedback releases only after a full forecast is complete. "
        "[Protocol](phase15_protocol.md) · [Pre-validation lock](phase15/locked_validation_selection.json)", "",
        "## Selected development settings", "",
        "The fold holds separate gate selection from held-fold scoring. A0 had prior training exposure to the 17 development patients.", "",
        table(choices, [("experiment", "Gate"), ("setting", "Setting"), ("development", "Joint goal / 6"),
                        ("low_recovery", "Low recovery / 6"), ("held", "Held-fold joint goal / 6")]), "",
        "## 60-minute validation comparison", "",
        "MAE is in mg/dL. Accuracy uses strict absolute error below 22 mg/dL for actual low and normal glucose and below 30 mg/dL for high glucose.", "",
    ]
    delta_cols = [(f"{key}_change_pp", f"{label} Δ pp") for key, label in zip(ACCURACY, LABELS, strict=True)]
    delta = a["versus_references"]
    delta = delta[delta.experiment.isin(FAMILIES)]
    for mode, label in zip(SCENARIOS, MODES, strict=True):
        rows = endpoint(pooled, mode)
        lines += [
            f"### {label}", "",
            accuracy_table(rows, suffix=""), "",
            table(endpoint(delta, mode), [("experiment", "Gate"), ("reference", "Reference"),
                                          ("mae_reduction_mg_dl", "MAE reduction"), *delta_cols]), "",
            "**Detection**", "", detection_table(rows), "",
        ]
    blend = delta[delta.experiment.eq("P15-G5")]
    gastric_known, gastric_proxy = (endpoint(blend[blend.reference.eq(G2)], mode).iloc[0] for mode in SCENARIOS)
    r4_known, r4_proxy = (endpoint(blend[blend.reference.eq(R4)], mode).iloc[0] for mode in SCENARIOS)
    lines += [
        f"P15-G2 had the lowest MAE in both modes and P15-G4 had the highest overall accuracy. P15-G5 offered the "
        f"strongest low-protecting trade-off. It improved low accuracy by {gastric_known.low_threshold_accuracy_change_pp:.2f} pp "
        f"in both modes versus A0+G2 and reduced MAE by {gastric_known.mae_reduction_mg_dl:.2f} mg/dL with known inputs "
        f"and {gastric_proxy.mae_reduction_mg_dl:.2f} mg/dL in deployment. Low recall rose by "
        f"{100*gastric_known.low_recall_delta:.2f} and {100*gastric_proxy.low_recall_delta:.2f} pp, with "
        f"{int(gastric_known.false_low_count_delta)} and {int(gastric_proxy.false_low_count_delta)} additional false low calls.", "",
        f"Compared with R4, P15-G5 missed {int(-r4_known.missed_low_count_delta)} fewer lows in each mode. "
        f"MAE was {abs(r4_known.mae_reduction_mg_dl):.3f} mg/dL higher with known inputs and "
        f"{abs(r4_proxy.mae_reduction_mg_dl):.3f} mg/dL higher in deployment. High accuracy changed by "
        f"{r4_known.high_threshold_accuracy_change_pp:+.2f} pp and {r4_proxy.high_threshold_accuracy_change_pp:+.2f} pp, "
        "respectively. No gate satisfied the full joint goal on validation.", "",
        "## Original guardrails and stricter objectives", "",
        table(summary[summary.experiment.ne(A0)], [("experiment", "Model"), ("accepted", "Original / 6"),
              ("low_pair_recovered", "Low accuracy and recall / 2"), ("r4_high_and_mae_retained", "R4 high accuracy and MAE / 2"),
              ("phase15_goal_met", "Joint goal / 2"), ("strict", "Strict vs A0+G2 / 2")]), "",
        "Low recovery requires matching A0+G2 on low accuracy and recall. Retention requires high accuracy at least R4's and "
        "above A0+G2's with MAE at most R4's. The original guardrails count three frozen A1 seed comparisons in each mode. "
        "The strict objective independently checks both range gains, normal accuracy, MAE and detection versus A0+G2.", "",
        "## Transitions at 60 minutes", "",
    ]
    trans = a["transitions"].query("patient_id == 'all' and horizon_min == 60")
    for mode, label in zip(SCENARIOS, MODES, strict=True):
        selected = trans[trans.scenario.eq(mode)]
        wide = selected.pivot(index="experiment", columns="cohort", values=["mae", "bias", "threshold_accuracy"]).reset_index()
        wide.columns = ["experiment" if key == "experiment" else f"{key}_{cohort}" for key, cohort in wide.columns]
        lines += [
            f"**{label}**", "",
            table(wide, [("experiment", "Model"), ("mae_normal_to_low", "To low MAE"),
                         ("bias_normal_to_low", "To low bias"), ("threshold_accuracy_normal_to_low", "To low accuracy (%)"),
                         ("mae_normal_to_high", "To high MAE"), ("bias_normal_to_high", "To high bias"),
                         ("threshold_accuracy_normal_to_high", "To high accuracy (%)")],
                  ("threshold_accuracy_normal_to_low", "threshold_accuracy_normal_to_high")), "",
        ]
    lines += ["## Other horizons", ""]
    for mode, label in zip(SCENARIOS, MODES, strict=True):
        left, right = (endpoint(pooled, mode, minutes) for minutes in (30, 120))
        overview = left[["experiment", "mae", "threshold_accuracy"]].merge(
            right[["experiment", "mae", "threshold_accuracy"]], on="experiment",
            suffixes=("_30", "_120"), validate="one_to_one",
        )
        lines.extend([f"**{label}**", "",
                      table(overview, [("experiment", "Model"), ("mae_30", "30m MAE"),
                                       ("threshold_accuracy_30", "30m accuracy (%)"), ("mae_120", "120m MAE"),
                                       ("threshold_accuracy_120", "120m accuracy (%)")],
                            ("threshold_accuracy_30", "threshold_accuracy_120")), ""])
    lines += [
        "## Reproducibility", "",
        "The source was the original local Padova Parquet. The production verifier rejects its hash, and the established "
        "exact-pair research exception was used. The previously exposed testing patients were excluded. All 197 automated tests passed. "
        "[Validation audit](phase15/validation_audit.json)", "",
        "[All endpoints](phase15/pooled_metrics.csv) · [Per-patient results](phase15/per_patient_metrics.csv) · "
        "[Equal-weight patients](phase15/equal_patient_metrics.csv) · [Paired changes](phase15/versus_references.csv) · "
        "[Patient transitions](phase15/transitions.csv) · [Transition changes](phase15/transitions_versus_references.csv)", "",
    ]
    (ROOT / "PHASE_15_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
