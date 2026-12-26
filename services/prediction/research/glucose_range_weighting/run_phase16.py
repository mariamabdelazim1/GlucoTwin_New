"""Select smooth horizon-specific postprocessing for frozen P15-G5."""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

import run_phase5_5 as phase55
import run_phase6 as phase6
import run_phase8 as phase8
import run_phase10 as phase10
import run_phase11 as phase11
import run_phase14 as phase14
import run_phase15 as phase15
from carb_calibration import PATIENT_KEY
from common import (
    AUTHORIZED_DATASET_SHA, EXPECTED_DATASET_SHA, HORIZON_INDEX, PREDICTIONS, REPO, ROOT,
    build_windows, read_json, sha256, write_json,
)
from horizon_correction import anchored_weights, blend, fit_anchors, reliability_weights, tail_weights
from phase6_reporting import curve_metric_rows, metric_row
from residual_correction import apply_correction
from run_phase3 import SCENARIOS, SEEDS
from run_phase4 import configure_torch

PLAN = ROOT / "phase16_plan.json"
RESULTS = ROOT / "phase16"
WORK = PREDICTIONS / "phase16"
SELECTION = RESULTS / "development_choice.json"
LOCK = RESULTS / "locked_validation_selection.json"
A0, G2, G5 = REFERENCES = ("A0", "A0+G2", "P15-G5")
FAMILIES = ("H1", "H2", "H3", "H4", "H5")


def verify_plan():
    plan = read_json(PLAN)
    phase11.checked_commit(PLAN)
    for path, digest in plan["files"].items():
        if sha256(REPO / path) != digest:
            raise ValueError(f"Frozen Phase 16 input changed: {path}")
    gate_plan, residual_plan, final, reference, config, g2 = phase15.verify_plan()
    gate = read_json(phase15.LOCK)["rules"][G5]
    if gate != plan["gate_rule"] or gate_plan["frozen_residual_rules"][0] != plan["r4_rule"]:
        raise ValueError("P15-G5 or its underlying R4 configuration changed")
    return plan, gate_plan, residual_plan, final, reference, config, g2


def prepare(data, windows, reference, config, g2, prior, gate_plan, plan):
    references_plan = {**gate_plan, "frozen_residual_rules": [plan["r4_rule"]]}
    prepared, residual, forecasts = phase15.prepare_references(
        data, windows, reference, config, g2, prior, references_plan, compare_a0=True,
    )
    _, gated = next(phase15.gated_choices(prepared, residual, [plan["gate_rule"]], references_plan, prior))
    outputs = {name: forecasts[name] for name in (A0, G2)}
    outputs[G5] = {mode: apply_correction(parent, gated) for mode, parent in forecasts[G2].items()}
    return prepared, outputs


def static_weights(rule, prepared, forecasts):
    family = rule["family"]
    if family == "H1":
        return tail_weights()
    if family == "H2":
        return tail_weights(rule["half_life_minutes"])
    if family == "H4":
        causal = SCENARIOS[1]
        return reliability_weights(prepared.records, prepared.target, forecasts[G5][causal], forecasts[G2][causal], rule)
    if family == "H5":
        return tail_weights(smooth=True)
    raise ValueError(f"Unsupported static horizon setting {family}")


def endpoints(prediction, target):
    return {horizon: metric_row(prediction[:, idx], target[:, idx]) for horizon, idx in HORIZON_INDEX.items()}


def phase16_checks(candidate, reference):
    early = all(
        candidate[minute]["mae"] <= reference[minute]["mae"]
        and all(candidate[minute][key] >= reference[minute][key]
                for key in ("threshold_accuracy", "low_threshold_accuracy", "low_recall"))
        for minute in (30, 60)
    )
    late = (candidate[120]["threshold_accuracy"] > reference[120]["threshold_accuracy"]
            and candidate[120]["mae"] <= reference[120]["mae"])
    alarms = [
        candidate[minute][f"false_{state}_count"] - reference[minute][f"false_{state}_count"]
        for minute in HORIZON_INDEX for state in ("low", "high")
    ]
    safer = max(alarms) <= 0 and min(alarms) < 0
    return {"early_preserved": early, "late_improved": late, "false_alarms_reduced": safer,
            "phase16_goal_met": early and late and safer,
            "120m_accuracy_gain": candidate[120]["threshold_accuracy"] - reference[120]["threshold_accuracy"],
            "120m_mae_change": candidate[120]["mae"] - reference[120]["mae"],
            "false_call_change_total": sum(alarms)}


def rank(rows):
    return rows.groupby(["family", "rule_id"], as_index=False).agg(
        goal=("phase16_goal_met", "sum"), early=("early_preserved", "sum"), late=("late_improved", "sum"),
        fewer_false_alarms=("false_alarms_reduced", "sum"), late_accuracy_gain=("120m_accuracy_gain", "mean"),
        late_mae_change=("120m_mae_change", "mean"),
    ).sort_values(["family", "goal", "early", "late", "fewer_false_alarms", "late_accuracy_gain", "late_mae_change", "rule_id"],
                  ascending=[True, False, False, False, False, False, True, True])


def screen(prepared, forecasts, assignments, rules):
    records = prepared.records.merge(assignments, on=PATIENT_KEY, how="left", validate="many_to_one")
    if records.fold.isna().any():
        raise ValueError("Missing development patient fold")
    groups = records.groupby("fold", sort=True).indices
    causal = SCENARIOS[1]
    cached = {}
    reference = {(fold, mode): endpoints(forecasts[G5][mode][ix], prepared.target[ix])
                 for fold, ix in groups.items() for mode in SCENARIOS}
    weights = {rule["rule_id"]: static_weights(rule, prepared, forecasts) for rule in rules if rule["family"] != "H3"}

    def fitted(rule, folds):
        key = (rule["rule_id"], folds)
        if key not in cached:
            ix = np.concatenate([groups[fold] for fold in folds])
            cached[key] = fit_anchors(prepared.target[ix], forecasts[G5][causal][ix], forecasts[G2][causal][ix],
                                      records.patient_id.to_numpy()[ix], rule)
        return cached[key]

    def score(rule, fold, fit_folds):
        ix = groups[fold]
        if fold in fit_folds:
            raise ValueError("A held development patient was included in an endpoint fit")
        strengths = fitted(rule, fit_folds) if rule["family"] == "H3" else None
        weight = anchored_weights(strengths) if strengths is not None else weights[rule["rule_id"]]
        local = weight[ix] if weight.ndim == 2 else weight
        base = rule.get("reference", G2)
        for mode in SCENARIOS:
            forecast = blend(forecasts[G5][mode][ix], forecasts[base][mode][ix], local)
            result = phase16_checks(endpoints(forecast, prepared.target[ix]), reference[(fold, mode)])
            yield {"family": rule["family"], "rule_id": rule["rule_id"], "fold": fold, "scenario": mode,
                   "fit_folds": ",".join(str(value) for value in fit_folds) if strengths else "",
                   **{f"strength_{minute}": value for minute, value in zip(HORIZON_INDEX, strengths or [])},
                   **result}

    rows = pd.DataFrame([
        row for rule in rules for held in groups
        for row in score(rule, held, tuple(fold for fold in groups if fold != held))
    ])
    ranking = rank(rows)
    by_id = {rule["rule_id"]: rule for rule in rules}
    held_edges, nested_evidence = [], []
    for held in groups:
        train = tuple(fold for fold in groups if fold != held)
        unlearned = rows[rows.fold.ne(held) & rows.family.ne("H3")]
        inner = pd.DataFrame([
            row for rule in rules if rule["family"] == "H3" for fold in train
            for row in score(rule, fold, tuple(other for other in train if other != fold))
        ])
        nested_evidence.append(inner.assign(outer_held_fold=held))
        selection = rank(pd.concat([unlearned, inner], ignore_index=True)).drop_duplicates("family")
        for rule_id in selection.rule_id:
            held_edges.extend({**row, "selected_on_folds": ",".join(map(str, train))}
                              for row in score(by_id[rule_id], held, train))
    chosen = {}
    for row in ranking.drop_duplicates("family").itertuples():
        rule = by_id[row.rule_id].copy()
        if row.family == "H3":
            rule["strengths"] = fitted(rule, tuple(groups))
        chosen[row.family] = rule
    return rows, ranking, pd.DataFrame(held_edges), pd.concat(nested_evidence, ignore_index=True), chosen


def develop():
    plan, gate, prior, final, reference, config, g2 = verify_plan()
    configure_torch(reference.original)
    data = phase14.load_split(final, "development")
    windows = build_windows(data.frame, "development", stride=reference.original["window_stride_steps"])
    if len(windows.records) != plan["development_windows"]:
        raise ValueError("Development windows differ from the benchmark")
    assignments = phase8.patient_folds(data.frame, read_json(phase8.CONFIG))
    pd.testing.assert_frame_equal(assignments, pd.read_csv(phase8.RESULTS / "fold_assignments.csv"), check_dtype=False)
    prepared, forecasts = prepare(data, windows, reference, config, g2, prior, gate, plan)
    scores, ranking, held, nested, settings = screen(prepared, forecasts, assignments, plan["rules"])
    if set(settings) != set(FAMILIES):
        raise ValueError("Every horizon family requires one development choice")
    RESULTS.mkdir(exist_ok=True)
    tables = {"development_screen": scores, "development_ranking": ranking, "held_fold_scores": held,
              "nested_h3_scores": nested, "fold_assignments": assignments}
    for name, table in tables.items():
        table.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(SELECTION, {"rules": settings, "development": prepared.audit,
                           "evidence_sha256": {f"{key}.csv": sha256(RESULTS / f"{key}.csv") for key in tables}})
    print(f"Screened {len(plan['rules'])} horizon settings using patient-disjoint development folds.", flush=True)


def lock_selection():
    verify_plan()
    choice = read_json(SELECTION)
    if LOCK.exists() or set(choice["rules"]) != set(FAMILIES):
        raise ValueError("Missing settings or an existing Phase 16 lock")
    if any(sha256(RESULTS / name) != hash_value for name, hash_value in choice["evidence_sha256"].items()):
        raise ValueError("Development evidence changed")
    write_json(LOCK, {"plan_sha256": sha256(PLAN), "selection_sha256": sha256(SELECTION), "rules": choice["rules"]})


def evaluate(prepared, forecasts, data, rules):
    target, records = prepared.target, prepared.records
    for name, rule in rules.items():
        weight = anchored_weights(rule["strengths"]) if name == "H3" else static_weights(rule, prepared, forecasts)
        parent = forecasts[rule.get("reference", G2)]
        forecasts[name] = {mode: blend(forecasts[G5][mode], parent[mode], weight) for mode in SCENARIOS}

    metrics, continuity, a1 = [], [], []
    for name, paths in forecasts.items():
        for mode, prediction in paths.items():
            metrics.extend(curve_metric_rows(name, 42, mode, prediction, target, records))
            correction = prediction.astype(float) - forecasts[G2][mode].astype(float)
            step = np.abs(np.diff(correction, axis=1))
            join = step[:, HORIZON_INDEX[60]]
            continuity.append({"experiment": name, "scenario": mode, "p99_adjacent_change_mg_dl": float(np.quantile(step, .99)),
                               "max_adjacent_change_mg_dl": float(step.max()), "mean_60_to_65_change_mg_dl": float(join.mean()),
                               "p99_60_to_65_change_mg_dl": float(np.quantile(join, .99))})
    for seed in SEEDS:
        theta = phase10.a1_parameters(data.final, seed, prepared.histories)
        for mode, controls in prepared.futures.items():
            prediction = phase6.native_forecast(prepared.replay, controls, theta)
            a1.extend(row for row in curve_metric_rows("A1", seed, mode, prediction, target, records)
                      if row["patient_id"] == "all")
    return {"metrics": pd.DataFrame(metrics), "a1": pd.DataFrame(a1), "continuity": pd.DataFrame(continuity)}


def verify_ref_metrics(metrics):
    old = pd.read_csv(phase15.RESULTS / "pooled_metrics.csv")
    keys = ["experiment", "scenario", "scope", "horizon_min"]
    measures = ["n", "mae", "threshold_accuracy", "low_threshold_accuracy", "normal_threshold_accuracy",
                "high_threshold_accuracy", "low_recall", "high_recall", "false_low_count", "false_high_count"]
    actual, archived = (rows[rows.experiment.isin(REFERENCES) & rows.patient_id.eq("all")].set_index(keys)[measures].sort_index()
                        for rows in (metrics, old))
    pd.testing.assert_frame_equal(actual, archived, check_dtype=False, atol=1e-7, rtol=1e-6)


def validate():
    plan, gate, prior, final, reference, config, g2 = verify_plan()
    commit = phase11.checked_commit(LOCK)
    lock, choice = read_json(LOCK), read_json(SELECTION)
    if (lock["plan_sha256"] != sha256(PLAN) or lock["selection_sha256"] != sha256(SELECTION)
            or lock["rules"] != choice["rules"]
            or any(sha256(RESULTS / name) != hash_value for name, hash_value in choice["evidence_sha256"].items())):
        raise ValueError("The committed validation selection or evidence changed")
    configure_torch(reference.original)
    data = phase14.load_split(final, "validation")
    windows, audit = phase55.load_validation(reference, data)
    prepared, forecasts = prepare(data, windows, reference, config, g2, prior, gate, plan)
    tables = evaluate(prepared, forecasts, data, lock["rules"])
    verify_ref_metrics(tables["metrics"])
    WORK.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(WORK / f"{name}.csv", index=False)
    write_json(RESULTS / "validation_audit.json", {
        **prepared.audit, **audit, "validation_lock_commit": commit, "testing_rows_loaded": False,
        "expected_dataset_sha256": EXPECTED_DATASET_SHA, "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
        "checkpoint_sha256": final.checkpoint_sha256,
    })
    print(f"Validated all frozen horizon variants on {len(windows.records):,} matched windows.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    for flag in ("develop", "lock", "validate", "report"):
        modes.add_argument(f"--{flag}", action="store_true")
    args = parser.parse_args()
    if args.develop:
        develop()
    elif args.lock:
        lock_selection()
    elif args.validate:
        validate()
    else:
        from phase16_reporting import save_report
        save_report()


if __name__ == "__main__":
    main()
