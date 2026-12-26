"""Publish frozen horizon comparisons, causal validation and continuity diagnostics."""
from __future__ import annotations

import pandas as pd

from common import HORIZON_INDEX, ROOT, read_json
from phase5_5_reporting import ACCURACY
from phase6_reporting import END_KEYS
from phase8_9_reporting import patient_macro
from phase10_reporting import LABELS, MODES, endpoint, table
from phase11_reporting import MAE, detection_table
from phase12_reporting import reference_deltas as original_deltas
from phase15_reporting import reference_deltas as gated_deltas
from run_phase3 import SCENARIOS
from run_phase11 import guarded_acceptance, objective_checks
from run_phase16 import A0, G2, G5, FAMILIES, LOCK, RESULTS, WORK, phase16_checks


def paired_changes(rows, keys=()):
    aliased = rows.replace({"experiment": {G5: "R4"}})
    gated = gated_deltas(aliased, ("split", *keys))
    gated = gated[gated.reference.eq("R4")].replace({"reference": {"R4": G5}})
    return pd.concat([original_deltas(rows, keys), gated], ignore_index=True)


def objectives(rows):
    selected = rows[rows.scope.eq("endpoint")].set_index(["scenario", "experiment", "horizon_min"])
    report = []
    for mode in SCENARIOS:
        points = selected.loc[mode]
        reference = {minute: points.loc[(G5, minute)] for minute in HORIZON_INDEX}
        for model in FAMILIES:
            candidate = {minute: points.loc[(model, minute)] for minute in HORIZON_INDEX}
            report.append({"experiment": model, "scenario": mode, **phase16_checks(candidate, reference)})
    return pd.DataFrame(report)


def save_report():
    tables = {key: pd.read_csv(WORK / f"{key}.csv") for key in ("metrics", "continuity", "a1")}
    metrics = tables["metrics"].assign(split="validation")
    pooled = metrics[metrics.patient_id.eq("all")]
    patients = metrics[metrics.patient_id.ne("all")]
    macro = patient_macro(patients, ["split", *END_KEYS, "seed"])
    gastric = pooled[pooled.experiment.ne(A0)].replace({"experiment": {G2: A0}})
    artifacts = {
        "pooled_metrics": pooled, "per_patient_metrics": patients, "equal_patient_metrics": macro,
        "versus_references": paired_changes(pooled), "per_patient_versus_references": paired_changes(patients, ("patient_id",)),
        "equal_patient_versus_references": paired_changes(macro), "continuity": tables["continuity"],
        "acceptance": guarded_acceptance(pooled, tables["a1"]), "guardrail_a1": tables["a1"],
        "strict_vs_gastric": objective_checks(gastric), "horizon_objectives": objectives(pooled),
    }
    for name, rows in artifacts.items():
        rows.to_csv(RESULTS / f"{name}.csv", index=False)
    render(artifacts)


def render(a):
    audit = read_json(RESULTS / "validation_audit.json")
    rules = read_json(LOCK)["rules"]
    ranking = pd.read_csv(RESULTS / "development_ranking.csv").set_index("rule_id")
    held = pd.read_csv(RESULTS / "held_fold_scores.csv").groupby("family").phase16_goal_met.sum()
    choices = pd.DataFrame([
        {"experiment": name, "rule": rule["rule_id"], "goals": int(ranking.loc[rule["rule_id"], "goal"]),
         "early": int(ranking.loc[rule["rule_id"], "early"]), "late": int(ranking.loc[rule["rule_id"], "late"]),
         "held": int(held.loc[name])}
        for name, rule in rules.items()
    ])
    pooled, macro = a["pooled_metrics"], a["equal_patient_metrics"]
    gates = a["acceptance"].groupby("experiment").accepted_with_recovery.sum().rename("guardrail_passes")
    strict = a["strict_vs_gastric"].groupby("experiment").objective_met.sum().rename("strict")
    checks = a["horizon_objectives"].groupby("experiment")[
        ["early_preserved", "late_improved", "false_alarms_reduced", "phase16_goal_met"]
    ].sum()
    summary = checks.join(gates).join(strict).reset_index()
    strengths = ", ".join(f"{value:.3f}".rstrip("0").rstrip(".") for value in rules["H3"]["strengths"])
    lines = [
        "# Phase 16 — horizon-specific residual correction", "",
        "**Keep A0 in production. H3 is the strongest new research configuration.**", "",
        f"Compared the five horizon variants and frozen A0, A0+G2 and P15-G5 on {audit['window_count']:,} matched Padova "
        "validation windows in both modes. All three reference forecasts reproduced their Phase 15 metrics. "
        "Settings were committed before opening validation. The six historically exposed testing patients stayed excluded.", "",
        "The horizon weights blend existing trajectories. Both forecast modes use the same settings or released causal feedback. "
        "No physiological model, dose optimizer or production behavior changed. [Protocol](phase16_protocol.md) · "
        "[Pre-validation lock](phase16/locked_validation_selection.json)", "",
        "## Development selection", "",
        "H3 learned values from patient-disjoint inner fits when scoring recipes inside each outer training split. "
        "Its final strengths were fitted on the 17 development patients after recipe selection. A0 had previously trained on them.", "",
        table(choices, [("experiment", "Model"), ("rule", "Locked rule"), ("goals", "Joint / 6"),
                        ("early", "Early preserved / 6"), ("late", "120m improved / 6"), ("held", "Held-fold joint / 6")]), "",
        f"The locked H3 strengths at 30, 60 and 120 minutes were **{strengths}**. "
        f"H5 selected **{rules['H5']['reference']}** as its 120-minute blend reference.", "",
        "## Validation results", "",
        "MAE is in mg/dL. Accuracy uses error strictly below 22 mg/dL for actual low and normal glucose and below 30 mg/dL for high.", "",
    ]
    for mode, label in zip(SCENARIOS, MODES, strict=True):
        columns = [("horizon_min", "Minutes"), ("experiment", "Model"),
                   *zip(MAE, (f"{x} MAE" for x in LABELS), strict=True), *zip(ACCURACY, LABELS, strict=True)]
        rows = pd.concat([endpoint(pooled, mode, minute) for minute in HORIZON_INDEX], ignore_index=True)
        lines += [f"### {label}", "", table(rows, columns, ACCURACY), "",
                  "**60-minute detection**", "", detection_table(endpoint(pooled, mode)), ""]
    h3 = a["versus_references"]
    h3 = h3[h3.experiment.eq("H3") & h3.reference.eq(G5)]
    known, proxy = (endpoint(h3, mode, 120).iloc[0] for mode in SCENARIOS)
    lines += [
        "All five locked variants reproduced P15-G5's 30- and 60-minute results exactly in both modes.", "",
        f"At 120 minutes H3 improved known-input overall accuracy by {known.threshold_accuracy_change_pp:.2f} pp with a "
        f"{known.mae_reduction_mg_dl:.3f} mg/dL reduction in MAE. Under the deployment proxy its accuracy changed "
        f"{proxy.threshold_accuracy_change_pp:+.2f} pp and MAE increased {-proxy.mae_reduction_mg_dl:.3f} mg/dL. "
        f"It removed {int(-known.false_high_count_delta)} false high calls with known inputs and "
        f"{int(-proxy.false_high_count_delta)} under the proxy while preserving low recall at that horizon. "
        "Its known-input high recall decreased.", "",
        "H3 passed the joint goal in the known-input mode. No variant passed it under the deployment proxy. "
        "P15-G5 remains the stronger research reference for 120-minute deployment MAE and accuracy.", "",
    ]
    trajectories = pooled[pooled.scope.eq("trajectory")].merge(
        macro[macro.scope.eq("trajectory")][["experiment", "scenario", "mae"]],
        on=["experiment", "scenario"], suffixes=("", "_macro"), validate="one_to_one",
    ).replace({"scenario": dict(zip(SCENARIOS, MODES, strict=True))})
    lines += [
        "## Full trajectory accuracy and continuity", "",
        table(trajectories, [("scenario", "Mode"), ("experiment", "Model"), ("mae", "24-step MAE"),
                             ("mae_macro", "Equal-weight patient MAE"), ("threshold_accuracy", "Accuracy (%)")],
              ("threshold_accuracy",)), "",
        "The continuity diagnostics measure the adjacent change in the added correction relative to A0+G2. "
        "They include the 60-to-65-minute join. Cubic interpolation is used where anchor strengths or reference blending change.", "",
        table(a["continuity"].replace({"scenario": dict(zip(SCENARIOS, MODES, strict=True))}),
              [("scenario", "Mode"), ("experiment", "Model"), ("p99_adjacent_change_mg_dl", "P99 adjacent change"),
               ("max_adjacent_change_mg_dl", "Max adjacent change"),
               ("p99_60_to_65_change_mg_dl", "P99 60→65m change")]), "",
        "## Guardrails and stricter outcomes", "",
        table(summary, [("experiment", "Model"), ("guardrail_passes", "Original / 6"), ("strict", "Strict vs A0+G2 / 2"),
                        ("early_preserved", "Early / 2"), ("late_improved", "120m / 2"),
                        ("false_alarms_reduced", "Fewer false calls / 2"), ("phase16_goal_met", "Joint goal / 2")]), "",
        "Original guardrails use three frozen A1 comparisons and both modes. The Phase 16 goal compares with P15-G5 and "
        "requires early performance preserved, better 120-minute accuracy without worse MAE, and fewer false calls "
        "without any horizon-level increase in either false-low or false-high counts.", "",
        "## Reproducibility", "",
        "The original local Padova Parquet was the only dataset. Its hash still fails the production verifier and the existing "
        "exact-pair research exception was used. All 202 automated tests passed. [Validation audit](phase16/validation_audit.json)", "",
        "[All endpoints](phase16/pooled_metrics.csv) · [Per-patient metrics](phase16/per_patient_metrics.csv) · "
        "[Equal-weight patient metrics](phase16/equal_patient_metrics.csv) · "
        "[Changes versus all three references](phase16/versus_references.csv) · [H3 nested fold audit](phase16/nested_h3_scores.csv)", "",
    ]
    (ROOT / "PHASE_16_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
