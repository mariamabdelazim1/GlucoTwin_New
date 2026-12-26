"""Screen and validate causal residual corrections without reading testing patients."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
import torch

import run_phase5_5 as phase55
import run_phase6 as phase6
import run_phase7 as phase7
import run_phase8 as phase8
import run_phase9 as phase9
import run_phase10 as phase10
import run_phase11 as phase11
import run_phase12 as phase12
from adaptive_calibration import origin_known_controls, rule_strength
from carb_calibration import PATIENT_KEY, meal_episodes
from common import (
    AUTHORIZED_DATASET_SHA, DATASET, EXPECTED_DATASET_SHA, FEATURES, HORIZON_INDEX, PREDICTIONS, REPO, ROOT,
    ResearchData, _checkpoint_split_map, build_windows, range_labels, read_json, sha256, verify_research_assets, write_json,
)
from phase6_reporting import curve_metric_rows
from residual_correction import adaptive_correction, apply_correction, component_correction, component_feedback
from run_phase3 import SCENARIOS, SEEDS
from run_phase4 import configure_torch
from run_phase13 import rank
from transition_metrics import diagnostic_rows

PLAN = ROOT / "phase14_plan.json"
RESULTS = ROOT / "phase14"
WORK = PREDICTIONS / "phase14"
SELECTION = RESULTS / "development_choice.json"
LOCK = RESULTS / "locked_validation_selection.json"
A0, G2 = "A0", "A0+G2"
FAMILIES = ("R1", "R2", "R3", "R4", "R5")


@dataclass(frozen=True)
class Forecasts:
    histories: torch.Tensor
    replay: np.ndarray
    futures: dict
    target: np.ndarray
    records: pd.DataFrame
    anchor: dict
    residual: np.ndarray
    audit: dict


def verify_plan():
    plan = read_json(PLAN)
    phase11.checked_commit(PLAN)
    for name, digest in plan["files"].items():
        if sha256(REPO / name) != digest:
            raise ValueError(f"Frozen Phase 14 input changed: {name}")
    final, _ = verify_research_assets()
    reference, config, provenance = phase9.benchmark()
    g2 = phase9.read_lock(provenance)["rules"]["G2"]
    if g2 != read_json(phase11.PLAN)["originals"][G2]["rule"]:
        raise ValueError("Frozen A0+G2 configuration differs from Phase 11")
    return plan, final, reference, config, g2


def load_split(final, split):
    if split not in {"development", "validation"}:
        raise ValueError("Phase 14 is restricted to development or validation")
    frame = pd.read_parquet(DATASET, filters=[("split", "==", split)])
    keys = ["dataset", "patient_id"]
    required = [*keys, "split", "timestamp", "cgm_measurement_timestamp", "source_minute_count", *FEATURES]
    frame["timestamp"] = pd.to_datetime(frame.timestamp)
    frame = frame.sort_values([*keys, "timestamp"]).reset_index(drop=True)
    registered = _checkpoint_split_map(final.checkpoint)
    expected = {key for key, value in registered.items() if value == split}
    actual = set(frame[keys].itertuples(index=False, name=None))
    if actual != expected or set(frame.split) != {split} or {key[0] for key in actual} != {"PadovaBaseline"}:
        raise ValueError("The cohort differs from the frozen Padova checkpoint split")
    if (frame[required].isna().any().any() or frame.duplicated([*keys, "timestamp"]).any()
            or not np.isfinite(frame[FEATURES]).all().all()
            or not frame.cgm_mg_dl.gt(0).all() or not frame[FEATURES[1:]].ge(0).all().all()
            or frame.groupby(keys).timestamp.diff().dropna().ne(pd.Timedelta(minutes=5)).any()
            or (pd.to_datetime(frame.cgm_measurement_timestamp) > frame.timestamp).any()):
        raise ValueError("A Padova observation violated its expected availability or value contract")
    return ResearchData(final, frame, {"loaded_split": split, "windows_source_rows": len(frame),
                                       "patients": len(expected), "testing_rows_loaded": False})


def prepare(data, windows, reference, config, g2, *, compare_a0):
    records = windows.records
    prep = read_json(phase7.CONFIG)
    episodes = meal_episodes(data.frame, records.split.iloc[0], prep)
    histories, replay, futures, target = phase7.forecast_inputs(windows)
    base, _ = phase6.estimate_reference(A0, 42, data, reference, histories)
    meal_base, _ = phase6.estimate_reference(A0, 42, data, reference, torch.from_numpy(episodes.history))
    factors, evidence, scored = phase9.calibrated_inputs(records, episodes, meal_base, config, prep)
    strength = rule_strength(g2, evidence[g2["days"]], config["g0"]["strength"])
    adaptive = phase11.corrected_parameters(base, factors, strength)

    anchor = {G2: {mode: phase6.native_forecast(replay, controls, adaptive) for mode, controls in futures.items()}}
    if compare_a0:
        anchor[A0] = {mode: phase6.native_forecast(replay, controls, base) for mode, controls in futures.items()}
    causal_controls = origin_known_controls(futures[SCENARIOS[0]])
    matches_proxy = np.array_equal(causal_controls, futures[SCENARIOS[1]])
    causal_history = anchor[G2][SCENARIOS[1]] if matches_proxy else phase6.native_forecast(replay, causal_controls, adaptive)
    if not np.isfinite(causal_history).all() or (causal_history <= 0).any():
        raise ValueError("Historical A0+G2 must produce positive finite forecasts")
    residual = target.astype(np.float64) - causal_history
    audit = {**data.compatibility, "eligible_g2_meals": len(episodes.records), "scored_g2_gains": scored,
             "windows": len(records), "causal_history_matches_deployment_proxy": bool(matches_proxy)}
    return Forecasts(histories, replay, futures, target, records, anchor, residual, audit)


def corrections(prepared, rules, plan):
    common = plan["residual"]
    methods = {(method, rule["recipe"]) for rule in rules for method in rule["methods"]}
    components = {
        (method, recipe): component_correction(
            prepared.records, prepared.residual, method, plan["recipes"][recipe], common,
        ) for method, recipe in sorted(methods)
    }
    feedback = {}
    for rule in rules:
        keys = [(method, rule["recipe"]) for method in rule["methods"]]
        if len(keys) == 1:
            yield rule, components[keys[0]]
            continue
        for key in keys:
            if key not in feedback:
                feedback[key] = component_feedback(prepared.records, prepared.residual, components[key], common)
        yield rule, adaptive_correction([components[key] for key in keys], [feedback[key] for key in keys], common)


def baseline_diagnostics(prepared, settings):
    """Report signed patient errors alongside the existing transition diagnostics."""
    diagnostics, directions = [], []
    records = prepared.records
    for patient, indexes in {"all": np.arange(len(records)), **records.groupby("patient_id").indices}.items():
        subset = replace(prepared, records=records.iloc[indexes].reset_index(drop=True))
        targets = prepared.target[indexes]
        for scenario, full in prepared.anchor[G2].items():
            prediction = full[indexes]
            for row in diagnostic_rows(scenario, prediction, targets, subset, settings):
                diagnostics.append({**row, "patient_id": patient})
            for horizon, index in HORIZON_INDEX.items():
                actual = targets[:, index]
                error = prediction[:, index].astype(np.float64) - actual
                ranges = range_labels(actual)
                for group in ("all", "low", "normal", "high"):
                    selected = error if group == "all" else error[ranges == group]
                    if not len(selected):
                        continue
                    directions.append({"scenario": scenario, "patient_id": patient, "horizon_min": horizon,
                                       "actual_range": group, "n": len(selected), "bias": float(selected.mean()),
                                       "underestimated": int((selected < 0.).sum()),
                                       "overestimated": int((selected > 0.).sum()),
                                       "exact": int((selected == 0.).sum())})
    return pd.DataFrame(diagnostics), pd.DataFrame(directions)


def screen(prepared, assignments, plan, config):
    records = prepared.records.merge(assignments, on=PATIENT_KEY, how="left", validate="many_to_one")
    if records.fold.isna().any():
        raise ValueError("Development windows are missing fold membership")
    folds = {fold: (rows.index.to_numpy(), rows.reset_index(drop=True).groupby("patient_id").indices)
             for fold, rows in records.groupby("fold", sort=True)}
    summaries = []
    for rule, correction in corrections(prepared, plan["rules"], plan):
        days = plan["recipes"][rule["recipe"]]["days"]
        for scenario, parent in prepared.anchor[G2].items():
            prediction = apply_correction(parent, correction)
            for fold, (ix, patients) in folds.items():
                result = phase12.compare_fold(prediction[ix], prepared.target[ix], parent[ix], patients, config["screen"])
                summaries.append({**{key: rule[key] for key in ("family", "rule_id", "recipe")},
                                  "methods": "+".join(rule["methods"]), "fold": fold, "days": days,
                                  "scenario": scenario, "active_windows": int(np.any(correction.values[ix] != 0, axis=1).sum()),
                                  **result})
    rows = pd.DataFrame(summaries)
    held = []
    for fold in folds:
        chosen = set(rank(rows[rows.fold.ne(fold)]).drop_duplicates("family").rule_id)
        held.append(rows[rows.fold.eq(fold) & rows.rule_id.isin(chosen)].assign(
            selected_on_folds=",".join(str(other) for other in folds if other != fold),
        ))
    return rows, rank(rows), pd.concat(held, ignore_index=True)


def develop():
    plan, final, reference, config, g2 = verify_plan()
    configure_torch(reference.original)
    data = load_split(final, "development")
    windows = build_windows(data.frame, "development", stride=reference.original["window_stride_steps"])
    assignments = phase8.patient_folds(data.frame, read_json(phase8.CONFIG))
    pd.testing.assert_frame_equal(assignments, pd.read_csv(phase8.RESULTS / "fold_assignments.csv"), check_dtype=False)
    if len(windows.records) != plan["development_windows"]:
        raise ValueError("Development window count changed")
    prepared = prepare(data, windows, reference, config, g2, compare_a0=False)
    diagnostics, directions = baseline_diagnostics(prepared, reference.phase3["evaluation"])
    scores, ranking, held = screen(prepared, assignments, plan, config)
    selected = set(ranking.drop_duplicates("family").rule_id)
    chosen = {rule["family"]: rule for rule in plan["rules"] if rule["rule_id"] in selected}
    if set(chosen) != set(FAMILIES):
        raise ValueError("Every family requires one development choice")
    RESULTS.mkdir(exist_ok=True)
    evidence = {
        "development_screen": scores, "development_ranking": ranking, "held_fold_scores": held,
        "fold_assignments": assignments, "development_error_diagnostics": diagnostics,
        "development_error_directions": directions,
    }
    for name, rows in evidence.items():
        rows.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(SELECTION, {"rules": chosen, "development": prepared.audit,
                           "evidence_sha256": {f"{name}.csv": sha256(RESULTS / f"{name}.csv") for name in evidence}})
    print("Screened all five residual families on development patients.", flush=True)


def lock_selection():
    verify_plan()
    choice = read_json(SELECTION)
    if LOCK.exists() or set(choice["rules"]) != set(FAMILIES):
        raise ValueError("Missing development settings or existing validation lock")
    if any(sha256(RESULTS / name) != digest for name, digest in choice["evidence_sha256"].items()):
        raise ValueError("Development evidence changed")
    write_json(LOCK, {"plan_sha256": sha256(PLAN), "selection_sha256": sha256(SELECTION), "rules": choice["rules"]})


def evaluate(prepared, data, selected, plan):
    records, actual = prepared.records, prepared.target
    metrics, a1, application = [], [], []
    for name, outputs in prepared.anchor.items():
        for mode, forecast in outputs.items():
            metrics.extend(curve_metric_rows(name, 42, mode, forecast, actual, records))
    for rule, correction in corrections(prepared, list(selected.values()), plan):
        family = rule["family"]
        for mode, parent in prepared.anchor[G2].items():
            forecast = apply_correction(parent, correction)
            metrics.extend(curve_metric_rows(family, 42, mode, forecast, actual, records))
        for patient, ix in {"all": np.arange(len(records)), **records.groupby("patient_id").indices}.items():
            active = np.any(correction.values[ix] != 0, axis=1)
            gaps = (records.origin.iloc[ix].to_numpy(dtype="datetime64[ns]")[active]
                    - correction.latest_release[ix][active]) / np.timedelta64(1, "m")
            if not np.isfinite(gaps).all() or (gaps < 0).any():
                raise AssertionError("A correction used an unavailable forecast outcome")
            application.append({
                "experiment": family, "patient_id": patient, "windows": len(ix), "adjusted_windows": int(active.sum()),
                "mean_abs_60m_correction": float(np.abs(correction.values[ix, HORIZON_INDEX[60]]).mean()),
                "max_abs_correction": float(np.abs(correction.values[ix]).max()),
                "min_completed_response_age_minutes": float(gaps.min()) if len(gaps) else None,
            })
    for seed in SEEDS:
        theta = phase10.a1_parameters(data.final, seed, prepared.histories)
        for mode, controls in prepared.futures.items():
            prediction = phase6.native_forecast(prepared.replay, controls, theta)
            a1.extend(row for row in curve_metric_rows("A1", seed, mode, prediction, actual, records)
                      if row["patient_id"] == "all")
    return {"metrics": pd.DataFrame(metrics), "a1": pd.DataFrame(a1), "application": pd.DataFrame(application)}


def validate():
    plan, final, reference, config, g2 = verify_plan()
    commit = phase11.checked_commit(LOCK)
    lock = read_json(LOCK)
    choice = read_json(SELECTION)
    if (lock["plan_sha256"] != sha256(PLAN) or lock["selection_sha256"] != sha256(SELECTION)
            or lock["rules"] != choice["rules"]
            or any(sha256(RESULTS / name) != digest for name, digest in choice["evidence_sha256"].items())):
        raise ValueError("The committed settings or development evidence changed")
    configure_torch(reference.original)
    data = load_split(final, "validation")
    windows, window_audit = phase55.load_validation(reference, data)
    prepared = prepare(data, windows, reference, config, g2, compare_a0=True)
    tables = evaluate(prepared, data, lock["rules"], plan)
    phase12.check_anchor_parity(tables["metrics"], "validation")
    WORK.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        rows.to_csv(WORK / f"{name}.csv", index=False)
    diagnostic, directions = baseline_diagnostics(prepared, reference.phase3["evaluation"])
    diagnostic.to_csv(RESULTS / "validation_error_diagnostics.csv", index=False)
    directions.to_csv(RESULTS / "validation_error_directions.csv", index=False)
    write_json(RESULTS / "validation_audit.json", {
        **prepared.audit, **window_audit, "validation_lock_commit": commit,
        "expected_dataset_sha256": EXPECTED_DATASET_SHA, "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
        "checkpoint_sha256": final.checkpoint_sha256, "parameters_modified": False, "testing_rows_loaded": False,
    })
    print(f"Validated all frozen residual variants on {len(windows.records):,} matched windows.", flush=True)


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
        from phase14_reporting import save_report
        save_report()


if __name__ == "__main__":
    main()
