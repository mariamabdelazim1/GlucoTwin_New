"""Screen and evaluate bounded adaptive insulin absorption on frozen A0."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import torch

import run_phase5_5 as phase55
import run_phase6 as phase6
import run_phase7 as phase7
import run_phase8 as phase8
import run_phase9 as phase9
import run_phase10 as phase10
import run_phase10_5 as padova
import run_phase11 as phase11
from adaptive_calibration import rule_strength
from carb_calibration import PATIENT_KEY, meal_episodes
from common import (
    AUTHORIZED_DATASET_SHA, DATASET, EXPECTED_DATASET_SHA, HORIZON_INDEX, INDEPENDENT_SPLIT, PREDICTIONS, REPO, ROOT,
    ResearchData, build_windows, load_research_data, optimize, read_json, sha256, verify_research_assets, write_json,
)
from insulin_calibration import TI, correct_insulin_time, insulin_episodes, insulin_profiles, insulin_strength
from phase6_reporting import curve_metric_rows, metric_row
from physiology_diagnostics import simulate_batch
from run_phase3 import SEEDS
from run_phase4 import configure_torch

PLAN = ROOT / "phase12_plan.json"
RESULTS = ROOT / "phase12"
WORK = PREDICTIONS / "phase12"
SELECTION = RESULTS / "development_choice.json"
LOCK = RESULTS / "locked_test_selection.json"
A0, G2, I1, COMBINED = VARIANTS = ("A0", "A0+G2", "A0+I1", "A0+G2+I1")
PARENTS = {I1: A0, COMBINED: G2}


@dataclass
class Prepared:
    histories: torch.Tensor
    replay: np.ndarray
    futures: dict
    target: np.ndarray
    records: pd.DataFrame
    parameters: dict
    profiles: dict
    evidence: dict
    eligibility: pd.DataFrame
    audit: dict


def verify_plan():
    plan = read_json(PLAN)
    phase11.checked_commit(PLAN)
    for name, digest in plan["files"].items():
        if sha256(REPO / name) != digest:
            raise ValueError(f"Frozen Phase 12 input changed: {name}")
    final, _ = verify_research_assets()
    reference, config, provenance = phase9.benchmark()
    g2 = phase9.read_lock(provenance)["rules"]["G2"]
    phase11_plan = read_json(phase11.PLAN)
    if g2 != phase11_plan["originals"][G2]["rule"] or config["g0"]["strength"] != phase11_plan["originals"]["A0+G0"]["strength"]:
        raise ValueError("Phase 11 gastric correction changed")
    return plan, final, reference, config, g2


def prepare(frame, windows, data, reference, config, g2, settings, split):
    independent = split == "testing"
    role = INDEPENDENT_SPLIT if independent else split
    if independent:
        frame = frame.assign(split=role)
        windows = replace(windows, records=windows.records.assign(split=role))
    carbohydrate = meal_episodes(frame, role, read_json(phase7.CONFIG), allow_independent=independent)
    insulin, eligibility = insulin_episodes(frame, role, settings, allow_independent=independent)
    histories, replay, futures, target = phase7.forecast_inputs(windows)
    base, _ = phase6.estimate_reference(A0, 42, data, reference, histories)
    meal_base, _ = phase6.estimate_reference(A0, 42, data, reference, torch.from_numpy(carbohydrate.history))
    bolus_base, _ = phase6.estimate_reference(A0, 42, data, reference, torch.from_numpy(insulin.history))

    # A bolus origin is scored with the gastric correction available at that origin.
    records = windows.records
    all_origins = pd.concat([records, insulin.records.rename(columns={"meal_start": "origin"})], ignore_index=True)
    factors, evidence, scored = phase9.calibrated_inputs(
        all_origins, carbohydrate, meal_base, config, read_json(phase7.CONFIG), allow_independent=independent,
    )
    strengths = rule_strength(g2, evidence[g2["days"]], config["g0"]["strength"])
    n = len(records)
    gastric = phase11.corrected_parameters(base, factors[:n], strengths[:n])
    bolus_gastric = phase11.corrected_parameters(bolus_base, factors[n:], strengths[n:])
    profiles, insulin_evidence, support, invalid = insulin_profiles(
        records, insulin, (bolus_base, bolus_gastric), settings, allow_independent=independent,
    )
    audit = {
        "windows": n, "insulin_responses": len(insulin.records),
        "coannounced_meal_responses": int(insulin.records.coannounced_meal_g.gt(0).sum()),
        "eligible_residual_fraction_max": float(insulin.records.residual_bolus_fraction.max()),
        "scored_prior_insulin_gains_by_days": support, "invalid_insulin_grid_scores": invalid,
        "scored_prior_gastric_gains": scored,
    }
    return Prepared(histories, replay, futures, target, records, {A0: base, G2: gastric},
                    profiles, insulin_evidence, eligibility, audit)


def correction(prepared, rule, settings):
    days = rule["days"]
    profile = prepared.profiles[days]
    scale = insulin_strength(rule, prepared.evidence[days], settings)
    corrected = {name: correct_insulin_time(prepared.parameters[parent], profile.log_factor, scale)
                 for name, parent in PARENTS.items()}
    unchanged = np.arange(len(optimize.PARAM_NAMES)) != TI
    for name, theta in corrected.items():
        np.testing.assert_array_equal(theta[:, unchanged], prepared.parameters[PARENTS[name]][:, unchanged])
        phase10.check_parameters(theta)
    np.testing.assert_array_equal(corrected[I1][:, TI], corrected[COMBINED][:, TI])
    return corrected, scale


def forecast(prepared, mode, theta, *, native):
    controls = prepared.futures[mode]
    weights = np.full(len(theta), 70.)
    replica, _, negative = simulate_batch(prepared.replay, controls, theta, weights)
    if not native:
        return replica, negative, 0.
    prediction = phase6.native_forecast(prepared.replay, controls, theta)
    np.testing.assert_allclose(prediction, replica, rtol=0., atol=.003)
    return prediction, negative, float(np.max(np.abs(prediction - replica)))


def compare_fold(prediction, target, control, group, margins):
    position = HORIZON_INDEX[60]
    actual = target[:, position]
    pred, base = prediction[:, position], control[:, position]
    candidate, anchor = metric_row(pred, actual), metric_row(base, actual)
    fields = ("low_threshold_accuracy", "normal_threshold_accuracy", "high_threshold_accuracy",
              "threshold_accuracy", "mae", "balanced_mae", "low_recall", "high_recall",
              "low_false_positive_rate", "high_false_positive_rate")
    diff = {f"{key}_delta": candidate[key] - anchor[key] for key in fields}
    horizon_ok = all(np.abs(prediction[:, pos] - target[:, pos]).mean()
                     <= margins["auxiliary_horizon_mae_ratio"] * np.abs(control[:, pos] - target[:, pos]).mean()
                     for minutes, pos in HORIZON_INDEX.items() if minutes != 60)
    delta_bal = (phase9.equal_patient_balanced_accuracy(actual, pred, group)
                 - phase9.equal_patient_balanced_accuracy(actual, base, group))
    valid = np.isfinite(prediction).all() and (prediction > 0.).all()
    accepted = (diff["low_threshold_accuracy_delta"] >= 0. and diff["high_threshold_accuracy_delta"] >= 0.
                and diff["normal_threshold_accuracy_delta"] >= -margins["normal_accuracy_margin"]
                and diff["mae_delta"] <= margins["mae_margin_mg_dl"] and diff["balanced_mae_delta"] <= 0.
                and all(diff[f"{key}_recall_delta"] >= -margins["recall_margin"] for key in ("low", "high"))
                and all(diff[f"{key}_false_positive_rate_delta"] <= margins["false_positive_rate_margin"]
                        for key in ("low", "high")) and horizon_ok and valid)
    return {"windows": len(target), "patients": len(group), "screen_pass": bool(accepted),
            "equal_patient_balanced_accuracy_delta": delta_bal, "auxiliary_horizons_preserved": bool(horizon_ok), **diff}


def rank(rows):
    return rows.groupby(["rule_id", "days", "strength_cap"], as_index=False).agg(
        passing_cells=("screen_pass", "sum"), equal_patient_balanced_accuracy_gain=("equal_patient_balanced_accuracy_delta", "mean"),
        mae_delta=("mae_delta", "mean"),
    ).sort_values(["passing_cells", "equal_patient_balanced_accuracy_gain", "mae_delta", "days", "strength_cap"],
                  ascending=[False, False, True, True, True])


def screen(prepared, assignments, rules, config, settings):
    records = prepared.records.merge(assignments, on=PATIENT_KEY, how="left", validate="many_to_one")
    if records.fold.isna().any():
        raise ValueError("Development windows are missing fold membership")
    groups = {fold: (rows.index.to_numpy(), rows.reset_index(drop=True).groupby("patient_id").indices)
              for fold, rows in records.groupby("fold", sort=True)}
    anchors = {(name, mode): forecast(prepared, mode, theta, native=False)[0]
               for name, theta in prepared.parameters.items() for mode in prepared.futures}
    rows = []
    for rule in rules:
        corrected, _ = correction(prepared, rule, settings)
        for model, theta in corrected.items():
            parent = PARENTS[model]
            for mode in prepared.futures:
                prediction, _, _ = forecast(prepared, mode, theta, native=False)
                for fold, (positions, patients) in groups.items():
                    result = compare_fold(prediction[positions], prepared.target[positions],
                                          anchors[(parent, mode)][positions], patients, config["screen"])
                    rows.append({**rule, "fold": fold, "scenario": mode, "experiment": model,
                                 "reference": parent, **result})
        print(f"Screened {rule['rule_id']} on three development folds.", flush=True)
    table = pd.DataFrame(rows)
    held = []
    for fold in groups:
        chosen = rank(table[table.fold.ne(fold)]).iloc[0].rule_id
        held.append(table[table.fold.eq(fold) & table.rule_id.eq(chosen)].assign(
            selected_on_folds=",".join(str(key) for key in groups if key != fold),
        ))
    return table, rank(table), pd.concat(held, ignore_index=True)


def parameter_rows(records, parameters):
    groups = {"all": slice(None), **records.groupby("patient_id").indices}
    for name, theta in parameters.items():
        for patient, ix in groups.items():
            values = theta[ix]
            for index, param in enumerate(optimize.PARAM_NAMES):
                low, high = optimize.LOWER[index], optimize.UPPER[index]
                column = values[:, index].astype(float)
                q05, median, q95 = np.quantile(column, [.05, .5, .95])
                yield {"experiment": name, "patient_id": patient, "parameter": param, "windows": len(column),
                       "lower_bound": low, "upper_bound": high, "min": column.min(), "p05": q05,
                       "median": median, "p95": q95, "max": column.max(), "mean": column.mean(),
                       "sd": column.std(ddof=1) if len(column) > 1 else None,
                       "near_lower": float(np.mean(column <= low * (high / low)**.01)),
                       "near_upper": float(np.mean(column >= high * (low / high)**.01))}


def evaluate(prepared, data, rule, settings):
    corrected, strength = correction(prepared, rule, settings)
    parameters = {**prepared.parameters, **corrected}
    records, target = prepared.records, prepared.target
    groups = records.groupby("patient_id").indices
    parity, metrics, physiology, a1 = {}, [], [], []
    for name, theta in parameters.items():
        for mode in prepared.futures:
            prediction, negative, error = forecast(prepared, mode, theta, native=True)
            parity[f"{name}/{mode}"] = error
            metrics.extend(curve_metric_rows(name, 42, mode, prediction, target, records))
            physiology.extend(phase7.validity_rows(name, 42, mode, prediction, negative, groups))
    for seed in SEEDS:
        theta = phase10.a1_parameters(data.final, seed, prepared.histories)
        for mode, controls in prepared.futures.items():
            prediction = phase6.native_forecast(prepared.replay, controls, theta)
            a1.extend(row for row in curve_metric_rows("A1", seed, mode, prediction, target, records)
                      if row["patient_id"] == "all")
    days = rule["days"]
    factors = prepared.profiles[days].log_factor
    application = list(phase9.application_rows(records, I1, 42, factors, strength, prepared.evidence[days]))
    same_timing = corrected[I1][:, TI] == parameters[A0][:, TI]
    for row in application:
        ix = slice(None) if row["patient_id"] == "all" else groups[row["patient_id"]]
        row["insulin_time_changed_windows"] = int((~same_timing[ix]).sum())
    return {
        "metrics": pd.DataFrame(metrics), "a1": pd.DataFrame(a1), "physiology": pd.DataFrame(physiology),
        "parameter_distributions": pd.DataFrame(parameter_rows(records, parameters)),
        "application": pd.DataFrame(application), "response_eligibility": prepared.eligibility,
    }, parity


def save_split(split, prepared, tables, audit):
    WORK.mkdir(parents=True, exist_ok=True)
    for label, frame in tables.items():
        frame.to_csv(WORK / f"{split}_{label}.csv", index=False)
    pooled = tables["metrics"].query("patient_id == 'all'")
    phase11.guarded_acceptance(pooled, tables["a1"]).to_csv(RESULTS / f"{split}_acceptance.csv", index=False)
    phase11.objective_checks(pooled).to_csv(RESULTS / f"{split}_objective.csv", index=False)
    write_json(RESULTS / f"{split}_audit.json", {**audit, **prepared.audit})


def check_anchor_parity(metrics, split):
    archived = pd.read_csv(ROOT / "phase11" / "pooled_metrics.csv")
    selected = archived[archived.split.eq(split)]
    keys = ["experiment", "scenario", "scope", "horizon_min"]
    measures = ["n", "mae", "threshold_accuracy", "low_threshold_accuracy", "normal_threshold_accuracy",
                "high_threshold_accuracy", "low_recall", "high_recall"]
    actual, old = (rows[rows.experiment.isin((A0, G2)) & rows.patient_id.eq("all")].set_index(keys)[measures].sort_index()
                   for rows in (metrics, selected))
    pd.testing.assert_frame_equal(actual, old, check_dtype=False, atol=1e-7, rtol=1e-6)


def pretest():
    plan, _, reference, config, g2 = verify_plan()
    configure_torch(reference.original)
    data = load_research_data()
    dev = data.frame[data.frame.split.eq("development")]
    windows = build_windows(dev, "development", stride=reference.original["window_stride_steps"])
    assignments = phase8.patient_folds(dev, read_json(phase8.CONFIG))
    pd.testing.assert_frame_equal(assignments, pd.read_csv(phase8.RESULTS / "fold_assignments.csv"), check_dtype=False)
    if len(windows.records) != plan["development_windows"]:
        raise ValueError("Development windows differ from the Phase 11 benchmark")
    settings = plan["insulin_settings"]
    prepared = prepare(dev, windows, data, reference, config, g2, settings, "development")
    scores, ranking, held = screen(prepared, assignments, plan["rules"], config, settings)
    chosen = next(rule for rule in plan["rules"] if rule["rule_id"] == ranking.iloc[0].rule_id)
    RESULTS.mkdir(exist_ok=True)
    files = {"fold_screen": scores, "development_ranking": ranking, "held_fold_scores": held,
             "fold_assignments": assignments, "development_response_eligibility": prepared.eligibility}
    for name, table in files.items():
        table.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(SELECTION, {"rule": chosen, "development": prepared.audit,
                           "evidence_sha256": {f"{n}.csv": sha256(RESULTS / f"{n}.csv") for n in files}})
    del prepared, windows
    windows, audit = phase55.load_validation(reference, data)
    prepared = prepare(data.frame[data.frame.split.eq("validation")], windows, data, reference, config, g2,
                       settings, "validation")
    tables, parity = evaluate(prepared, data, chosen, settings)
    check_anchor_parity(tables["metrics"], "validation")
    save_split("validation", prepared, tables, {**audit, "solver_max_delta_mg_dl": parity, "rule": chosen})
    print(f"Validated frozen {chosen['rule_id']}.", flush=True)


def validation_hashes():
    return {name: sha256(RESULTS / name) for name in
            ("validation_audit.json", "validation_acceptance.csv", "validation_objective.csv")}


def lock_selection():
    verify_plan()
    if LOCK.exists():
        raise ValueError("Phase 12 testing configuration is already locked")
    selection = read_json(SELECTION)
    if read_json(RESULTS / "validation_audit.json")["rule"] != selection["rule"]:
        raise ValueError("Validation did not use the development-selected rule")
    write_json(LOCK, {"plan_sha256": sha256(PLAN), "selection_sha256": sha256(SELECTION),
                      "validation_sha256": validation_hashes(), "rule": selection["rule"]})


def test():
    plan, final, reference, config, g2 = verify_plan()
    lock_commit = phase11.checked_commit(LOCK)
    lock = read_json(LOCK)
    selection = read_json(SELECTION)
    if (lock["plan_sha256"] != sha256(PLAN) or lock["selection_sha256"] != sha256(SELECTION)
            or lock["validation_sha256"] != validation_hashes() or lock["rule"] != selection["rule"]
            or any(sha256(RESULTS / name) != digest for name, digest in selection["evidence_sha256"].items())):
        raise ValueError("Development selection or validation evidence changed after locking")
    configure_torch(reference.original)
    WORK.mkdir(parents=True, exist_ok=True)
    with (WORK / "testing_started.txt").open("x") as marker:
        marker.write(f"{lock_commit} {datetime.now(timezone.utc).isoformat()}\n")
    rows = pd.read_parquet(DATASET, filters=[("split", "==", "testing")])
    rows["timestamp"] = pd.to_datetime(rows.timestamp)
    frame = padova.verify_test_rows(rows, plan["testing"])
    stride = reference.original["window_stride_steps"]
    windows = build_windows(frame, "testing", stride=stride)
    audit = phase10.audit_origins(frame.assign(segment=0), windows, stride)
    audit["deployment_inputs_sha256"] = padova.verify_proxy(windows)
    previous = read_json(ROOT / "phase10_5" / "provenance.json")["test_windows"]
    if any(previous[key] != value for key, value in audit.items()):
        raise ValueError("Insulin evaluation inputs differ from the locked Padova test windows")
    data = ResearchData(final, frame, {})
    prepared = prepare(frame, windows, data, reference, config, g2, plan["insulin_settings"], "testing")
    tables, parity = evaluate(prepared, data, lock["rule"], plan["insulin_settings"])
    check_anchor_parity(tables["metrics"], "testing")
    save_split("testing", prepared, tables, {**audit, "solver_max_delta_mg_dl": parity, "rule": lock["rule"],
                                            "testing_lock_commit": lock_commit, "testing_rows": len(frame),
                                            "expected_dataset_sha256": EXPECTED_DATASET_SHA,
                                            "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
                                            "historical_exposure": "exploratory_retest"})
    print(f"Retested all frozen variants on {len(windows.records):,} matched windows.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    for option in ("pretest", "lock", "test", "report"):
        actions.add_argument(f"--{option}", action="store_true")
    args = parser.parse_args()
    if args.pretest:
        pretest()
    elif args.lock:
        lock_selection()
    elif args.test:
        test()
    else:
        from phase12_reporting import save_report
        save_report()


if __name__ == "__main__":
    main()
