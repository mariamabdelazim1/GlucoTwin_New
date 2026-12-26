"""Run development-locked, reduced-order physiological state estimation."""
from __future__ import annotations

import argparse
from time import perf_counter

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import run_phase6 as phase6
import run_phase7 as phase7
import run_phase8 as phase8
import run_phase10 as phase10
import run_phase11 as phase11
import run_phase19_2 as phase192
from carb_calibration import TG
from common import AUTHORIZED_DATASET_SHA, EXPECTED_DATASET_SHA, HORIZON_INDEX, REPO, ROOT, read_json, sha256, write_json
from constrained_state_filter import STATE_SCALE, filter_batch, observation_probes
from phase6_reporting import curve_metric_rows, metric_row
from residual_correction import apply_correction
from run_phase3 import SCENARIOS, SEEDS
from timing_metric_rows import meal_peak_rows, meal_windows, peaks, trajectory_rows
from timing_state_diagnostics import STATE_NAMES, forecast_batch, glucose_from_trace, replay_batch

PLAN = ROOT / "phase19_3_plan.json"
RESULTS = ROOT / "phase19_3"
LOCK = RESULTS / "validation_lock.json"
A0, G5, C4 = phase192.A0, phase192.G5, "C4"
REFERENCES = (A0, G5, C4, "C4-raw")
FAMILIES = ("S1", "S2", "S3", "S4")


def verify():
    plan = read_json(PLAN)
    commit = phase11.checked_commit(PLAN)
    for name, digest in plan["files"].items():
        if sha256(REPO / name) != digest:
            raise ValueError(f"Frozen Phase 19.3 dependency changed: {name}")
    cplan, prior = phase192.verify_plan()
    lock = read_json(phase192.LOCK)
    if lock["plan_sha256"] != sha256(phase192.PLAN) or phase11.checked_commit(phase192.LOCK) != plan["c4_lock_commit"]:
        raise ValueError("C4 selection differs from the committed Phase 19.2 lock")
    return plan, commit, cplan, prior, lock


def prepare(split, cplan, prior, clock):
    prepared = phase192.frozen(split, prior, cplan)
    rule, = clock["settings"][C4]
    prepared.personalized = {rule["id"]: phase192.personalize(prepared, rule, cplan)}
    prepared.c4_theta = prepared.personalized[rule["id"]]
    for mode, (raw, corrected, rates, _) in phase192.candidate(
        prepared, [rule], None, cplan["delivery"]["cuts"], np.arange(len(prepared.records)),
    ).items():
        prepared.refs.setdefault(C4, {})[mode] = corrected
        prepared.refs.setdefault("C4-raw", {})[mode] = raw
        prepared.rates.setdefault(C4, {})[mode] = rates
    # Warm the exact same kernel before measuring replay wall time.
    replay_batch(prepared.replay[:1], prepared.c4_theta[:1])
    start = perf_counter()
    prepared.anchor, _ = replay_batch(prepared.replay, prepared.c4_theta)
    prepared.replay_ms = 1000. * (perf_counter() - start) / len(prepared.records)
    prepared.anchor_path = {
        mode: glucose_from_trace(forecast_batch(prepared.anchor, inputs, prepared.c4_theta))
        for mode, inputs in prepared.futures.items()
    }
    for mode in SCENARIOS:
        np.testing.assert_allclose(prepared.anchor_path[mode], prepared.refs["C4-raw"][mode], atol=.003, rtol=0)
    return prepared


def estimate(prepared, rule, plan, indexes, perturbation=0.):
    defaults = plan["filter"]
    active = np.array(rule["states"], dtype=np.int64)
    parameters = (active, rule["method"] == "UKF", rule["initial_sd"], rule["process_sd"], rule["observation_sd"],
                  defaults["stride"], rule["relative_cap"], defaults["innovation_clip_sd"], perturbation)
    replay = prepared.replay[indexes]
    theta = prepared.c4_theta[indexes]
    filter_batch(replay[:1], theta[:1], *parameters)
    start = perf_counter()
    states, covariance, detail = filter_batch(replay, theta, *parameters)
    replay_ms = 1000. * (perf_counter() - start) / len(indexes)
    if detail[:, 6].any() or (detail[:, 14] <= 0.).any():
        raise ValueError(f"{rule['id']} failed the replay validity check")
    np.testing.assert_allclose(glucose_from_trace(states), replay[:, -1, 0], rtol=0, atol=1e-9)
    frozen_states = np.setdiff1d(np.arange(10), active)
    np.testing.assert_allclose(states[:, frozen_states], prepared.anchor[indexes][:, frozen_states], rtol=0, atol=1e-9)
    return states, covariance, detail, replay_ms


def predict(prepared, states, ix, *, report=False):
    results, rates, negative, runtime = {}, {}, {}, {}
    theta = prepared.c4_theta[ix]
    for mode in SCENARIOS:
        start = perf_counter()
        trace = forecast_batch(states, prepared.futures[mode][ix], theta)
        runtime[mode] = 1000. * (perf_counter() - start) / len(ix)
        estimated = glucose_from_trace(trace)
        raw = prepared.refs["C4-raw"][mode][ix] + (estimated - prepared.anchor_path[mode][ix])
        correction = type(prepared.correction)(prepared.correction.values[ix], prepared.correction.support[ix],
                                               prepared.correction.latest_release[ix])
        results[mode] = (raw, apply_correction(raw, correction))
        if report:
            rates[mode] = trace[:, :, 9] / theta[:, TG, None]
            negative[mode] = (trace[:, :, 7] > 1.).sum(axis=1)
            if not np.isfinite(trace).all() or (trace[:, :, 1:] < 0.).any():
                raise ValueError("Invalid forecast physiological state")
            np.testing.assert_array_equal(negative[mode], prepared.negative[phase192.G2][mode][ix])
    return results, rates, negative, runtime


def diagnostic_indexes(records, n):
    return np.concatenate([ix[np.linspace(0, len(ix)-1, min(n, len(ix)), dtype=int)]
                           for ix in records.groupby("patient_id").indices.values()])


def observability(prepared, assignments, plan):
    config = plan["observability"]
    ix = diagnostic_indexes(prepared.records, config["origins_per_patient"])
    components = np.array(config["states"])
    signatures, initial = observation_probes(
        prepared.replay[ix], prepared.c4_theta[ix], components, np.array(config["increments"]),
        config["minutes"] // 5, plan["filter"]["stride"],
    )
    signal = signatures / config["noise_sd"]
    _, singular, _ = np.linalg.svd(signal[:, :, :3], full_matrices=False)
    patients = prepared.records.iloc[ix].patient_id.to_numpy()
    patient_fold = assignments.set_index("patient_id").fold
    cohort = np.where((prepared.replay[ix, -(config["minutes"] // 5 + 1):-1, 3] > 0.).any(axis=1),
                      "recent meal", "no recent meal")
    rows = []
    for i, name in enumerate(components):
        old = signal[:, :, :min(i, 3)]
        column = signal[:, :, i]
        independent = column.copy()
        if old.shape[-1]:
            for j, (basis, response) in enumerate(zip(old, column, strict=True)):
                independent[j] -= basis @ np.linalg.lstsq(basis, response, rcond=1e-5)[0]
        for j, patient in enumerate(patients):
            rows.append({
                "patient_id": patient, "fold": patient_fold[patient], "cohort": cohort[j], "state": STATE_NAMES[name],
                "origin": prepared.records.iloc[ix[j]].origin, "starting_state": initial[j, i],
                "noise_normalized_signal_rms": np.sqrt(np.mean(column[j]**2)),
                "independent_signal_rms": np.sqrt(np.mean(independent[j]**2)),
                "relative_independent_signal": np.linalg.norm(independent[j]) / max(np.linalg.norm(column[j]), 1e-12),
                "q2_gut_max_singular": singular[j, 0], "q2_gut_min_singular": singular[j, -1],
            })
    return pd.DataFrame(rows)


def screen_rows(prepared, modes, masks, rule, margins):
    for fold, ix in masks.items():
        for mode, (_, corrected) in modes.items():
            changes = {}
            for horizon in (60, 120):
                pos = HORIZON_INDEX[horizon]
                target = prepared.target[ix, pos]
                changes[horizon] = phase192.deltas(metric_row(corrected[ix, pos], target),
                                                    metric_row(prepared.refs[C4][mode][ix, pos], target))
            failed = sum(changes[h][key] < limit if direction == "min" else changes[h][key] > limit
                         for h, key, direction, limit in margins)
            yield {"rule": rule["id"], "family": rule["family"], "fold": fold, "scenario": mode, "windows": len(ix),
                   "risk_budget_violations": int(failed),
                   **{f"{key}_{h}": value for h, outcomes in changes.items() for key, value in outcomes.items()}}


def develop(plan, cplan, prior, clock):
    prepared = prepare("development", cplan, prior, clock)
    assignments = phase8.patient_folds(prepared.data.frame, read_json(phase8.CONFIG))
    pd.testing.assert_frame_equal(assignments, pd.read_csv(phase8.RESULTS / "fold_assignments.csv"), check_dtype=False)
    diagnostics = observability(prepared, assignments, plan)
    gating = plan["observability"]
    insulin_names = [STATE_NAMES[index] for index in gating["eligible_insulin"]]
    insulin = diagnostics[diagnostics.state.isin(insulin_names)]
    evidence = insulin.groupby(["state","fold"])[["independent_signal_rms","relative_independent_signal"]].median()
    supporting_folds = (evidence.independent_signal_rms.ge(gating["minimum_independent_rms"])
                        & evidence.relative_independent_signal.ge(gating["minimum_independent_fraction"]))
    counts = supporting_folds.groupby("state").sum()
    eligible = set(counts[counts.ge(gating["min_folds"])].index)
    folds = {int(fold): np.flatnonzero(prepared.records.patient_id.isin(group.patient_id))
             for fold, group in assignments.groupby("fold")}
    ix = np.arange(len(prepared.records))
    candidates = {r["id"]: r for r in plan["rules"]}
    results, runtime = [], []

    def trial(rule):
        states, _, detail, replay_ms = estimate(prepared, rule, plan, ix)
        forecasts, _, _, _ = predict(prepared, states, ix)
        results.extend(screen_rows(prepared, forecasts, folds, rule, plan["selection_margins"]))
        runtime.append({"rule": rule["id"], "mean_replay_ms": replay_ms, "mean_nis": detail[:,3].sum()/detail[:,0].sum()})
        print(f"Screened {rule['id']} on all three held development folds", flush=True)

    for rule in plan["rules"]:
        trial(rule)
    ranked = phase192.ranking(pd.DataFrame(results))
    winners = {row.family: candidates[row.rule] for row in ranked.drop_duplicates("family").itertuples()}
    best_id = ranked.iloc[0].rule
    extension = None
    if eligible:
        # Choose the supported insulin state with the largest observed independent signal.
        state = (insulin[insulin.state.isin(eligible)].groupby("state").independent_signal_rms.median().idxmax())
        parent = candidates[best_id]
        extension = {**parent, "id": f"S5-{parent['id']}-{state}", "family": "S5",
                     "states": [*parent["states"], STATE_NAMES.index(state)], "parent": best_id}
        trial(extension)
        outcomes = phase192.ranking(pd.DataFrame(results)).set_index("rule")
        new, old = outcomes.loc[extension["id"]], outcomes.loc[best_id]
        if (new.risk_budget_violations <= old.risk_budget_violations
                and new.delta_high_threshold_accuracy_60 >= old.delta_high_threshold_accuracy_60 + gating["extension_min_high_pp"]
                and new.delta_mae_120 <= old.delta_mae_120 + gating["extension_max_mae_120"]):
            winners["S5"] = extension
    table = pd.DataFrame(results)
    files = {
        "development_fold_scores": table, "development_ranking": phase192.ranking(table),
        "development_runtime": pd.DataFrame(runtime), "development_folds": assignments,
        "development_observability": diagnostics,
    }
    for name, rows in files.items():
        rows.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(LOCK, {
        "plan_sha256": sha256(PLAN), "rules": winners,
        "extension": {"eligible_states": sorted(eligible), "folds_supporting_state": counts.to_dict(),
                      "parent": best_id, "trial": extension, "advanced": "S5" in winners},
        "development_evidence": {name: sha256(RESULTS / f"{name}.csv") for name in files},
    })
    print(f"Locked {', '.join(winners)}. S5 advanced: {'S5' in winners}", flush=True)


def filter_quality(name, prepared, rule, states, covariances, detail, runtime):
    groups = {"all": np.arange(len(states)), **prepared.records.groupby("patient_id").indices}
    for label, ix in groups.items():
        stats = detail[ix].sum(axis=0)
        yield {
            "experiment": name, "patient_id": label, "windows": len(ix), "method": rule["method"],
            "updates": int(stats[0]), "innovation_bias_mg_dl": stats[1]/stats[0], "innovation_mae_mg_dl": stats[2]/stats[0],
            "mean_nis": stats[3]/stats[0], "nis_gt_3_84_fraction": stats[4]/stats[0], "clipped_innovation_fraction": stats[5]/stats[0],
            "first_third_mean_nis": stats[9]/stats[10], "last_third_mean_nis": stats[11]/stats[12],
            "sigma_pairs_contracted": int(stats[8]), "bound_projections": int(stats[7]), "min_posterior_eigenvalue": detail[ix,14].min(),
            "mean_trace_prior_normalized": len(rule["states"]) * rule["initial_sd"]**2,
            "mean_trace_posterior_normalized": stats[13]/len(ix), "replay_ms_per_window": runtime if label == "all" else None,
        }


def converge(prepared, rule, plan, nominal, name):
    ix = diagnostic_indexes(prepared.records, plan["convergence_origins_per_patient"])
    perturbation = plan["convergence_q2_fraction"]
    alternative, _, _, _ = estimate(prepared, rule, plan, ix, perturbation)
    initial_glucose = prepared.replay[ix, 0, 0]
    theta = prepared.c4_theta[ix]
    insulin = prepared.replay[ix, 0, 1] * (1000./60.) / (.138 * .12 * 70.)
    original_q2 = theta[:,0] * insulin * (initial_glucose / 18.01559 * (.16*70.)) / (.066 + theta[:,1]*insulin)
    origin_difference = np.abs(alternative - nominal[ix])
    return [{"experiment": name, "state": STATE_NAMES[state], "windows": len(ix),
             "initial_q2_perturbation_mean_mmol": np.abs(perturbation * original_q2).mean(),
             "p95_origin_abs_difference": np.percentile(origin_difference[:, state], 95),
             "mean_origin_abs_difference": origin_difference[:, state].mean()} for state in rule["states"]]


def validate(plan, commit, cplan, prior, clock):
    lock_commit = phase11.checked_commit(LOCK)
    lock = read_json(LOCK)
    if (lock["plan_sha256"] != sha256(PLAN) or not set(FAMILIES).issubset(lock["rules"])
            or any(sha256(RESULTS / f"{name}.csv") != digest for name, digest in lock["development_evidence"].items())):
        raise ValueError("Changed Phase 19.3 validation lock or development evidence")
    prepared = prepare("validation", cplan, prior, clock)
    records = prepared.records
    ix = np.arange(len(records))
    target = prepared.target
    known = prepared.futures[SCENARIOS[0]]
    settings = prepared.reference.phase3["evaluation"]
    metrics, cohorts, peak_data, paired_peaks, physiology, quality, convergence, adjustments, times = ([] for _ in range(9))
    patients = records.groupby("patient_id").indices
    start, selected = meal_windows(prepared.history, known)
    true_peak, _, true_censored = peaks(target[selected], start[selected])

    def report(name, mode, forecast, negative):
        metrics.extend(curve_metric_rows(name, 42, mode, forecast, target, records))
        cohorts.extend(trajectory_rows(name, mode, forecast, target, known, records, settings))
        peak_data.extend({**row, "scenario": mode} for row in meal_peak_rows(name, forecast, target, known, prepared.history))
        for reference in (C4, "C4-raw"):
            candidate_peak, _, censored = peaks(forecast[selected], start[selected])
            parent_peak, _, parent_censored = peaks(prepared.refs[reference][mode][selected], start[selected])
            common = ~(censored | parent_censored | true_censored)
            candidate_delay, parent_delay = 5. * (candidate_peak[common]-true_peak[common]), 5. * (parent_peak[common]-true_peak[common])
            paired_peaks.append({"experiment": name, "scenario": mode, "reference": reference, "n": int(common.sum()),
                                 "candidate_median_delay_minutes": np.median(candidate_delay),
                                 "reference_median_delay_minutes": np.median(parent_delay),
                                 "mean_absolute_peak_delay_change_minutes": np.mean(np.abs(candidate_delay)-np.abs(parent_delay))})
        physiology.extend(phase7.validity_rows(name, 42, mode, forecast, negative, patients))

    for name in REFERENCES:
        for mode, forecast in prepared.refs[name].items():
            report(name, mode, forecast, prepared.negative[A0 if name == A0 else phase192.G2][mode])
    for mode in SCENARIOS:
        start_time = perf_counter()
        forecast_batch(prepared.anchor, prepared.futures[mode], prepared.c4_theta)
        times.append({"experiment": C4, "scenario": mode, "replay_ms_per_window": prepared.replay_ms,
                      "forecast_ms_per_window": 1000. * (perf_counter()-start_time) / len(ix)})
    for name, rule in lock["rules"].items():
        states, covariance, detail, elapsed = estimate(prepared, rule, plan, ix)
        forecasts, rates, negative, runtime = predict(prepared, states, ix, report=True)
        quality.extend(filter_quality(name, prepared, rule, states, covariance, detail, elapsed))
        convergence.extend(converge(prepared, rule, plan, states, name))
        for i, component in enumerate(rule["states"]):
            for group, group_ix in {"all": ix, **patients}.items():
                shift = states[group_ix, component] - prepared.anchor[group_ix, component]
                sd = np.sqrt(covariance[group_ix, i, i]) * STATE_SCALE[component]
                adjustments.append({"experiment": name, "state": STATE_NAMES[component], "patient_id": group, "windows": len(shift),
                                    "mean_shift": shift.mean(), "mean_absolute_shift": np.abs(shift).mean(),
                                    "p95_absolute_shift": np.percentile(np.abs(shift), 95), "median_posterior_sd": np.median(sd)})
        for mode, (raw, corrected) in forecasts.items():
            report(f"{name}-raw", mode, raw, negative[mode])
            report(name, mode, corrected, negative[mode])
            times.append({"experiment": name, "scenario": mode, "replay_ms_per_window": elapsed,
                          "forecast_ms_per_window": runtime[mode]})
        print(f"Validated {name} on {len(ix):,} windows in both modes", flush=True)
    metrics = pd.DataFrame(metrics)
    pooled = metrics[metrics.patient_id.eq("all")]
    keys = ["experiment", "scenario", "patient_id", "scope", "horizon_min"]
    archived = pd.read_csv(phase192.RESULTS / "validation_metrics.csv")
    columns = ["n", *phase192.MEASURES]
    pd.testing.assert_frame_equal(
        metrics[metrics.experiment.isin(REFERENCES)].set_index(keys)[columns].sort_index(),
        archived[archived.experiment.isin(REFERENCES)].set_index(keys)[columns].sort_index(),
        atol=1e-7, rtol=1e-6, check_dtype=False,
    )
    deltas, objectives, a1 = [], [], []
    for key, group in metrics.groupby(["patient_id","scenario","scope","horizon_min"]):
        group = group.set_index("experiment")
        for name, row in group.iterrows():
            for ref in (C4, G5, "C4-raw"):
                deltas.append({**dict(zip(keys[1:], (key[1], key[0], key[2], key[3]), strict=True)), "experiment": name,
                               "reference": ref, **phase192.deltas(row, group.loc[ref])})
    deltas = pd.DataFrame(deltas)
    focus = deltas.query("patient_id == 'all' and scope == 'endpoint' and reference == @C4")
    for (name, mode), group in focus.groupby(["experiment", "scenario"]):
        if name in lock["rules"]:
            horizons = group.set_index("horizon_min")
            checks = phase192.strict_objective(horizons.loc[60], horizons.loc[120])
            objectives.append({"experiment": name, "scenario": mode, **checks, "objective_met": all(checks.values())})
    for seed in SEEDS:
        theta = phase10.a1_parameters(prepared.data.final, seed, torch.from_numpy(prepared.history))
        for mode in SCENARIOS:
            path = phase6.native_forecast(prepared.replay, prepared.futures[mode], theta)
            a1.extend(row for row in curve_metric_rows("A1", seed, mode, path, target, records) if row["patient_id"] == "all")
    acceptance = phase11.guarded_acceptance(pooled[pooled.experiment.isin([A0, G5, C4, *lock["rules"]])], pd.DataFrame(a1))
    equal = (metrics[~metrics.patient_id.eq("all")].groupby(["experiment","scenario","scope","horizon_min"])
             [list(phase192.MEASURES)].mean().reset_index())
    files = {"validation_metrics": metrics, "validation_equal_patient": equal, "validation_changes": deltas,
             "validation_cohorts": pd.DataFrame(cohorts), "validation_peaks": pd.DataFrame(peak_data),
             "validation_paired_peak_timing": pd.DataFrame(paired_peaks), "validation_physiology": pd.DataFrame(physiology),
             "validation_filter_quality": pd.DataFrame(quality), "validation_state_changes": pd.DataFrame(adjustments),
             "validation_convergence": pd.DataFrame(convergence), "validation_runtime": pd.DataFrame(times),
             "validation_guardrails": acceptance, "validation_strict_objective": pd.DataFrame(objectives)}
    for name, rows in files.items():
        rows.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(RESULTS / "validation_audit.json", {
        **prepared.data.compatibility, **prepared.identity, "phase19_3_plan_commit": commit,
        "validation_lock_commit": lock_commit, "c4_lock_commit": plan["c4_lock_commit"],
        "expected_dataset_sha256": EXPECTED_DATASET_SHA, "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
        "checkpoint_sha256": prepared.data.final.checkpoint_sha256, "testing_rows_loaded": False,
        "frozen_reference_parity": True, "filter_replay_intervals": 72, "cgm_hidden_updates_per_window": 24,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("develop", "validate"))
    stage = parser.parse_args().stage
    plan, commit, cplan, prior, clock = verify()
    RESULTS.mkdir(exist_ok=True)
    with threadpool_limits(limits=1):
        if stage == "develop":
            if LOCK.exists():
                raise ValueError("A Phase 19.3 validation lock already exists")
            develop(plan, cplan, prior, clock)
        else:
            validate(plan, commit, cplan, prior, clock)


if __name__ == "__main__":
    main()
