"""Transfer frozen gastric calibration and adaptive evidence to A0."""
from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import torch

import run_phase5_5 as phase55
import run_phase6 as phase6
import run_phase7 as phase7
import run_phase9 as phase9
import run_phase10 as phase10
import run_phase10_5 as padova
from adaptive_calibration import rule_strength
from carb_calibration import TG, correct_gastric_time, meal_episodes
from common import (
    AUTHORIZED_DATASET_SHA, DATASET, EXPECTED_DATASET_SHA, INDEPENDENT_SPLIT, PREDICTIONS, REPO, ROOT, ResearchData,
    build_windows, load_research_data, read_json, sha256, verify_research_assets, write_json,
)
from phase6_reporting import curve_metric_rows
from phase7_reporting import acceptance
from physiology_diagnostics import simulate_batch
from run_phase3 import SCENARIOS, SEEDS
from run_phase4 import configure_torch

PLAN = ROOT / "phase11_plan.json"
RESULTS = ROOT / "phase11"
WORK = PREDICTIONS / "phase11"
LOCK = RESULTS / "locked_test_selection.json"
BASELINE = "A0"
ORIGINALS = ("A0+G0", "A0+G2")


def checked_commit(path):
    relative = str(path.relative_to(REPO))
    commit = padova.git("log", "-1", "--format=%H", "--", relative).decode().strip()
    if not commit or padova.git("show", f"{commit}:{relative}") != path.read_bytes():
        raise ValueError(f"Commit {path.name} before running this stage")
    return commit


def verify_plan():
    plan = read_json(PLAN)
    checked_commit(PLAN)
    for name, expected in plan["files"].items():
        if sha256(REPO / name) != expected:
            raise ValueError(f"Frozen Phase 11 input changed: {name}")
    final, _ = verify_research_assets()
    reference, config, provenance = phase9.benchmark()
    rule = phase9.read_lock(provenance)["rules"]["G2"]
    if (plan["originals"][ORIGINALS[0]]["strength"] != config["g0"]["strength"]
            or plan["originals"][ORIGINALS[1]]["rule"] != rule
            or plan["lookback_days"] != config["g0"]["days"]):
        raise ValueError("The original personalization settings changed")
    return plan, final, reference, config


def guarded_acceptance(pooled, a1):
    candidates = sorted(set(pooled.experiment) - {BASELINE})
    if not candidates:
        raise ValueError("Acceptance requires matched candidates")
    baseline = pooled[pooled.experiment.eq(BASELINE)]
    rows = pooled[pooled.experiment.ne(BASELINE)]
    expanded = pd.concat([baseline, *(rows.assign(seed=seed) for seed in SEEDS)], ignore_index=True)
    return acceptance(expanded, candidates=candidates, a1_reference=a1).rename(columns={"seed": "a1_seed"})


def objective_checks(pooled):
    endpoint = pooled.query("scope == 'endpoint' and horizon_min == 60")
    baseline = endpoint[endpoint.experiment.eq(BASELINE)].set_index("scenario")
    candidates = endpoint[endpoint.experiment.ne(BASELINE)].copy()
    aligned = baseline.loc[candidates.scenario].set_axis(candidates.index)
    criteria = {
        "low_improves": candidates.low_threshold_accuracy.gt(aligned.low_threshold_accuracy),
        "high_improves": candidates.high_threshold_accuracy.gt(aligned.high_threshold_accuracy),
        "normal_preserved": candidates.normal_threshold_accuracy.ge(aligned.normal_threshold_accuracy),
        "overall_mae_preserved": candidates.mae.le(aligned.mae),
        "low_recall_preserved": candidates.low_recall.ge(aligned.low_recall),
        "high_recall_preserved": candidates.high_recall.ge(aligned.high_recall),
        "low_fpr_preserved": candidates.low_false_positive_rate.le(aligned.low_false_positive_rate),
        "high_fpr_preserved": candidates.high_false_positive_rate.le(aligned.high_false_positive_rate),
    }
    result = candidates[["experiment", "scenario", "mae"]].assign(
        **criteria,
        balanced_accuracy_gain=candidates.balanced_threshold_accuracy - aligned.balanced_threshold_accuracy,
    )
    result["objective_met"] = result[list(criteria)].all(axis=1)
    return result


def rank_development(pooled, a1):
    target = objective_checks(pooled).groupby("experiment").agg(
        modes_passing=("objective_met", "sum"), worst_balanced_gain=("balanced_accuracy_gain", "min"),
        mean_mae=("mae", "mean"),
    )
    gates = guarded_acceptance(pooled, a1).groupby("experiment").accepted_with_recovery.sum()
    target["guardrail_passes"] = gates
    target["qualified"] = target.modes_passing.eq(len(SCENARIOS)) & target.guardrail_passes.eq(len(SEEDS) * len(SCENARIOS))
    ranked = target.reset_index().sort_values(
        ["qualified", "worst_balanced_gain", "mean_mae", "experiment"], ascending=[False, False, True, True],
    )
    winners = ranked[ranked.qualified]
    return (BASELINE if winners.empty else winners.experiment.iloc[0]), ranked


def corrected_parameters(base, factors, scale):
    corrected = correct_gastric_time(base, factors * scale, 1.)
    unchanged = np.arange(base.shape[1]) != TG
    np.testing.assert_array_equal(corrected[:, unchanged], base[:, unchanged])
    np.testing.assert_array_equal(corrected[factors * scale == 0.], base[factors * scale == 0.])
    phase10.check_parameters(corrected)
    return corrected


def evaluate(data, windows, episodes, reference, config, specs, adjusted, *, split):
    histories, replay, futures, target = phase7.forecast_inputs(windows)
    base, _ = phase6.estimate_reference("A0", 42, data, reference, histories)
    meal_base, _ = phase6.estimate_reference("A0", 42, data, reference, torch.from_numpy(episodes.history))
    records = windows.records
    groups = records.groupby("patient_id").indices
    factors, evidence, scored = phase9.calibrated_inputs(
        records, episodes, meal_base, config, read_json(phase7.CONFIG), allow_independent=split == "testing",
    )
    weights = np.full(len(base), 70.)
    inputs = {}
    metrics, a1, physiology, application, parity = [], [], [], [], {}

    def checked_forecast(history, controls, theta, weight, name, scenario):
        prediction = phase6.native_forecast(history, controls, theta)
        replica, _, negative = simulate_batch(history, controls, theta, weight)
        np.testing.assert_allclose(prediction, replica, rtol=0., atol=.003)
        parity[f"{name}_{scenario}"] = float(np.max(np.abs(prediction - replica)))
        return prediction, negative

    for mode, controls in futures.items():
        prediction, negative = checked_forecast(replay, controls, base, weights, BASELINE, mode)
        inputs[mode] = (controls, prediction, negative)
        metrics.extend(curve_metric_rows(BASELINE, 42, mode, prediction, target, records))
        physiology.extend(phase7.validity_rows(BASELINE, 42, mode, prediction, negative, groups))
    for seed in SEEDS:
        comparator = phase10.a1_parameters(data.final, seed, histories)
        for mode, controls in futures.items():
            prediction = phase6.native_forecast(replay, controls, comparator)
            a1.extend(row for row in curve_metric_rows("A1", seed, mode, prediction, target, records)
                      if row["patient_id"] == "all")

    def candidates(choices):
        for name, definition in choices.items():
            rule = definition.get("rule")
            gate = evidence[rule["days"]] if rule else None
            scale = (rule_strength(rule, gate, config["g0"]["strength"]) if rule
                     else np.full(len(base), definition["strength"]))
            theta = corrected_parameters(base, factors, scale)
            active = theta[:, TG] != base[:, TG]
            coverage = phase9.application_rows(records, name, 42, factors, scale, gate)
            for entry in coverage:
                indexes = slice(None) if entry["patient_id"] == "all" else groups[entry["patient_id"]]
                entry["changed_tmax_g_windows"] = int(active[indexes].sum())
                application.append(entry)
            for mode, (controls, baseline, negative) in inputs.items():
                prediction = baseline.copy()
                if active.any():
                    pred, current_negative = checked_forecast(replay[active], controls[active], theta[active],
                                                              weights[active], name, mode)
                    np.testing.assert_array_equal(current_negative, negative[active])
                    prediction[active] = pred
                metrics.extend(curve_metric_rows(name, 42, mode, prediction, target, records))
                physiology.extend(phase7.validity_rows(name, 42, mode, prediction, negative, groups))
            print(f"Completed {split} {name}.", flush=True)

    candidates(specs)
    a1 = pd.DataFrame(a1)
    if adjusted:
        original = pd.DataFrame(metrics).query("patient_id == 'all'")
        selected, _ = rank_development(original, a1)
        if selected == BASELINE:
            candidates(adjusted)
    return {
        "metrics": pd.DataFrame(metrics), "guardrail_a1": a1, "physiology": pd.DataFrame(physiology),
        "application": pd.DataFrame(application),
    }, {"eligible_meals": len(episodes.records), "scored_historical_gains": scored, "kernel_parity_max_mg_dl": parity}


def summarize(split, tables, audit):
    WORK.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(exist_ok=True)
    for name, frame in tables.items():
        frame.to_csv(WORK / f"{split}_{name}.csv", index=False)
    pooled = tables["metrics"].query("patient_id == 'all'")
    guarded_acceptance(pooled, tables["guardrail_a1"]).to_csv(RESULTS / f"{split}_acceptance.csv", index=False)
    objective_checks(pooled).to_csv(RESULTS / f"{split}_objective.csv", index=False)
    write_json(RESULTS / f"{split}_audit.json", audit)


def read_staged(split):
    return {name: pd.read_csv(WORK / f"{split}_{name}.csv") for name in
            ("metrics", "guardrail_a1", "physiology", "application")}


def fit_development_choice(tables):
    return rank_development(tables["metrics"].query("patient_id == 'all'"), tables["guardrail_a1"])


def audit_baseline(metrics, split):
    path = ROOT / ("phase9/forecast_by_seed.csv" if split == "validation" else "phase10_5/forecast_by_seed.csv")
    columns = ["n", "mae", "threshold_accuracy", "high_threshold_accuracy", "low_threshold_accuracy"]
    index = ["scenario", "scope", "horizon_min"]
    actual, archived = (table.query("experiment == 'A0' and patient_id == 'all'").set_index(index)[columns].sort_index()
                        for table in (metrics, pd.read_csv(path)))
    pd.testing.assert_frame_equal(actual, archived, check_dtype=False, atol=1e-7, rtol=1e-6)


def pretest():
    plan, _, reference, config = verify_plan()
    configure_torch(reference.original)
    data = load_research_data()
    prep = read_json(phase7.CONFIG)
    stride = reference.original["window_stride_steps"]
    development = build_windows(data.frame, "development", stride=stride)
    if len(development.records) != plan["development_windows"]:
        raise ValueError("Unexpected development cohort")
    dev = data.frame[data.frame.split.eq("development")]
    episodes = meal_episodes(dev, "development", prep)
    tables, detail = evaluate(data, development, episodes, reference, config, plan["originals"], plan["adjustments"],
                              split="development")
    summarize("development", tables, {"windows": len(development.records), **detail})
    selected, rank = fit_development_choice(tables)
    rank.to_csv(RESULTS / "development_selection.csv", index=False)

    windows, audit = phase55.load_validation(reference, data)
    validation = data.frame[data.frame.split.eq("validation")]
    episodes = meal_episodes(validation, "validation", prep)
    specs = locked_variants(plan, selected)
    tables, detail = evaluate(data, windows, episodes, reference, config, specs, {}, split="validation")
    audit_baseline(tables["metrics"], "validation")
    summarize("validation", tables, {**audit, **detail, "development_choice": selected})


def locked_variants(plan, selected):
    specs = plan["originals"].copy()
    if selected in plan["adjustments"]:
        specs[selected] = plan["adjustments"][selected]
    return specs


def pretest_evidence():
    names = [f"{split}_{kind}" for split in ("development", "validation") for kind in ("audit", "acceptance", "objective")]
    return {f"{name}.{ext}": sha256(RESULTS / f"{name}.{ext}") for name in names
            for ext in ["json" if name.endswith("audit") else "csv"]} | {
        "development_selection.csv": sha256(RESULTS / "development_selection.csv")
    }


def lock_selection():
    plan, *_ = verify_plan()
    selected, _ = fit_development_choice(read_staged("development"))
    if read_json(RESULTS / "validation_audit.json")["development_choice"] != selected:
        raise ValueError("Validation did not use the development choice")
    if LOCK.exists():
        raise ValueError("A Phase 11 lock already exists")
    write_json(LOCK, {"selected_on_development": selected, "variants": locked_variants(plan, selected),
                      "plan_sha256": sha256(PLAN), "pretest_artifacts": pretest_evidence()})


def test():
    plan, final, reference, config = verify_plan()
    commit = checked_commit(LOCK)
    lock = read_json(LOCK)
    if lock["plan_sha256"] != sha256(PLAN) or lock["pretest_artifacts"] != pretest_evidence():
        raise ValueError("The pretest plan or evidence changed")
    if lock["variants"] != locked_variants(plan, lock["selected_on_development"]):
        raise ValueError("The test variants differ from the locked rules")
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
    prior = read_json(ROOT / "phase10_5" / "provenance.json")["test_windows"]
    audit["deployment_inputs_sha256"] = padova.verify_proxy(windows)
    if any(prior[key] != value for key, value in audit.items()):
        raise ValueError("Testing tensors differ from Phase 10.5")
    windows = replace(windows, records=windows.records.assign(split=INDEPENDENT_SPLIT))
    episodes = meal_episodes(frame.assign(split=INDEPENDENT_SPLIT), INDEPENDENT_SPLIT, read_json(phase7.CONFIG),
                             allow_independent=True)
    tables, detail = evaluate(ResearchData(final, frame, {}), windows, episodes, reference, config,
                              lock["variants"], {}, split="testing")
    audit_baseline(tables["metrics"], "testing")
    summarize("testing", tables, {**audit, **detail, "testing_lock_commit": commit, "testing_rows": len(frame),
                                 "checkpoint_sha256": final.checkpoint_sha256,
                                 "expected_dataset_sha256": EXPECTED_DATASET_SHA,
                                 "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
                                 "historical_exposure": "exploratory_retest"})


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
        from phase11_reporting import save_report
        save_report()


if __name__ == "__main__":
    main()
