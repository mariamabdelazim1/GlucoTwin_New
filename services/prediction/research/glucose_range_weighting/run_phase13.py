"""Select and test context-aware gastric personalization around frozen G2."""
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
import run_phase12 as phase12
from adaptive_calibration import rule_strength
from carb_calibration import PATIENT_KEY, TG, log_grid, meal_episodes, meal_response_losses
from common import (
    AUTHORIZED_DATASET_SHA, DATASET, EXPECTED_DATASET_SHA, HORIZON_INDEX, INDEPENDENT_SPLIT, PREDICTIONS, REPO, ROOT,
    ResearchData, build_windows, load_research_data, read_json, sha256, verify_research_assets, write_json,
)
from meal_context import FEATURES, context_adjustment, matching_profiles, meal_context
from phase6_reporting import curve_metric_rows, metric_row
from physiology_diagnostics import simulate_batch
from run_phase3 import SEEDS
from run_phase4 import configure_torch

PLAN = ROOT / "phase13_plan.json"
RESULTS = ROOT / "phase13"
WORK = PREDICTIONS / "phase13"
SELECTION = RESULTS / "development_choice.json"
LOCK = RESULTS / "locked_test_selection.json"
BASELINE, M0 = "A0", "M0"
FAMILIES = ("M1", "M2", "M3", "M4", "M5")


@dataclass
class Prepared:
    histories: torch.Tensor
    replay: np.ndarray
    futures: dict
    target: np.ndarray
    records: pd.DataFrame
    parameters: dict
    context: pd.DataFrame
    profiles: dict
    original_log: np.ndarray
    audit: dict


def verify_plan():
    plan = read_json(PLAN)
    phase11.checked_commit(PLAN)
    for name, digest in plan["files"].items():
        if sha256(REPO / name) != digest:
            raise ValueError(f"Frozen Phase 13 input changed: {name}")
    final, _ = verify_research_assets()
    reference, config, provenance = phase9.benchmark()
    g2 = phase9.read_lock(provenance)["rules"]["G2"]
    if g2 != read_json(phase11.PLAN)["originals"]["A0+G2"]["rule"]:
        raise ValueError("Phase 11 gastric correction changed")
    return plan, final, reference, config, g2


def prepare(frame, windows, data, reference, config, g2, settings, split):
    independent = split == "testing"
    role = INDEPENDENT_SPLIT if independent else split
    if independent:
        frame = frame.assign(split=role)
        windows = replace(windows, records=windows.records.assign(split=role))
    prep = read_json(phase7.CONFIG)
    episodes = meal_episodes(frame, role, prep, allow_independent=independent)
    histories, replay, futures, target = phase7.forecast_inputs(windows)
    records = windows.records
    original, _ = phase6.estimate_reference(BASELINE, 42, data, reference, histories)
    meal_theta, _ = phase6.estimate_reference(BASELINE, 42, data, reference, torch.from_numpy(episodes.history))
    factors, evidence, scored = phase9.calibrated_inputs(
        records, episodes, meal_theta, config, prep, allow_independent=independent,
    )
    strength = rule_strength(g2, evidence[g2["days"]], config["g0"]["strength"])
    gastric = phase11.corrected_parameters(original, factors, strength)

    origin_context = meal_context(frame, records, settings)
    historic_context = meal_context(frame, episodes.records.rename(columns={"meal_start": "origin"}), settings)
    grid = log_grid(prep)
    losses, invalid = meal_response_losses(episodes, meal_theta, grid)
    profile_settings = {**prep, **{k: settings[k] for k in ("lookback_days", "minimum_meals")}}
    profiles = matching_profiles(records, origin_context, episodes.records, historic_context, losses,
                                 profile_settings, grid, allow_independent=independent)
    audit = {"windows": len(records), "eligible_historical_meals": len(episodes.records),
             "scored_g2_meal_gains": scored, "historic_grid_invalid_scores": int(invalid.sum()),
             "origins_with_context": int(origin_context.meal_age_minutes.notna().sum())}
    return Prepared(histories, replay, futures, target, records, {BASELINE: original, M0: gastric}, origin_context,
                    profiles, factors * strength, audit)


def parameters(prepared, rule, settings):
    shift, components, last = context_adjustment(rule, prepared.profiles, prepared.original_log, settings)
    theta = phase11.corrected_parameters(prepared.parameters[M0], shift, np.ones(len(shift)))
    if (last > prepared.records.origin.to_numpy(dtype="datetime64[ns]")).any():
        raise AssertionError("A contextual correction used a future response")
    return theta, components, last


def forecast_candidate(prepared, mode, theta, parent, parent_negative, *, native):
    active = theta[:, TG] != prepared.parameters[M0][:, TG]
    prediction = parent.copy()
    if not active.any():
        return prediction, 0.
    replay = prepared.replay[active]
    controls = prepared.futures[mode][active]
    replica, _, negative = simulate_batch(replay, controls, theta[active], np.full(int(active.sum()), 70.))
    np.testing.assert_array_equal(negative, parent_negative[active])
    if native:
        native_subset = phase6.native_forecast(replay, controls, theta[active])
        np.testing.assert_allclose(replica, native_subset, rtol=0., atol=.003)
        prediction[active] = native_subset
        return prediction, float(np.max(np.abs(replica - native_subset)))
    prediction[active] = replica
    return prediction, 0.


def rank(rows):
    return rows.groupby(["family", "rule_id", "days"], as_index=False).agg(
        passing_cells=("screen_pass", "sum"), equal_patient_balanced_accuracy_gain=("equal_patient_balanced_accuracy_delta", "mean"),
        mae_delta=("mae_delta", "mean"),
    ).sort_values(["family", "passing_cells", "equal_patient_balanced_accuracy_gain", "mae_delta", "days", "rule_id"],
                  ascending=[True, False, False, True, True, True])


def screen(prepared, assignments, rules, config, settings):
    records = prepared.records.merge(assignments, on=PATIENT_KEY, how="left", validate="many_to_one")
    if records.fold.isna().any():
        raise ValueError("Development windows are missing fold membership")
    groups = {fold: (rows.index.to_numpy(), rows.reset_index(drop=True).groupby("patient_id").indices)
              for fold, rows in records.groupby("fold", sort=True)}
    anchors = {mode: phase12.forecast(prepared, mode, prepared.parameters[M0], native=False)
               for mode in prepared.futures}
    scores = []
    for rule in rules:
        theta, support, _ = parameters(prepared, rule, settings)
        for mode, (baseline, negative, _) in anchors.items():
            prediction, _ = forecast_candidate(prepared, mode, theta, baseline, negative, native=False)
            for fold, (ix, patients) in groups.items():
                result = phase12.compare_fold(prediction[ix], prepared.target[ix], baseline[ix], patients, config["screen"])
                scores.append({"family": rule["family"], "rule_id": rule["rule_id"], "days": rule["days"],
                               "features": "+".join(rule["features"]), "fold": fold, "scenario": mode,
                               "supported_windows": int((support[ix] > 0).sum()), **result})
        print(f"Screened {rule['rule_id']} on three development folds.", flush=True)
    rows = pd.DataFrame(scores)
    held = []
    for fold in groups:
        chosen = set(rank(rows[rows.fold.ne(fold)]).drop_duplicates("family").rule_id)
        held.append(rows[rows.fold.eq(fold) & rows.rule_id.isin(chosen)].assign(
            selected_on_folds=",".join(str(key) for key in groups if key != fold),
        ))
    return rows, rank(rows), pd.concat(held, ignore_index=True)


def strata_rows(name, mode, prediction, target, context):
    for feature in FEATURES:
        for label, ix in context.groupby(feature).indices.items():
            for horizon, pos in HORIZON_INDEX.items():
                yield {"experiment": name, "seed": 42, "scenario": mode, "scope": "endpoint",
                       "horizon_min": horizon, "feature": feature, "category": label,
                       **metric_row(prediction[ix, pos], target[ix, pos])}


def evaluate(prepared, data, rules, settings):
    records, target = prepared.records, prepared.target
    groups = records.groupby("patient_id").indices
    metrics, strata, physiology, application, a1 = [], [], [], [], []
    parity, inspection = {}, {}

    def append(name, mode, prediction, negative):
        metrics.extend(curve_metric_rows(name, 42, mode, prediction, target, records))
        strata.extend(strata_rows(name, mode, prediction, target, prepared.context))
        physiology.extend(phase7.validity_rows(name, 42, mode, prediction, negative, groups))

    for name, theta in prepared.parameters.items():
        for mode in prepared.futures:
            prediction, negative, error = phase12.forecast(prepared, mode, theta, native=True)
            append(name, mode, prediction, negative)
            parity[f"{name}/{mode}"] = error
            if name == M0:
                inspection[mode] = (prediction, negative)
    for name, rule in rules.items():
        theta, support, last = parameters(prepared, rule, settings)
        changed = theta[:, TG] != prepared.parameters[M0][:, TG]
        for mode, (benchmark, negative) in inspection.items():
            prediction, error = forecast_candidate(prepared, mode, theta, benchmark, negative, native=True)
            append(name, mode, prediction, negative)
            parity[f"{name}/{mode}"] = error
        origin = records.origin.to_numpy(dtype="datetime64[ns]")
        for patient, ix in {"all": np.arange(len(records)), **groups}.items():
            supported = support[ix] > 0
            age = (origin[ix][supported] - last[ix][supported]) / np.timedelta64(1, "m")
            if not np.isfinite(age).all() or (age < 0).any():
                raise AssertionError("Missing or future response release")
            application.append({"experiment": name, "patient_id": patient, "windows": len(ix),
                                "context_windows": int(prepared.context.meal_age_minutes.iloc[ix].notna().sum()),
                                "supported_windows": int(supported.sum()), "changed_windows": int(changed[ix].sum()),
                                "min_release_age_minutes": float(age.min()) if len(age) else None,
                                "mean_tmax_g": float(theta[ix, TG].mean())})
    for seed in SEEDS:
        theta = phase10.a1_parameters(data.final, seed, prepared.histories)
        for mode, controls in prepared.futures.items():
            forecast = phase6.native_forecast(prepared.replay, controls, theta)
            a1.extend(row for row in curve_metric_rows("A1", seed, mode, forecast, target, records)
                      if row["patient_id"] == "all")
    return {"metrics": pd.DataFrame(metrics), "strata": pd.DataFrame(strata), "physiology": pd.DataFrame(physiology),
            "application": pd.DataFrame(application), "a1": pd.DataFrame(a1)}, parity


def save_split(split, prepared, tables, audit):
    WORK.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(exist_ok=True)
    for key, table in tables.items():
        table.to_csv(WORK / f"{split}_{key}.csv", index=False)
    pooled = tables["metrics"].query("patient_id == 'all'")
    phase11.guarded_acceptance(pooled, tables["a1"]).to_csv(RESULTS / f"{split}_acceptance.csv", index=False)
    phase11.objective_checks(pooled).to_csv(RESULTS / f"{split}_objective.csv", index=False)
    write_json(RESULTS / f"{split}_audit.json", {**audit, **prepared.audit})


def pretest():
    plan, _, reference, config, g2 = verify_plan()
    configure_torch(reference.original)
    data = load_research_data()
    dev = data.frame[data.frame.split.eq("development")]
    windows = build_windows(dev, "development", stride=reference.original["window_stride_steps"])
    assignments = phase8.patient_folds(dev, read_json(phase8.CONFIG))
    pd.testing.assert_frame_equal(assignments, pd.read_csv(phase8.RESULTS / "fold_assignments.csv"), check_dtype=False)
    if len(windows.records) != plan["development_windows"]:
        raise ValueError("The development cohort changed")
    settings = plan["context"]
    prepared = prepare(dev, windows, data, reference, config, g2, settings, "development")
    scores, ranking, held = screen(prepared, assignments, plan["rules"], config, settings)
    selected = set(ranking.drop_duplicates("family").rule_id)
    chosen = {rule["family"]: rule for rule in plan["rules"] if rule["rule_id"] in selected}
    if set(chosen) != set(FAMILIES):
        raise ValueError("Every contextual family requires a development selection")
    RESULTS.mkdir(exist_ok=True)
    files = {"fold_screen": scores, "development_ranking": ranking, "held_fold_scores": held,
             "fold_assignments": assignments}
    for name, table in files.items():
        table.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(SELECTION, {"rules": chosen, "development": prepared.audit,
                           "evidence_sha256": {f"{name}.csv": sha256(RESULTS / f"{name}.csv") for name in files}})
    del prepared, windows
    windows, audit = phase55.load_validation(reference, data)
    prepared = prepare(data.frame[data.frame.split.eq("validation")], windows, data, reference, config, g2,
                       settings, "validation")
    tables, parity = evaluate(prepared, data, chosen, settings)
    phase12.check_anchor_parity(tables["metrics"].replace({"experiment": {M0: "A0+G2"}}), "validation")
    save_split("validation", prepared, tables, {**audit, "solver_max_delta_mg_dl": parity, "rules": chosen})
    print("Validated all selected meal-context configurations.", flush=True)


def validation_hashes():
    names = ("validation_audit.json", "validation_acceptance.csv", "validation_objective.csv")
    return {name: sha256(RESULTS / name) for name in names}


def lock_selection():
    verify_plan()
    selection = read_json(SELECTION)
    if LOCK.exists() or read_json(RESULTS / "validation_audit.json")["rules"] != selection["rules"]:
        raise ValueError("Existing lock or validation rules differ from development")
    write_json(LOCK, {"plan_sha256": sha256(PLAN), "selection_sha256": sha256(SELECTION),
                      "validation_sha256": validation_hashes(), "rules": selection["rules"]})


def test():
    plan, final, reference, config, g2 = verify_plan()
    commit = phase11.checked_commit(LOCK)
    lock = read_json(LOCK)
    selection = read_json(SELECTION)
    if (lock["plan_sha256"] != sha256(PLAN) or lock["selection_sha256"] != sha256(SELECTION)
            or lock["validation_sha256"] != validation_hashes() or lock["rules"] != selection["rules"]
            or any(sha256(RESULTS / name) != digest for name, digest in selection["evidence_sha256"].items())):
        raise ValueError("The committed testing selection or evidence changed")
    configure_torch(reference.original)
    WORK.mkdir(parents=True, exist_ok=True)
    with (WORK / "testing_started.txt").open("x") as marker:
        marker.write(f"{commit} {datetime.now(timezone.utc).isoformat()}\n")
    rows = pd.read_parquet(DATASET, filters=[("split", "==", "testing")])
    rows["timestamp"] = pd.to_datetime(rows.timestamp)
    frame = padova.verify_test_rows(rows, plan["testing"])
    stride = reference.original["window_stride_steps"]
    windows = build_windows(frame, "testing", stride=stride)
    audit = phase10.audit_origins(frame.assign(segment=0), windows, stride)
    audit["deployment_inputs_sha256"] = padova.verify_proxy(windows)
    previous = read_json(ROOT / "phase10_5" / "provenance.json")["test_windows"]
    if any(previous[key] != value for key, value in audit.items()):
        raise ValueError("Contextual evaluation inputs differ from the locked Padova test windows")
    data = ResearchData(final, frame, {})
    settings = plan["context"]
    prepared = prepare(frame, windows, data, reference, config, g2, settings, "testing")
    tables, parity = evaluate(prepared, data, lock["rules"], settings)
    phase12.check_anchor_parity(tables["metrics"].replace({"experiment": {M0: "A0+G2"}}), "testing")
    save_split("testing", prepared, tables, {**audit, "solver_max_delta_mg_dl": parity, "rules": lock["rules"],
                                            "testing_lock_commit": commit, "testing_rows": len(frame),
                                            "expected_dataset_sha256": EXPECTED_DATASET_SHA,
                                            "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
                                            "historical_exposure": "exploratory_retest"})
    print(f"Retested all selected variants on {len(windows.records):,} matched windows.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    for option in ("pretest", "lock", "test", "report"):
        options.add_argument(f"--{option}", action="store_true")
    args = parser.parse_args()
    if args.pretest:
        pretest()
    elif args.lock:
        lock_selection()
    elif args.test:
        test()
    else:
        from phase13_reporting import save_report
        save_report()


if __name__ == "__main__":
    main()
