"""Select causal gates for frozen R4, then validate the locked choices."""
from __future__ import annotations

import argparse
from types import SimpleNamespace

import numpy as np
import pandas as pd

import run_phase5_5 as phase55
import run_phase6 as phase6
import run_phase8 as phase8
import run_phase10 as phase10
import run_phase11 as phase11
import run_phase12 as phase12
import run_phase14 as phase14
from carb_calibration import PATIENT_KEY
from common import AUTHORIZED_DATASET_SHA, EXPECTED_DATASET_SHA, HORIZON_INDEX, PREDICTIONS, REPO, ROOT, read_json, sha256, write_json
from gated_residual import (
    apply_gate, combine_gates, confidence_gate, gate_feedback, historical_confidence, low_guard, trajectory_gate, trend_gate,
)
from phase6_reporting import curve_metric_rows, metric_row
from residual_correction import apply_correction
from run_phase3 import SCENARIOS, SEEDS
from run_phase4 import configure_torch
from transition_metrics import diagnostic_rows

PLAN = ROOT / "phase15_plan.json"
RESULTS = ROOT / "phase15"
WORK = PREDICTIONS / "phase15"
SELECTION = RESULTS / "development_choice.json"
LOCK = RESULTS / "locked_validation_selection.json"
A0, G2, R4, R5 = REFERENCES = ("A0", "A0+G2", "R4", "R5")
FAMILIES = tuple(f"P15-G{index}" for index in range(1, 6))


def verify_plan():
    plan = read_json(PLAN)
    phase11.checked_commit(PLAN)
    for name, digest in plan["files"].items():
        if sha256(REPO / name) != digest:
            raise ValueError(f"Frozen Phase 15 input changed: {name}")
    phase14_plan, final, protocol, config, g2 = phase14.verify_plan()
    prior = read_json(phase14.LOCK)
    configs = [prior["rules"][name] for name in (R4, R5)]
    if configs != plan["frozen_residual_rules"] or prior["plan_sha256"] != sha256(phase14.PLAN):
        raise ValueError("Phase 14 reference settings changed")
    return plan, phase14_plan, final, protocol, config, g2


def prepare_references(data, windows, protocol, config, g2, phase14_plan, plan, *, compare_a0):
    prepared = phase14.prepare(data, windows, protocol, config, g2, compare_a0=compare_a0)
    if not prepared.audit["causal_history_matches_deployment_proxy"]:
        raise ValueError("The frozen Padova proxy must match origin-known causal controls")
    corrections = {rule["family"]: correction for rule, correction in
                   phase14.corrections(prepared, plan["frozen_residual_rules"], phase14_plan)}
    forecasts = prepared.anchor.copy()
    for name, correction in corrections.items():
        forecasts[name] = {mode: apply_correction(parent, correction) for mode, parent in prepared.anchor[G2].items()}
    return prepared, corrections[R4], forecasts


def gated_choices(prepared, correction, rules, plan, phase14_plan):
    settings = plan["history"]
    records = prepared.records
    causal = prepared.anchor[G2][SCENARIOS[1]]
    base_rules = {rule["rule_id"]: rule for rule in plan["rules"] if rule["family"] != FAMILIES[4]}
    required = {part for rule in rules for part in rule.get("components", [rule["rule_id"]])}
    r4_recipe = plan["frozen_residual_rules"][0]["recipe"]
    threshold = phase14_plan["recipes"][r4_recipe]["trend_threshold"]
    stability, evidence = historical_confidence(records, prepared.residual, causal, correction, settings, threshold)
    factors = {}
    for key in sorted(required):
        rule = base_rules[key]
        family = rule["family"]
        if family == FAMILIES[0]:
            factor = low_guard(records, causal, correction, rule["low_floor"])
        elif family == FAMILIES[1]:
            factor = trend_gate(records, correction, rule["rate"], rule["strength_floor"])
        elif family == FAMILIES[2]:
            factor = trajectory_gate(records, causal, correction, rule["scale"], rule["upper"])
        else:
            factor = confidence_gate(correction, stability, evidence, rule["minimum_responses"],
                                     rule["minimum_sign_agreement"], settings)
        factors[key] = factor
    feedback = {}
    for rule in rules:
        if rule["family"] != FAMILIES[4]:
            yield rule, apply_gate(correction, factors[rule["rule_id"]])
            continue
        first, second = rule["components"]
        for key in (first, second):
            if key not in feedback:
                feedback[key] = gate_feedback(records, causal, prepared.residual, correction, factors[key], settings)
        guarded = next((factors[key] for key in (first, second) if base_rules[key]["family"] == FAMILIES[0]), None)
        factor = combine_gates(factors[first], factors[second], (feedback[first], feedback[second]),
                               settings, hard_guard=guarded)
        yield rule, apply_gate(correction, factor)


def goal_metrics(candidate, gastric, parent):
    low_acc = candidate["low_threshold_accuracy"] >= gastric["low_threshold_accuracy"]
    low_recall = candidate["low_recall"] >= gastric["low_recall"]
    high = (candidate["high_threshold_accuracy"] >= parent["high_threshold_accuracy"]
            and candidate["high_threshold_accuracy"] > gastric["high_threshold_accuracy"])
    mae = candidate["mae"] <= parent["mae"]
    return {"low_accuracy_recovered": low_acc, "low_recall_recovered": low_recall,
            "low_pair_recovered": low_acc and low_recall, "r4_high_retained": high,
            "r4_mae_retained": mae, "r4_high_and_mae_retained": high and mae,
            "phase15_goal_met": low_acc and low_recall and high and mae}


def rank(rows):
    return rows.groupby(["family", "rule_id"], as_index=False).agg(
        goals=("phase15_goal_met", "sum"), low_pairs=("low_pair_recovered", "sum"),
        r4_retention=("r4_high_and_mae_retained", "sum"), high_gain=("high_threshold_accuracy_delta", "mean"),
        balanced_gain=("equal_patient_balanced_accuracy_delta", "mean"), mae_delta=("mae_delta", "mean"),
        earlier_screen_passes=("screen_pass", "sum"),
    ).sort_values(["family", "goals", "low_pairs", "r4_retention", "high_gain", "balanced_gain", "mae_delta", "rule_id"],
                  ascending=[True, False, False, False, False, False, True, True])


def screen(prepared, correction, forecasts, assignments, plan, phase14_plan, config):
    records = prepared.records.merge(assignments, on=PATIENT_KEY, how="left", validate="many_to_one")
    if records.fold.isna().any():
        raise ValueError("Development windows are missing fold membership")
    folds = {fold: (rows.index.to_numpy(), rows.reset_index(drop=True).groupby("patient_id").indices)
             for fold, rows in records.groupby("fold", sort=True)}
    rows = []
    position = HORIZON_INDEX[60]
    for rule, adjusted in gated_choices(prepared, correction, plan["rules"], plan, phase14_plan):
        for mode, baseline in forecasts[G2].items():
            prediction = apply_correction(baseline, adjusted)
            for fold, (ix, patients) in folds.items():
                target = prepared.target[ix]
                paired = phase12.compare_fold(prediction[ix], target, baseline[ix], patients, config["screen"])
                candidate, gastric, parent = (metric_row(path[ix, position], target[:, position]) for path in
                                              (prediction, baseline, forecasts[R4][mode]))
                rows.append({"family": rule["family"], "rule_id": rule["rule_id"], "fold": fold, "scenario": mode,
                             **paired, **goal_metrics(candidate, gastric, parent)})
    scores = pd.DataFrame(rows)
    held = []
    for fold in folds:
        chosen = set(rank(scores[scores.fold.ne(fold)]).drop_duplicates("family").rule_id)
        held.append(scores[scores.fold.eq(fold) & scores.rule_id.isin(chosen)].assign(
            selected_on_folds=",".join(str(other) for other in folds if other != fold),
        ))
    return scores, rank(scores), pd.concat(held, ignore_index=True)


def develop():
    plan, prior, final, protocol, config, g2 = verify_plan()
    configure_torch(protocol.original)
    data = phase14.load_split(final, "development")
    windows = phase14.build_windows(data.frame, "development", stride=protocol.original["window_stride_steps"])
    if len(windows.records) != plan["development_windows"]:
        raise ValueError("Development windows differ from the frozen benchmark")
    assignments = phase8.patient_folds(data.frame, read_json(phase8.CONFIG))
    pd.testing.assert_frame_equal(assignments, pd.read_csv(phase8.RESULTS / "fold_assignments.csv"), check_dtype=False)
    prepared, correction, forecasts = prepare_references(data, windows, protocol, config, g2, prior, plan, compare_a0=False)
    scores, ranking, held = screen(prepared, correction, forecasts, assignments, plan, prior, config)
    selected = set(ranking.drop_duplicates("family").rule_id)
    chosen = {rule["family"]: rule for rule in plan["rules"] if rule["rule_id"] in selected}
    if set(chosen) != set(FAMILIES):
        raise ValueError("Every gate family requires one locked setting")
    RESULTS.mkdir(exist_ok=True)
    tables = {"development_screen": scores, "development_ranking": ranking, "held_fold_scores": held,
              "fold_assignments": assignments}
    for name, rows in tables.items():
        rows.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(SELECTION, {"rules": chosen, "development": prepared.audit,
                           "evidence_sha256": {f"{key}.csv": sha256(RESULTS / f"{key}.csv") for key in tables}})
    print(f"Screened {len(plan['rules'])} gating configurations on three development folds.", flush=True)


def lock_selection():
    verify_plan()
    choice = read_json(SELECTION)
    if LOCK.exists() or set(choice["rules"]) != set(FAMILIES):
        raise ValueError("Existing lock or incomplete development selection")
    if any(sha256(RESULTS / name) != digest for name, digest in choice["evidence_sha256"].items()):
        raise ValueError("Development evidence changed before locking")
    write_json(LOCK, {"plan_sha256": sha256(PLAN), "selection_sha256": sha256(SELECTION), "rules": choice["rules"]})


def evaluate(prepared, correction, forecasts, rules, data, plan, prior, protocol):
    records = prepared.records
    target = prepared.target
    application = []
    for rule, adjusted in gated_choices(prepared, correction, list(rules.values()), plan, prior):
        family = rule["family"]
        forecasts[family] = {mode: apply_correction(parent, adjusted) for mode, parent in prepared.anchor[G2].items()}
        for patient, ix in {"all": np.arange(len(records)), **records.groupby("patient_id").indices}.items():
            before, after = correction.values[ix], adjusted.values[ix]
            application.append({"experiment": family, "patient_id": patient, "windows": len(ix),
                                "adjusted_windows": int(np.any(after != 0, axis=1).sum()),
                                "attenuated_windows": int(np.any(before != after, axis=1).sum()),
                                "mean_abs_60m_correction": float(np.abs(after[:, HORIZON_INDEX[60]]).mean())})
    metrics, transitions, a1 = [], [], []
    groups = {"all": np.arange(len(records)), **records.groupby("patient_id").indices}
    for name, outputs in forecasts.items():
        for mode, prediction in outputs.items():
            metrics.extend(curve_metric_rows(name, 42, mode, prediction, target, records))
            for patient, ix in groups.items():
                subset = SimpleNamespace(records=records.iloc[ix].reset_index(drop=True))
                rows = diagnostic_rows(mode, prediction[ix], target[ix], subset, protocol.phase3["evaluation"])
                transitions.extend({"experiment": name, "patient_id": patient, **row} for row in rows
                                   if row["cohort"] in {"normal_to_high", "normal_to_low"})
    for seed in SEEDS:
        theta = phase10.a1_parameters(data.final, seed, prepared.histories)
        for mode, controls in prepared.futures.items():
            forecast = phase6.native_forecast(prepared.replay, controls, theta)
            a1.extend(row for row in curve_metric_rows("A1", seed, mode, forecast, target, records)
                      if row["patient_id"] == "all")
    return {"metrics": pd.DataFrame(metrics), "a1": pd.DataFrame(a1), "transitions": pd.DataFrame(transitions),
            "application": pd.DataFrame(application)}


def check_references(metrics):
    original = pd.read_csv(phase14.RESULTS / "pooled_metrics.csv")
    keys = ["experiment", "scenario", "scope", "horizon_min"]
    fields = ["n", "mae", "threshold_accuracy", "low_threshold_accuracy", "normal_threshold_accuracy",
              "high_threshold_accuracy", "low_recall", "high_recall", "false_low_count", "false_high_count"]
    current, archived = (rows[rows.experiment.isin(REFERENCES) & rows.patient_id.eq("all")].set_index(keys)[fields].sort_index()
                         for rows in (metrics, original))
    pd.testing.assert_frame_equal(current, archived, check_dtype=False, atol=1e-7, rtol=1e-6)


def validate():
    plan, prior, final, protocol, config, g2 = verify_plan()
    commit = phase11.checked_commit(LOCK)
    lock = read_json(LOCK)
    choice = read_json(SELECTION)
    if (lock["plan_sha256"] != sha256(PLAN) or lock["selection_sha256"] != sha256(SELECTION)
            or lock["rules"] != choice["rules"]
            or any(sha256(RESULTS / name) != digest for name, digest in choice["evidence_sha256"].items())):
        raise ValueError("Committed validation settings or development evidence changed")
    configure_torch(protocol.original)
    data = phase14.load_split(final, "validation")
    windows, audit = phase55.load_validation(protocol, data)
    prepared, correction, forecasts = prepare_references(data, windows, protocol, config, g2, prior, plan, compare_a0=True)
    tables = evaluate(prepared, correction, forecasts, lock["rules"], data, plan, prior, protocol)
    check_references(tables["metrics"])
    WORK.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        rows.to_csv(WORK / f"{name}.csv", index=False)
    write_json(RESULTS / "validation_audit.json", {
        **prepared.audit, **audit, "validation_lock_commit": commit,
        "expected_dataset_sha256": EXPECTED_DATASET_SHA, "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
        "checkpoint_sha256": final.checkpoint_sha256, "testing_rows_loaded": False,
    })
    print(f"Validated all gated residual settings on {len(windows.records):,} matched windows.", flush=True)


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
        from phase15_reporting import save_report
        save_report()


if __name__ == "__main__":
    main()
