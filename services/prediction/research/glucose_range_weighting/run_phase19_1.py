"""Diagnose timing and state observability without changing the frozen model."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import run_phase5_5 as phase55
import run_phase6 as phase6
import run_phase7 as phase7
import run_phase9 as phase9
import run_phase11 as phase11
import run_phase12 as phase12
import run_phase14 as phase14
import run_phase15 as phase15
from adaptive_calibration import origin_known_controls, rule_strength
from carb_calibration import meal_episodes
from common import (
    AUTHORIZED_DATASET_SHA, EXPECTED_DATASET_SHA, REPO, ROOT, build_windows, optimize, read_json, sha256, write_json,
)
from event_uncertainty import cohorts
from phase6_reporting import curve_metric_rows
from residual_correction import apply_correction
from run_phase3 import SCENARIOS
from run_phase4 import configure_torch
from timing_metric_rows import COHORTS, insulin_peak_rows, meal_peak_rows, origin_rows, trajectory_rows
from timing_state_diagnostics import (
    STATE_GROUPS, STATE_NAMES, fit_all, forecast_batch, glucose_from_trace, perturb_hidden, replay_batch,
)

PLAN = ROOT / "phase19_1_plan.json"
RESULTS = ROOT / "phase19_1"
A0, G2, G5 = "A0", "A0+G2", "P15-G5"


def verify_plan():
    plan = read_json(PLAN)
    commit = phase11.checked_commit(PLAN)
    for path, digest in plan["files"].items():
        if sha256(REPO / path) != digest:
            raise ValueError(f"Frozen Phase 19.1 input changed: {path}")
    gate, prior, final, reference, config, g2 = phase15.verify_plan()
    if plan["gate_rule"] != read_json(phase15.LOCK)["rules"][G5] or plan["r4_rule"] != gate["frozen_residual_rules"][0]:
        raise ValueError("The locked P15-G5 configuration changed")
    return plan, commit, gate, prior, final, reference, config, g2


def frozen_paths(data, windows, reference, config, g2, gate_plan, prior, plan):
    history, replay, futures, target = phase7.forecast_inputs(windows)
    records = windows.records
    prep = read_json(phase7.CONFIG)
    meals = meal_episodes(data.frame, records.split.iloc[0], prep)
    base, _ = phase6.estimate_reference(A0, 42, data, reference, history)
    meal_base, _ = phase6.estimate_reference(A0, 42, data, reference, torch.from_numpy(meals.history))
    factors, evidence, _ = phase9.calibrated_inputs(records, meals, meal_base, config, prep)
    gastric = phase11.corrected_parameters(base, factors, rule_strength(g2, evidence[g2["days"]], config["g0"]["strength"]))
    trajectories = {name: {mode: phase6.native_forecast(replay, controls, values) for mode, controls in futures.items()}
                    for name, values in ((A0, base), (G2, gastric))}
    np.testing.assert_array_equal(origin_known_controls(futures[SCENARIOS[0]]), futures[SCENARIOS[1]])
    causal = trajectories[G2][SCENARIOS[1]]
    ledger = SimpleNamespace(records=records, anchor={G2: {SCENARIOS[1]: causal}}, residual=target.astype(float) - causal)
    residual = next(phase14.corrections(ledger, [plan["r4_rule"]], prior))[1]
    _, gated = next(phase15.gated_choices(ledger, residual, [plan["gate_rule"]], gate_plan, prior))
    trajectories[G5] = {mode: apply_correction(parent, gated) for mode, parent in trajectories[G2].items()}
    return trajectories, {A0: base, G2: gastric}, history.numpy(), replay, futures, target


def frozen_diagnostics(trajectories, parameters, history, replay, futures, target, records, settings):
    metrics, trajectory, initial, meals, insulin, physiology = [], [], [], [], [], []
    parity, anchor_states = {}, None
    patients = records.groupby("patient_id").indices
    observed = records.origin_glucose_mg_dl.to_numpy()
    known = futures[SCENARIOS[0]]
    for name, forecasts in trajectories.items():
        if name in parameters:
            theta = parameters[name]
            states, innovations = replay_batch(replay, theta)
            parity[f"{name}/origin_q1"] = float(np.max(np.abs(glucose_from_trace(states) - observed)))
            np.testing.assert_allclose(glucose_from_trace(states), observed, rtol=0., atol=1e-8)
            initial.extend(origin_rows(name, states, innovations, records, target, known, settings))
            if name == G2:
                anchor_states = states
        for mode, prediction in forecasts.items():
            metrics.extend(curve_metric_rows(name, 42, mode, prediction, target, records))
            trajectory.extend(trajectory_rows(name, mode, prediction, target, known, records, settings))
            if name not in parameters:
                if mode == SCENARIOS[0]:
                    meals.extend(meal_peak_rows(name, prediction, target, known, history))
                continue
            trace = forecast_batch(states, futures[mode], theta)
            reconstructed = glucose_from_trace(trace)
            np.testing.assert_allclose(reconstructed, prediction, atol=.003, rtol=0.)
            parity[f"{name}/{mode}"] = float(np.abs(reconstructed - prediction).max())
            negative = (trace[:, :, 7] > 1.).sum(axis=1)
            physiology.extend(phase7.validity_rows(name, 42, mode, prediction, negative, patients))
            if mode == SCENARIOS[0]:
                meals.extend(meal_peak_rows(name, prediction, target, known, history, trace, theta))
                insulin.extend(insulin_peak_rows(name, trace, theta, known, history))
            del trace, reconstructed
    return {
        "forecast_metrics": pd.DataFrame(metrics), "trajectory_errors": pd.DataFrame(trajectory),
        "initial_state_audit": pd.DataFrame(initial), "meal_peak_timing": pd.DataFrame(meals),
        "insulin_timing": pd.DataFrame(insulin), "frozen_physiology": pd.DataFrame(physiology),
        "parameter_distributions": pd.DataFrame(phase12.parameter_rows(records, parameters)),
    }, anchor_states, parity


def sensitivity(history, replay, future, target, theta, origin, records, settings):
    mode = SCENARIOS[0]
    rows, validity = [], []
    patient_groups = records.groupby("patient_id").indices

    def collect(label, initial, params):
        trace = forecast_batch(initial, future, params)
        prediction = glucose_from_trace(trace)
        rows.extend(trajectory_rows(label, mode, prediction, target, future, records, settings))
        physiology = phase7.validity_rows(label, 42, mode, prediction, (trace[:, :, 7] > 1.).sum(axis=1), patient_groups)
        validity.extend(row for row in physiology if row["patient_id"] == "all")

    collect("frozen_A0+G2", origin, theta)
    for name in optimize.PARAM_NAMES:
        for factor in (.8, 1.2):
            candidate = phase6.parameter_variant(theta, name, factor)
            collect(f"parameter_{name}_{factor:g}x", replay_batch(replay, candidate)[0], candidate)
    for name in STATE_GROUPS:
        for relative in (-.2, .2):
            collect(f"state_{name}_{1+relative:g}x", perturb_hidden(origin, name, relative), theta)
    collect("replay_24h_repeated_q1", replay_batch(history, theta)[0], theta)
    collect("replay_6h_origin_only", replay_batch(replay, theta, False)[0], theta)
    return pd.DataFrame(rows), pd.DataFrame(validity)


def oracles(replay, future, target, theta, state, records, baseline, settings, config, workers):
    tasks = ((h, u, y, t, z, config) for h, u, y, t, z in zip(replay, future, target, theta, state, strict=True))
    fit_results = []
    with threadpool_limits(limits=1, user_api="blas"), ThreadPoolExecutor(max_workers=workers) as pool:
        for index, fits in enumerate(pool.map(fit_all, tasks), 1):
            fit_results.append(fits)
            if index % 48 == 0 or index == len(target):
                print(f"Retrospective fits {index}/{len(target)} selected windows.", flush=True)
    reference_trace = forecast_batch(state, future, theta)
    baseline_negative = (reference_trace[:, :, 7] > 1.).any(axis=1)
    baseline_mae = np.abs(baseline - target).mean(axis=1)
    main_fits = ("single_tmax_g", "group_insulin", "group_all_parameters", "state_all_hidden")
    shared_clean = ~baseline_negative & np.array([
        all(fits[name].negative_egp_steps == 0 for name in main_fits) for fits in fit_results
    ])
    rows = list(trajectory_rows("frozen_A0+G2", SCENARIOS[0], baseline, target, future, records, settings))
    headroom, fitted_values = [], []
    use_60 = cohorts(records, target, future, 60, 11, settings)
    for fit_name in fit_results[0]:
        fits = [item[fit_name] for item in fit_results]
        prediction = np.stack([fit.prediction for fit in fits])
        parameters = np.stack([fit.theta for fit in fits])
        states = np.stack([fit.origin for fit in fits])
        np.testing.assert_array_equal(states[:, 0], state[:, 0])
        full_negative = np.array([fit.negative_egp_steps for fit in fits])
        fit_mae = np.abs(prediction - target).mean(axis=1)
        rows.extend(trajectory_rows(fit_name, SCENARIOS[0], prediction, target, future, records, settings))
        for cohort in COHORTS:
            mask = use_60[cohort]
            if not mask.any():
                continue
            clean = mask & ~baseline_negative & (full_negative == 0)
            common_clean = mask & shared_clean
            headroom.append({
                "fit": fit_name, "cohort_60m": cohort, "n": int(mask.sum()),
                "baseline_trajectory_mae": float(baseline_mae[mask].mean()), "fitted_trajectory_mae": float(fit_mae[mask].mean()),
                "paired_mae_reduction": float((baseline_mae[mask] - fit_mae[mask]).mean()),
                "negative_egp_windows": int((full_negative[mask] > 0).sum()),
                "both_egp_nonnegative_windows": int(clean.sum()),
                "mae_reduction_both_egp_nonnegative": float((baseline_mae[clean] - fit_mae[clean]).mean()) if clean.any() else None,
                "common_egp_nonnegative_windows": int(common_clean.sum()),
                "mae_reduction_common_egp_nonnegative": (
                    float((baseline_mae[common_clean] - fit_mae[common_clean]).mean()) if common_clean.any() else None
                ),
                "mean_bound_fraction": float(np.mean([fit.bound_fraction for fit, keep in zip(fits, mask, strict=True) if keep])),
                "objective_eval_mean": float(np.mean([fit.evaluations for fit, keep in zip(fits, mask, strict=True) if keep])),
                "solver_converged": sum(fit.status > 0 for fit, keep in zip(fits, mask, strict=True) if keep),
            })
            if cohort not in ("all", "rapid_future_rise", "rapid_future_fall"):
                continue
            for name, antes, after in zip((*optimize.PARAM_NAMES, *STATE_NAMES),
                                          np.column_stack((theta, state)).T, np.column_stack((parameters, states)).T, strict=True):
                fitted_values.append({"fit": fit_name, "cohort_60m": cohort, "quantity": name, "n": int(mask.sum()),
                                      "median_frozen": float(np.median(antes[mask])),
                                      "median_fit": float(np.median(after[mask])),
                                      "median_paired_change": float(np.median(after[mask] - antes[mask])),
                                      "fitted_below_frozen": int((after[mask] < antes[mask] - 1.e-8).sum()),
                                      "fitted_above_frozen": int((after[mask] > antes[mask] + 1.e-8).sum())})
    return pd.DataFrame(rows), pd.DataFrame(headroom), pd.DataFrame(fitted_values)


def check_validation(metrics):
    old = pd.read_csv(phase15.RESULTS / "pooled_metrics.csv")
    keys = ["experiment", "scenario", "scope", "horizon_min"]
    measures = ["n", "mae", "threshold_accuracy", "low_threshold_accuracy", "normal_threshold_accuracy",
                "high_threshold_accuracy", "low_recall", "high_recall", "false_low_count", "false_high_count"]
    current, archived = (rows[rows.experiment.isin((A0, G2, G5)) & rows.patient_id.eq("all")].set_index(keys)[measures].sort_index()
                         for rows in (metrics, old))
    pd.testing.assert_frame_equal(current, archived, check_dtype=False, atol=1e-7, rtol=1e-6)


def run(workers):
    plan, commit, gate, prior, final, reference, config, g2 = verify_plan()
    configure_torch(reference.original)
    RESULTS.mkdir(exist_ok=True)
    full_audit = {}
    for split in ("development", "validation"):
        data = phase14.load_split(final, split)
        if split == "validation":
            windows, identity = phase55.load_validation(reference, data)
        else:
            windows = build_windows(data.frame, split, stride=reference.original["window_stride_steps"])
            identity = {"window_count": len(windows.records)}
        if len(windows.records) != plan["windows"][split]:
            raise ValueError("Population differs from frozen Padova benchmark")
        trajectories, params, history, replay, futures, target = frozen_paths(data, windows, reference, config, g2, gate, prior, plan)
        settings = reference.phase3["evaluation"]
        tables, states, parity = frozen_diagnostics(
            trajectories, params, history, replay, futures, target, windows.records, settings,
        )
        if split == "validation":
            check_validation(tables["forecast_metrics"])
        print(f"Reproduced {len(target):,} frozen {split} windows and exposed replay states.", flush=True)
        config_oracle = plan["oracle"]
        indexes, strata = phase6.oracle_sample(
            windows.records, target, {"windows_per_patient_range_trend": config_oracle["per_stratum"][split]},
            settings["rapid_slope_mg_dl_min"], plan["seed"],
        )
        records = windows.records.iloc[indexes].reset_index(drop=True)
        known = futures[SCENARIOS[0]][indexes]
        sample = (replay[indexes], known, target[indexes], params[G2][indexes], states[indexes], records)
        tables["sensitivity"], tables["sensitivity_validity"] = sensitivity(history[indexes], *sample, settings)
        tables["oracle_metrics"], tables["oracle_headroom"], tables["oracle_fitted_values"] = oracles(
            *sample, trajectories[G2][SCENARIOS[0]][indexes], settings, config_oracle, workers,
        )
        tables["sample_strata"] = strata
        for name, table in tables.items():
            table.assign(split=split).to_csv(RESULTS / f"{split}_{name}.csv", index=False)
        full_audit[split] = {**data.compatibility, **identity, "trace_parity_mg_dl": parity,
                             "oracle_windows": len(indexes), "full_forecast_windows": len(target)}
    write_json(RESULTS / "evaluation_audit.json", {
        "plan_commit": commit, "testing_rows_loaded": False, "archived_validation_reproduced": True,
        "expected_dataset_sha256": EXPECTED_DATASET_SHA, "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
        "checkpoint_sha256": final.checkpoint_sha256, **full_audit,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--evaluate", action="store_true")
    modes.add_argument("--report", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.evaluate:
        run(args.workers)
    else:
        from phase19_1_reporting import report
        report()


if __name__ == "__main__":
    main()
