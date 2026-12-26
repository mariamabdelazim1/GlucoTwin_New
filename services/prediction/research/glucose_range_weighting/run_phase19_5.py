"""Develop, lock and validate insulin corrections on frozen Padova research models."""
from __future__ import annotations

import argparse
from itertools import product
from types import SimpleNamespace

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import run_phase6 as phase6
import run_phase7 as phase7
import run_phase8 as phase8
import run_phase9 as phase9
import run_phase10 as phase10
import run_phase11 as phase11
import run_phase19_2 as phase192
import run_phase19_3 as phase193
from adaptive_calibration import rule_strength
from carb_calibration import meal_episodes
from common import AUTHORIZED_DATASET_SHA, EXPECTED_DATASET_SHA, HORIZON_INDEX, REPO, ROOT, optimize, read_json, sha256, write_json
from evaluate_phase19_4 import apply_s3
from insulin_calibration import TI, insulin_episodes
from insulin_dynamics import (
    ADAPTIVE_SENSITIVITY, SENSITIVITY, historical_shift, insulin_change, origin_context, robust_profiles, static_shift,
)
from phase6_reporting import curve_metric_rows, metric_row
from residual_correction import apply_correction
from run_phase3 import SCENARIOS, SEEDS
from timing_metric_rows import insulin_peak_rows, meal_peak_rows, meal_windows, peaks, trajectory_rows
from timing_state_diagnostics import forecast_batch, glucose_from_trace, replay_batch

PLAN = ROOT / "phase19_5_plan.json"
RESULTS = ROOT / "phase19_5"
LOCK = RESULTS / "validation_lock.json"
A0, G5, C4 = phase193.A0, phase193.G5, phase193.C4
REFERENCES = (A0, G5, C4, "S3")
FAMILIES = ("I1", "I2", "I3", "I4", "I5", "I6")
CHANGE_INDEX = (TI, *SENSITIVITY)


def verify():
    plan = read_json(PLAN)
    commit = phase11.checked_commit(PLAN)
    for name, digest in plan["files"].items():
        if sha256(REPO / name) != digest:
            raise ValueError(f"Frozen Phase 19.5 input changed: {name}")
    s3_plan, _, cplan, prior, clock = phase193.verify()
    s3_rule = read_json(phase193.LOCK)["rules"]["S3"]
    if phase11.checked_commit(phase193.LOCK) != plan["s3_lock_commit"]:
        raise ValueError("S3 lock changed")
    return plan, commit, s3_plan, s3_rule, cplan, prior, clock


def episode_anchors(prepared, episodes, cplan, prior, clock):
    """Compute the historical C4 correction at each bolus origin before scoring its response."""
    phase7_settings = read_json(phase7.CONFIG)
    context = {**phase7_settings, **cplan["profile"]["context"]}
    origins = episodes.records.rename(columns={"meal_start": "origin"})
    bolus, _ = phase6.estimate_reference(A0, 42, prepared.data, prepared.reference, torch.from_numpy(episodes.history))
    meals = meal_episodes(prepared.data.frame, prepared.records.split.iloc[0], phase7_settings)
    base, _ = phase6.estimate_reference(A0, 42, prepared.data, prepared.reference, torch.from_numpy(meals.history))
    gastric_config, g2_rule = prior[-2:]
    factor, evidence, _ = phase9.calibrated_inputs(origins, meals, base, gastric_config, phase7_settings)
    strength = rule_strength(g2_rule, evidence[g2_rule["days"]], gastric_config["g0"]["strength"])
    gastric = phase11.corrected_parameters(bolus, factor, strength)
    profiles, _ = phase192.historical_profiles(
        prepared.data, SimpleNamespace(records=origins), prepared.reference, context, cplan["profile"],
    )
    c4_input = SimpleNamespace(records=origins, theta={A0: bolus, phase192.G2: gastric}, profiles=profiles)
    rule, = clock["settings"][C4]
    return phase192.personalize(c4_input, rule, cplan)


def prepare(split, plan, s3_plan, s3_rule, cplan, prior, clock):
    current = phase193.prepare(split, cplan, prior, clock)
    ix = np.arange(len(current.records))
    s3, _, _, _ = phase193.estimate(current, s3_rule, s3_plan, ix)
    s3_paths, _, negative, _ = phase193.predict(current, s3, ix, report=True)
    current.refs["S3"] = {mode: pair[1] for mode, pair in s3_paths.items()}
    current.refs["S3-raw"] = {mode: pair[0] for mode, pair in s3_paths.items()}
    current.negative["S3"] = negative
    current.s3_states = s3
    current.context = origin_context(current.history, current.anchor, plan["context"])
    episodes, audit = insulin_episodes(current.data.frame, split, plan["historical"])
    bolus = episode_anchors(current, episodes, cplan, prior, clock)
    current.eligibility = audit
    current.profiles = {}
    current.insulin_summary = {
        "eligible_responses": len(episodes.records),
        "with_coannounced_meal": int(episodes.records.coannounced_meal_g.gt(0).sum()),
        "history_with_logged_bolus": int((current.context.insulin_on_board > 0.).sum()),
    }
    for key, kind in (("I4", "timing"), ("I5", "sensitivity")):
        profile, evidence, invalid = robust_profiles(current.records, episodes, bolus, plan["historical"], kind)
        current.profiles[key] = (profile, evidence)
        current.insulin_summary[f"{key}_invalid_grid_responses"] = invalid
    return current


def prepare_rules(prepared, plan):
    shifts = {}
    for rule in plan["rules"]:
        family = rule["family"]
        if family in ("I1", "I2"):
            shifts[rule["id"]] = static_shift(rule, prepared.context)
            continue
        profiles, evidence = prepared.profiles[family]
        days = rule["days"]
        shift = historical_shift(prepared.records, prepared.context, profiles[days], evidence[days], rule, plan["historical"])
        shifts[rule["id"]] = shift if family == "I4" else shift[:, None] * np.asarray(ADAPTIVE_SENSITIVITY)
    return shifts


def candidate_prediction(prepared, rules, shifts, s3_plan, s3_rule, *, ekf, traces=False):
    timing, sensitivity = 0., None
    for rule in rules:
        change = shifts[rule["id"]]
        if rule["family"] in ("I1", "I4"):
            timing = change
        else:
            sensitivity = change
    theta = insulin_change(prepared.c4_theta, timing, sensitivity)
    original = prepared.c4_theta
    fixed = sorted(set(range(theta.shape[1])) - set(CHANGE_INDEX))
    np.testing.assert_array_equal(theta[:, fixed], original[:, fixed])
    if (theta.astype(float) < np.asarray(optimize.LOWER).astype(theta.dtype)).any() or (
        theta.astype(float) > np.asarray(optimize.UPPER).astype(theta.dtype)
    ).any():
        raise AssertionError("Insulin correction left the frozen parameter bounds")
    active = np.any(theta != original, axis=1)
    parent = "S3" if ekf else C4
    states = (prepared.s3_states if ekf else prepared.anchor).copy()
    fallback = 0
    if active.any():
        anchor, _ = replay_batch(prepared.replay[active], theta[active])
        if ekf:
            anchor, _, fallback = apply_s3(prepared.replay[active], theta[active], anchor, s3_plan, s3_rule)
        states[active] = anchor
    np.testing.assert_allclose(glucose_from_trace(states), prepared.history[:, -1, 0], rtol=0., atol=1e-9)
    output = {}
    for mode in SCENARIOS:
        controls = prepared.futures[mode]
        path = forecast_batch(states, controls, theta)
        if not np.isfinite(path).all():
            raise ValueError("Nonfinite insulin simulation")
        if ekf:
            old = glucose_from_trace(forecast_batch(prepared.s3_states, controls, original))
        else:
            old = prepared.anchor_path[mode]
        raw = prepared.refs[f"{parent}-raw"][mode] + (glucose_from_trace(path) - old)
        raw[~active] = prepared.refs[f"{parent}-raw"][mode][~active]
        corrected = apply_correction(raw, prepared.correction)
        negative = (path[:, :, 7] > 1.).sum(axis=1)
        invalid = (path[:, :, 1:] < 0.).any(axis=(1, 2)) | (states[:, 1:] < 0.).any(axis=1)
        output[mode] = SimpleNamespace(raw=raw, corrected=corrected, negative=negative,
                                       invalid=invalid, trace=path if traces else None)
    return output, theta, active, fallback


def screen_rule(prepared, output, masks, parent, family, name, plan):
    for fold, ix in masks.items():
        for mode, values in output.items():
            changes = {}
            for h in (60, 120):
                pos = HORIZON_INDEX[h]
                actual = prepared.target[ix, pos]
                changes[h] = phase192.deltas(metric_row(values.corrected[ix, pos], actual),
                                              metric_row(prepared.refs[parent][mode][ix, pos], actual))
            margin_fails = sum(changes[h][key] < limit if direction == "min" else changes[h][key] > limit
                               for h, key, direction, limit in plan["margins"])
            baseline_egp = prepared.negative["S3" if parent == "S3" else phase192.G2][mode]
            egp_delta = 100. * ((values.negative[ix] > 0).mean() - (baseline_egp[ix] > 0).mean())
            margin_fails += int(egp_delta > plan["screen_egp_margin_pp"])
            numerical = (values.raw[ix] <= 0.).any() or values.invalid[ix].any()
            margin_fails += int(numerical) * (len(plan["margins"]) + 1)
            yield {"family": family, "rule": name, "fold": fold, "scenario": mode, "windows": len(ix),
                   "reference": parent, "risk_margin_misses": margin_fails, "negative_egp_delta_pp": egp_delta,
                   "mean_low_high_accuracy_gain_60": (changes[60]["delta_low_threshold_accuracy"]
                                                      + changes[60]["delta_high_threshold_accuracy"]) / 2.,
                   **{f"{key}_{h}": value for h, fields in changes.items() for key, value in fields.items()}}


def rank(rows):
    metrics = ["risk_margin_misses", "mean_low_high_accuracy_gain_60", "delta_mae_60", "delta_mae_120"]
    return (pd.DataFrame(rows).groupby(["family", "rule"], as_index=False)[metrics].mean()
            .sort_values([*metrics, "rule"], ascending=[True, False, True, True, True]))


def develop(plan, s3_plan, s3_rule, cplan, prior, clock):
    prepared = prepare("development", plan, s3_plan, s3_rule, cplan, prior, clock)
    assignments = phase8.patient_folds(prepared.data.frame, read_json(phase8.CONFIG))
    pd.testing.assert_frame_equal(assignments, pd.read_csv(phase8.RESULTS / "fold_assignments.csv"), check_dtype=False)
    masks = {int(fold): np.flatnonzero(prepared.records.patient_id.isin(group.patient_id))
             for fold, group in assignments.groupby("fold")}
    shifts = prepare_rules(prepared, plan)
    rows, catalog = [], {}
    print(f"Prepared {len(prepared.records):,} matched development windows and "
          f"{prepared.insulin_summary['eligible_responses']:,} eligible bolus responses.", flush=True)

    def score(family, rules, ekf=False):
        name = "+".join(rule["id"] for rule in rules)
        catalog[(family, name)] = rules
        output, _, _, _ = candidate_prediction(prepared, rules, shifts, s3_plan, s3_rule, ekf=ekf)
        rows.extend(screen_rule(prepared, output, masks, "S3" if ekf else C4, family, name, plan))

    for rule in plan["rules"]:
        score(rule["family"], [rule])
    for timing, sensitivity in product(*(tuple(r for r in plan["rules"] if r["family"] == family)
                                         for family in ("I1", "I2"))):
        score("I3", [timing, sensitivity])
    ranked = rank(rows)
    best = {r.family: catalog[(r.family, r.rule)] for r in ranked.drop_duplicates("family").itertuples()}
    for pair in (best["I3"], best["I1"] + best["I5"], best["I4"] + best["I2"], best["I4"] + best["I5"]):
        score("I6", pair, ekf=True)
    ranked = rank(rows)
    choices = {r.family: catalog[(r.family, r.rule)] for r in ranked.drop_duplicates("family").itertuples()}
    tables = {"development_folds": assignments, "development_screen": pd.DataFrame(rows),
              "development_ranking": ranked, "development_eligibility": prepared.eligibility}
    for name, table in tables.items():
        table.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(LOCK, {"plan_sha256": sha256(PLAN), "rules": choices,
                      "development_insulin_audit": prepared.insulin_summary,
                      "evidence": {name: sha256(RESULTS / f"{name}.csv") for name in tables}})
    print(f"Locked {len(choices)} variants from {len(ranked)} development recipes.", flush=True)


def verify_references(metrics):
    columns = ["n", *phase192.MEASURES]
    key = ["experiment", "scenario", "patient_id", "scope", "horizon_min"]
    archived = pd.read_csv(phase193.RESULTS / "validation_metrics.csv")
    pd.testing.assert_frame_equal(
        metrics[metrics.experiment.isin(REFERENCES)].set_index(key)[columns].sort_index(),
        archived[archived.experiment.isin(REFERENCES)].set_index(key)[columns].sort_index(),
        rtol=1e-6, atol=1e-7, check_dtype=False,
    )


def parameter_rows(name, theta, source, active, patients):
    for index in CHANGE_INDEX:
        values = theta[:, index]
        for patient, ix in {"all": slice(None), **patients}.items():
            selected = values[ix]
            baseline = source[ix, index]
            yield {"experiment": name, "patient_id": patient, "parameter": optimize.PARAM_NAMES[index],
                   "windows": len(selected), "changed_windows": int((selected != baseline).sum()),
                   "corrected_windows": int(active[ix].sum()), "p05": np.quantile(selected, .05),
                   "median": np.median(selected), "p95": np.quantile(selected, .95),
                   "minimum": selected.min(), "maximum": selected.max(),
                   "mean_percent_change": 100. * np.mean(selected / baseline - 1.)}


def validate(plan, plan_commit, s3_plan, s3_rule, cplan, prior, clock):
    lock_commit = phase11.checked_commit(LOCK)
    lock = read_json(LOCK)
    if (lock["plan_sha256"] != sha256(PLAN) or set(lock["rules"]) != set(FAMILIES)
            or any(sha256(RESULTS / f"{name}.csv") != digest for name, digest in lock["evidence"].items())):
        raise ValueError("Validation settings or development evidence changed")
    prepared = prepare("validation", plan, s3_plan, s3_rule, cplan, prior, clock)
    patients = prepared.records.groupby("patient_id").indices
    known = prepared.futures[SCENARIOS[0]]
    settings = prepared.reference.phase3["evaluation"]
    shifts = prepare_rules(prepared, plan)
    frames = {key: [] for key in ("metrics", "cohorts", "physiology", "peaks", "paired_peaks", "insulin_timing",
                                   "parameters", "activity", "changes", "strict_objective")}
    start, selected = meal_windows(prepared.history, known)
    true_peak, true_height, true_censored = peaks(prepared.target[selected], start[selected])

    def report(name, mode, forecast, negative, invalid, *, raw=False):
        stage = "raw" if raw else "corrected"
        label = f"{name}-raw" if raw else name
        frames["metrics"].extend({**row, "stage": stage} for row in
                                 curve_metric_rows(label, 42, mode, forecast, prepared.target, prepared.records))
        frames["cohorts"].extend(trajectory_rows(label, mode, forecast, prepared.target, known, prepared.records, settings))
        frames["peaks"].extend({**row, "scenario": mode} for row in
                               meal_peak_rows(label, forecast, prepared.target, known, prepared.history))
        for row in phase7.validity_rows(label, 42, mode, forecast, negative, patients):
            ix = patients.get(row["patient_id"], slice(None))
            frames["physiology"].append({**row, "invalid_hidden_state_windows": int(invalid[ix].sum())})
        comparator = "S3" if name == "I6" else C4
        if raw:
            comparator += "-raw"
        time, height, censored = peaks(forecast[selected], start[selected])
        base_time, base_height, base_censored = peaks(prepared.refs[comparator][mode][selected], start[selected])
        both = ~(true_censored | base_censored | censored)
        if both.any():
            proposed = 5. * (time[both] - true_peak[both])
            reference = 5. * (base_time[both] - true_peak[both])
            frames["paired_peaks"].append({
                "experiment": label, "reference": comparator, "scenario": mode, "common_interior_n": int(both.sum()),
                "median_delay_minutes": np.median(proposed), "reference_median_delay_minutes": np.median(reference),
                "delta_absolute_delay_minutes": np.mean(np.abs(proposed) - np.abs(reference)),
                "delta_peak_mae": np.mean(np.abs(height[both] - true_height[both])
                                          - np.abs(base_height[both] - true_height[both])),
            })

    for name in REFERENCES:
        anchor = prepared.theta[A0] if name == A0 else prepared.theta[phase192.G2] if name == G5 else prepared.c4_theta
        states = prepared.s3_states if name == "S3" else replay_batch(prepared.replay, anchor)[0]
        for mode in SCENARIOS:
            trace = forecast_batch(states, prepared.futures[mode], anchor)
            negative = (trace[:, :, 7] > 1.).sum(axis=1)
            invalid = (states[:, 1:] < 0.).any(axis=1) | (trace[:, :, 1:] < 0.).any(axis=(1, 2))
            report(name, mode, prepared.refs[name][mode], negative, invalid)
            if name in (C4, "S3"):
                report(name, mode, prepared.refs[f"{name}-raw"][mode], negative, invalid, raw=True)
            frames["insulin_timing"].extend({**row, "scenario": mode}
                                            for row in insulin_peak_rows(name, trace, anchor, known, prepared.history))
        frames["parameters"].extend(parameter_rows(name, anchor, prepared.c4_theta,
                                                   np.zeros(len(anchor), dtype=bool), patients))
    for name, rules in {**lock["rules"], "I6-noEKF": lock["rules"]["I6"]}.items():
        output, theta, active, fallbacks = candidate_prediction(
            prepared, rules, shifts, s3_plan, s3_rule, ekf=name == "I6", traces=True,
        )
        frames["parameters"].extend(parameter_rows(name, theta, prepared.c4_theta, active, patients))
        frames["activity"].append({"experiment": name, "windows": len(active), "changed_windows": int(active.sum()),
                                   "ekf_fallbacks": fallbacks, "rules": "+".join(r["id"] for r in rules)})
        for mode, values in output.items():
            report(name, mode, values.raw, values.negative, values.invalid, raw=True)
            report(name, mode, values.corrected, values.negative, values.invalid)
            frames["insulin_timing"].extend({**row, "scenario": mode} for row in
                                            insulin_peak_rows(name, values.trace, theta, known, prepared.history))
        print(f"Validated {name} on {len(active):,} matched windows in both modes.", flush=True)

    metrics = pd.DataFrame(frames["metrics"])
    verify_references(metrics)
    pooled = metrics[metrics.patient_id.eq("all")]
    phys = pd.DataFrame(frames["physiology"]).query("patient_id == 'all'").set_index(["experiment", "scenario"])
    for (mode, scope, h), group in pooled.groupby(["scenario", "scope", "horizon_min"]):
        group = group.set_index("experiment")
        for name, row in group.iterrows():
            for ref in (C4, "S3", "C4-raw", "S3-raw", "I6-noEKF"):
                frames["changes"].append({"experiment": name, "reference": ref, "scenario": mode,
                                          "scope": scope, "horizon_min": h, **phase192.deltas(row, group.loc[ref])})
    diffs = pd.DataFrame(frames["changes"])
    for name, reference in product(FAMILIES, (C4, "S3")):
        for mode in SCENARIOS:
            endpoints = diffs.query("experiment == @name and reference == @reference and scenario == @mode and scope == 'endpoint'")
            horizons = endpoints.set_index("horizon_min")
            checks = phase192.strict_objective(horizons.loc[60], horizons.loc[120])
            checks["low60_improved"] = horizons.at[60, "delta_low_threshold_accuracy"] > 0.
            checks["egp_preserved"] = phys.loc[(name, mode), "negative_egp_window_rate"] <= phys.loc[(reference, mode), "negative_egp_window_rate"]
            checks["physiologically_finite"] = (phys.loc[(name, mode), "invalid_glucose_windows"] == 0
                                               and phys.loc[(name, mode), "invalid_hidden_state_windows"] == 0)
            frames["strict_objective"].append({"experiment": name, "reference": reference, "scenario": mode,
                                               **checks, "objective_met": all(checks.values())})
    a1 = []
    for seed in SEEDS:
        theta = phase10.a1_parameters(prepared.data.final, seed, torch.from_numpy(prepared.history))
        for mode in SCENARIOS:
            forecast = phase6.native_forecast(prepared.replay, prepared.futures[mode], theta)
            a1.extend(row for row in curve_metric_rows("A1", seed, mode, forecast, prepared.target, prepared.records)
                      if row["patient_id"] == "all")
    main = pooled[pooled.experiment.isin([*REFERENCES, *FAMILIES])]
    tables = {
        **{key: pd.DataFrame(rows) for key, rows in frames.items()},
        "eligibility": prepared.eligibility,
        "guardrails": phase11.guarded_acceptance(main, pd.DataFrame(a1)),
        "equal_patient": (metrics[~metrics.patient_id.eq("all")]
                          .groupby(["experiment", "scenario", "scope", "horizon_min"])
                          [list(phase192.MEASURES)].mean().reset_index()),
    }
    for key, rows in tables.items():
        rows.to_csv(RESULTS / f"validation_{key}.csv", index=False)
    write_json(RESULTS / "validation_audit.json", {
        **prepared.data.compatibility, **prepared.identity, "plan_commit": plan_commit, "validation_lock_commit": lock_commit,
        "expected_dataset_sha256": EXPECTED_DATASET_SHA, "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
        "checkpoint_sha256": prepared.data.final.checkpoint_sha256, "testing_rows_loaded": False,
        "frozen_reference_parity": True, "insulin_calibration": prepared.insulin_summary,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("develop", "validate"))
    stage = parser.parse_args().stage
    plan, commit, *frozen = verify()
    RESULTS.mkdir(exist_ok=True)
    with threadpool_limits(limits=1):
        if stage == "develop":
            if LOCK.exists():
                raise ValueError("Development selection is already locked")
            develop(plan, *frozen)
        else:
            validate(plan, commit, *frozen)


if __name__ == "__main__":
    main()
