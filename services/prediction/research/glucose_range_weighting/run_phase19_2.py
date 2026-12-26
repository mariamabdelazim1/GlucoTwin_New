"""Develop, lock, and validate frozen-model carbohydrate changes on Padova."""
from __future__ import annotations

import argparse
from itertools import combinations
from types import SimpleNamespace

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import run_phase6 as phase6
import run_phase7 as phase7
import run_phase8 as phase8
import run_phase10 as phase10
import run_phase11 as phase11
import run_phase14 as phase14
import run_phase15 as phase15
import run_phase19_1 as phase19
from carb_calibration import TG, correct_gastric_time, log_grid, meal_episodes
from carbohydrate_timing import (
    adaptive_time, delivery_evidence, delivery_template, path_times, simulate_absorption, spread_delivery,
)
from common import AUTHORIZED_DATASET_SHA, EXPECTED_DATASET_SHA, HORIZON_INDEX, REPO, ROOT, build_windows, read_json, sha256, write_json
from meal_context import matching_profiles, meal_context
from phase6_reporting import curve_metric_rows, metric_row
from physiology_diagnostics import simulate_batch
from residual_correction import apply_correction
from run_phase3 import SCENARIOS, SEEDS
from run_phase4 import configure_torch
from timing_metric_rows import describe, meal_peak_rows, meal_windows, peaks, trajectory_rows
from timing_state_diagnostics import egp_from_trace, forecast_batch, replay_batch

PLAN = ROOT / "phase19_2_plan.json"
RESULTS = ROOT / "phase19_2"
LOCK = RESULTS / "validation_lock.json"
A0, G2, G5 = phase19.A0, phase19.G2, phase19.G5
FAMILIES = ("C1", "C2", "C3", "C4", "C5")
MEASURES = ("mae", "low_mae", "normal_mae", "high_mae", "threshold_accuracy", "low_threshold_accuracy",
            "normal_threshold_accuracy", "high_threshold_accuracy", "low_recall", "high_recall",
            "low_false_positive_rate", "high_false_positive_rate", "false_low_count", "false_high_count",
            "missed_low_count", "missed_high_count")


def verify_plan():
    plan = read_json(PLAN)
    phase11.checked_commit(PLAN)
    for path, digest in plan["files"].items():
        if sha256(REPO / path) != digest:
            raise ValueError(f"Changed frozen Phase 19.2 input: {path}")
    return plan, phase19.verify_plan()


def historical_profiles(data, windows, reference, settings, profile_plan):
    """Preference between bounded tmax values for comparable completed meals."""
    prep = read_json(phase7.CONFIG)
    episodes = meal_episodes(data.frame, windows.records.split.iloc[0], prep)
    theta, _ = phase6.estimate_reference(A0, 42, data, reference, torch.from_numpy(episodes.history))
    grid = log_grid(prep)
    weights = np.ones(episodes.target.shape[1])
    weights[5:15] = profile_plan["early_weight"]
    target_peak, target_value, _ = peaks(episodes.target, np.zeros(len(theta), dtype=int))
    losses = np.empty((len(theta), len(grid)))
    for col, shift in enumerate(grid):
        trial = correct_gastric_time(theta, shift, 1.)
        forecast = simulate_batch(episodes.history[:, -73:], episodes.future, trial, np.full(len(theta), 70.))[0]
        peak, value, _ = peaks(forecast, np.zeros(len(theta), dtype=int))
        cost = np.average(np.abs(forecast - episodes.target), weights=weights, axis=1)
        cost += profile_plan["peak_height_weight"] * np.abs(value - target_value)
        cost += profile_plan["peak_index_weight"] * np.abs(peak - target_peak)
        losses[:, col] = np.where(np.isfinite(forecast).all(axis=1) & (forecast > 0.).all(axis=1), cost, 1000.)
    origins = meal_context(data.frame, windows.records, settings)
    historic = meal_context(data.frame, episodes.records.rename(columns={"meal_start": "origin"}), settings)
    profiles = matching_profiles(windows.records, origins, episodes.records, historic, losses, settings, grid,
                                 allow_independent=False)["size"]
    return profiles, len(theta)


def frozen(split, frozen_plan, plan):
    previous, _, gate, prior, final, reference, config, gastric_rule = frozen_plan
    configure_torch(reference.original)
    data = phase14.load_split(final, split)
    if split == "validation":
        windows, identity = phase19.phase55.load_validation(reference, data)
    else:
        windows = build_windows(data.frame, split, stride=reference.original["window_stride_steps"])
        identity = {"window_count": len(windows.records)}
    if len(windows.records) != previous["windows"][split]:
        raise ValueError("Window count differs from Phase 19.1")
    forecasts, theta, history, replay, futures, target = phase19.frozen_paths(
        data, windows, reference, config, gastric_rule, gate, prior, previous,
    )
    records = windows.records
    # Reconstruct the exact released correction object. Every candidate uses this fixed ledger.
    proxy = forecasts[G2][SCENARIOS[1]]
    ledger = SimpleNamespace(records=records, anchor={G2: {SCENARIOS[1]: proxy}},
                             residual=target.astype(float) - proxy)
    residual = next(phase14.corrections(ledger, [previous["r4_rule"]], prior))[1]
    _, correction = next(phase15.gated_choices(ledger, residual, [previous["gate_rule"]], gate, prior))
    if (correction.latest_release > records.origin.to_numpy(dtype="datetime64[ns]")).any():
        raise AssertionError("A gated correction used an unfinished forecast")
    for mode in SCENARIOS:
        np.testing.assert_array_equal(forecasts[G5][mode], apply_correction(forecasts[G2][mode], correction))
    settings = {**read_json(phase7.CONFIG), **plan["profile"]["context"]}
    profiles, meals = historical_profiles(data, windows, reference, settings, plan["profile"])
    # Pin the unmodified research solver and per-window exposure to the frozen reference.
    original, rates, negative = {}, {}, {}
    for name, parameters in theta.items():
        states, _ = replay_batch(replay, parameters)
        np.testing.assert_allclose(states[:, 0] * 18.01559 / (70. * .16), history[:, -1, 0], atol=1e-9, rtol=0)
        original[name], rates[name], negative[name] = {}, {}, {}
        for mode in SCENARIOS:
            trace = forecast_batch(states, futures[mode], parameters)
            original[name][mode] = trace[:, :, 0] * 18.01559 / (70. * .16)
            rates[name][mode] = trace[:, :, 9] / parameters[:, TG, None]
            negative[name][mode] = (egp_from_trace(trace, parameters) < 0.).sum(axis=1)
            np.testing.assert_allclose(original[name][mode], forecasts[name][mode], atol=.003, rtol=0)
    return SimpleNamespace(data=data, windows=windows, identity=identity, reference=reference, history=history,
                           replay=replay, futures=futures, target=target, records=records, refs=forecasts,
                           theta=theta, original=original[G2], rates=rates, negative=negative, correction=correction,
                           profiles=profiles, historical_meals=meals)


def personalize(prepared, rule, plan):
    profile = prepared.profiles[rule["days"]]
    valid = profile.count >= plan["profile"]["context"]["minimum_meals"]
    if (profile.latest_response_end[valid] > prepared.records.origin.to_numpy(dtype="datetime64[ns]")[valid]).any():
        raise AssertionError("A carbohydrate correction used an unfinished meal response")
    base = prepared.theta[G2]
    shift = np.where(valid, profile.log_factor - np.log(base[:, TG] / prepared.theta[A0][:, TG]), 0.)
    scale = profile.count / (profile.count + plan["profile"]["support_prior"])
    return correct_gastric_time(base, np.clip(scale * shift, -.35, .35), rule["blend"])


def candidate(prepared, rules, template, cuts, ix, *, summarize=False):
    indexed = prepared.theta[G2][ix]
    modes = {}
    by_family = {r["family"]: r for r in rules}
    theta = indexed
    if "C2" in by_family:
        theta = adaptive_time(theta, prepared.history[ix], by_family["C2"])
    if "C4" in by_family:
        theta = prepared.personalized[by_family["C4"]["id"]][ix]
    if "C3" in by_family:
        fast, slow, fraction = path_times(theta, by_family["C3"])
    else:
        fast, slow, fraction = theta[:, TG], theta[:, TG], 0.
    baseline_replay = prepared.replay[ix]
    for mode in SCENARIOS:
        baseline_control = prepared.futures[mode][ix]
        replay, future = baseline_replay, baseline_control
        deferred = np.zeros(len(ix))
        if "C1" in by_family:
            replay, future, deferred = spread_delivery(replay, future, template, cuts)
        used = (baseline_replay[:, :-1, 3] > 0.).any(axis=1) | (baseline_control[:, :, 2] > 0.).any(axis=1)
        if not ("C1" in by_family or "C3" in by_family):
            used &= theta[:, TG] != indexed[:, TG]
        raw = prepared.refs[G2][mode][ix].astype(float)
        rates = prepared.rates[G2][mode][ix].copy()
        max_mass_error = 0.
        if used.any():
            path, appearance, negative, mass, origin = simulate_absorption(
                replay[used], future[used], theta[used], fast[used], slow[used], fraction,
            )
            np.testing.assert_allclose(origin, replay[used, -1, 0], atol=1e-9, rtol=0)
            np.testing.assert_array_equal(negative, prepared.negative[G2][mode][ix][used])
            max_mass_error = float(np.abs(mass).max())
            if max_mass_error > 1e-8 or (appearance < 0.).any() or not np.isfinite(appearance).all():
                raise AssertionError("Invalid carbohydrate transit or lost carbohydrate mass")
            raw[used] += path - prepared.original[mode][ix][used]
            rates[used] = appearance
        if not np.isfinite(raw).all():
            raise AssertionError("Nonfinite candidate")
        corrected = apply_correction(raw, SimpleNamespace(values=prepared.correction.values[ix]))
        modes[mode] = (raw, corrected, rates, {
            "simulated_windows": int(used.sum()), "max_mass_error_g": max_mass_error,
            "deferred_windows": int((deferred > 0.).sum()), "deferred_g": float(deferred.sum()),
            **({f"fast_{k}": v for k, v in describe(fast).items()} if summarize else {}),
            **({f"slow_{k}": v for k, v in describe(slow).items()} if summarize else {}),
        })
    return modes


def deltas(candidate_row, reference):
    return {f"delta_{key}": (candidate_row[key] - reference[key]) * (100 if "accuracy" in key or "recall" in key
            or key.endswith("_rate") else 1) for key in MEASURES}


def strict_objective(change60, change120):
    return {
        "high60_improved": change60["delta_high_threshold_accuracy"] > 0.,
        "low60_preserved": change60["delta_low_threshold_accuracy"] >= 0.,
        "low60_recall_preserved": change60["delta_low_recall"] >= 0.,
        "normal60_preserved": change60["delta_normal_threshold_accuracy"] >= 0.,
        "mae60_preserved": change60["delta_mae"] <= 0.,
        "high60_recall_preserved": change60["delta_high_recall"] >= 0.,
        "false_alarms60_preserved": max(change60["delta_false_low_count"], change60["delta_false_high_count"]) <= 0.,
        "mae120_preserved": change120["delta_mae"] <= 0.,
        "high120_preserved": change120["delta_high_threshold_accuracy"] >= 0.,
        "overall120_preserved": change120["delta_threshold_accuracy"] >= 0.,
    }


def fold_score(prepared, modes, ix, fold, identifier, family, margins):
    for mode, (_, corrected, _, _) in modes.items():
        errors = {}
        for horizon in (60, 120):
            pos = HORIZON_INDEX[horizon]
            actual = prepared.target[ix, pos]
            baseline = metric_row(prepared.refs[G5][mode][ix, pos], actual)
            errors[horizon] = deltas(metric_row(corrected[:, pos], actual), baseline)
        checks = strict_objective(errors[60], errors[120])
        # Rank within a development risk budget, then prioritize high-range accuracy.
        failed = sum(errors[h][field] < limit if direction == "min" else errors[h][field] > limit
                     for h, field, direction, limit in margins)
        yield {"rule": identifier, "family": family, "fold": fold, "scenario": mode, "windows": len(ix),
               "risk_budget_violations": int(failed), "strict_checks_passed": sum(checks.values()),
               **{f"{k}_{h}": v for h, changes in errors.items() for k, v in changes.items()}}


def ranking(scores):
    columns = ["risk_budget_violations", "delta_high_threshold_accuracy_60", "delta_mae_60", "delta_mae_120"]
    return (scores.groupby(["family", "rule"], as_index=False)[columns].mean()
            .sort_values([*columns, "rule"], ascending=[True, False, True, True, True]))


def develop(plan, frozen_plan):
    prepared = frozen("development", frozen_plan, plan)
    prepared.personalized = {r["id"]: personalize(prepared, r, plan) for r in plan["rules"] if r["family"] == "C4"}
    assignments = phase8.patient_folds(prepared.data.frame, read_json(phase8.CONFIG))
    pd.testing.assert_frame_equal(assignments, pd.read_csv(phase8.RESULTS / "fold_assignments.csv"), check_dtype=False)
    diet = plan["delivery"]
    audit, evidence = delivery_evidence(prepared.data.frame, diet["steps"], diet["cuts"])
    all_patients = set(assignments.patient_id)
    folds = {}
    for fold, group in assignments.groupby("fold"):
        held = set(group.patient_id)
        ix = np.flatnonzero(prepared.records.patient_id.isin(held))
        folds[int(fold)] = (ix, delivery_template(evidence, all_patients - held, diet["min_support"], diet["steps"]))
    scores, candidates = [], {}

    def screen(family, rules):
        identifier = "+".join(rule["id"] for rule in rules)
        candidates[identifier] = rules
        for fold, (ix, template) in folds.items():
            modes = candidate(prepared, rules, template, diet["cuts"], ix)
            scores.extend(fold_score(prepared, modes, ix, fold, identifier, family, plan["selection_margins"]))
        print(f"Scored {identifier} across {len(folds)} held patient folds", flush=True)

    for rule in plan["rules"]:
        screen(rule["family"], [rule])
    selected = {row.family: candidates[row.rule] for row in ranking(pd.DataFrame(scores)).drop_duplicates("family").itertuples()}
    for first, second in combinations(selected.values(), 2):
        if {first[0]["family"], second[0]["family"]} != {"C2", "C4"}:
            screen("C5", first + second)
    scores = pd.DataFrame(scores)
    ranks = ranking(scores)
    scores.to_csv(RESULTS / "development_fold_scores.csv", index=False)
    ranks.to_csv(RESULTS / "development_ranking.csv", index=False)
    audit.to_csv(RESULTS / "meal_timing_audit.csv", index=False)
    assignments.to_csv(RESULTS / "development_folds.csv", index=False)
    chosen = {row.family: candidates[row.rule] for row in ranks.drop_duplicates("family").itertuples()}
    write_json(LOCK, {
        "plan_sha256": sha256(PLAN), "settings": chosen,
        "delivery_fractions": delivery_template(evidence, all_patients, diet["min_support"], diet["steps"]).tolist(),
        "fold_delivery_fractions": {str(k): v[1].tolist() for k, v in folds.items()},
        "development_sha256": {name: sha256(RESULTS / name) for name in (
            "development_fold_scores.csv", "development_ranking.csv", "meal_timing_audit.csv", "development_folds.csv",
        )},
    })


def validate(plan, frozen_plan):
    lock_commit = phase11.checked_commit(LOCK)
    lock = read_json(LOCK)
    if (lock["plan_sha256"] != sha256(PLAN) or set(lock["settings"]) != set(FAMILIES)
            or any(sha256(RESULTS / name) != digest for name, digest in lock["development_sha256"].items())):
        raise ValueError("Validation lock or development evidence changed")
    prepared = frozen("validation", frozen_plan, plan)
    prepared.personalized = {r["id"]: personalize(prepared, r, plan) for r in plan["rules"] if r["family"] == "C4"}
    records = prepared.records
    ix = np.arange(len(records))
    known = prepared.futures[SCENARIOS[0]]
    settings = prepared.reference.phase3["evaluation"]
    metrics, cohorts, peak_data, validity, mass, changes, objectives, a1 = [], [], [], [], [], [], [], []
    patients = records.groupby("patient_id").indices

    def report(name, mode, path, rates, negative):
        metrics.extend(curve_metric_rows(name, 42, mode, path, prepared.target, records))
        cohorts.extend(trajectory_rows(name, mode, path, prepared.target, known, records, settings))
        start, eligible = meal_windows(prepared.history, known)
        appearance_peak, appearance_rate, _ = peaks(rates[eligible], start[eligible])
        for row in meal_peak_rows(name, path, prepared.target, known, prepared.history):
            peak_data.append({**row, "scenario": mode,
                              "appearance_peak_minutes": float(np.median(5. * (appearance_peak + 1 - start[eligible]))),
                              "appearance_peak_rate_mmol_min": float(np.median(appearance_rate))})
        validity.extend(phase7.validity_rows(name, 42, mode, path, negative, patients))

    for name, outputs in prepared.refs.items():
        source = A0 if name == A0 else G2
        for mode, path in outputs.items():
            report(name, mode, path, prepared.rates[source][mode], prepared.negative[source][mode])
    for name, rules in lock["settings"].items():
        for mode, (raw, corrected, rates, balance) in candidate(
            prepared, rules, np.asarray(lock["delivery_fractions"]), plan["delivery"]["cuts"], ix, summarize=True,
        ).items():
            mass.append({"experiment": name, "scenario": mode, **balance})
            for label, path in ((f"{name}-raw", raw), (name, corrected)):
                report(label, mode, path, rates, prepared.negative[G2][mode])
    metrics = pd.DataFrame(metrics)
    phase19.check_validation(metrics)
    pooled = metrics[metrics.patient_id.eq("all")]
    for (mode, scope, horizon), group in pooled.groupby(["scenario", "scope", "horizon_min"]):
        group = group.set_index("experiment")
        for name, row in group.iterrows():
            for reference in (G5, G2):
                changes.append({"experiment": name, "reference": reference, "scenario": mode, "scope": scope,
                                "horizon_min": horizon, **deltas(row, group.loc[reference])})
    changes = pd.DataFrame(changes)
    for (name, mode), group in changes.query("reference == @G5 and scope == 'endpoint'").groupby(["experiment", "scenario"]):
        if name in FAMILIES:
            target = group.set_index("horizon_min")
            checks = strict_objective(target.loc[60], target.loc[120])
            objectives.append({"experiment": name, "scenario": mode, **checks, "objective_met": all(checks.values())})
    for seed in SEEDS:
        theta = phase10.a1_parameters(prepared.data.final, seed, torch.from_numpy(prepared.history))
        for mode in SCENARIOS:
            path = phase6.native_forecast(prepared.replay, prepared.futures[mode], theta)
            a1.extend(row for row in curve_metric_rows("A1", seed, mode, path, prepared.target, records)
                      if row["patient_id"] == "all")
    guarded = pooled[pooled.experiment.isin([A0, G2, G5, *FAMILIES])]
    acceptance = phase11.guarded_acceptance(guarded, pd.DataFrame(a1))
    equal = (metrics[~metrics.patient_id.eq("all")].groupby(["experiment", "scenario", "scope", "horizon_min"])
             [list(MEASURES)].mean().reset_index())
    tables = {"validation_metrics": metrics, "validation_changes": changes, "validation_cohorts": pd.DataFrame(cohorts),
              "validation_peaks": pd.DataFrame(peak_data), "validation_physiology": pd.DataFrame(validity),
              "validation_delivery": pd.DataFrame(mass), "validation_guardrails": acceptance,
              "validation_strict_objective": pd.DataFrame(objectives), "validation_equal_patient": equal}
    for name, table in tables.items():
        table.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(RESULTS / "validation_audit.json", {
        **prepared.data.compatibility, **prepared.identity, "validation_lock_commit": lock_commit,
        "expected_dataset_sha256": EXPECTED_DATASET_SHA, "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
        "checkpoint_sha256": prepared.data.final.checkpoint_sha256, "testing_rows_loaded": False,
        "historical_meals_scored": prepared.historical_meals, "frozen_reference_parity": True,
    })
    print(f"Validated all locked variants on {len(records):,} matched windows.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("develop", "validate"))
    stage = parser.parse_args().stage
    plan, frozen_plan = verify_plan()
    RESULTS.mkdir(exist_ok=True)
    with threadpool_limits(limits=2):
        if stage == "develop":
            if LOCK.exists():
                raise ValueError("A validation lock already exists")
            develop(plan, frozen_plan)
        else:
            validate(plan, frozen_plan)


if __name__ == "__main__":
    main()
