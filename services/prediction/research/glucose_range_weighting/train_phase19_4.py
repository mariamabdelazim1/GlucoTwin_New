"""Train matched, patient-disjoint GRU experiments under the Phase 1 objective."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
from math import ceil
from unittest.mock import patch

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import run_experiment as training
import run_phase7 as phase7
import run_phase8 as phase8
import run_phase11 as phase11
import run_phase14 as phase14
import run_phase19_2 as phase192
from common import CHECKPOINTS, HORIZON_INDEX, OUTPUTS, REPO, ROOT, build_windows, optimize, read_json, sha256, verify_research_assets, write_json
from parameter_features import ParameterFactory, PhysiologyObjective, fit_normalization
from phase6_reporting import curve_metric_rows
from physiology_diagnostics import simulate_batch
from run_phase3 import SCENARIOS, SEEDS
from run_phase4 import configure_torch

PLAN = ROOT / "phase19_4_plan.json"
RESULTS = ROOT / "phase19_4"
WORK = OUTPUTS / "phase19_4"
REGISTER = WORK / "checkpoints"
COMBINATION = RESULTS / "combination_lock.json"
LOCK = RESULTS / "validation_lock.json"
SINGLES = ("P0", "P1", "P2", "P3", "P4", "P5")
MODELS = (*SINGLES, "P6")
FOLDS = ("fold1", "fold2", "fold3")
MULTIPLIERS = {"low": 1., "normal": 1., "high": 1.}


def verify_plan():
    commit = phase11.checked_commit(PLAN)
    plan = read_json(PLAN)
    for name, digest in plan["files"].items():
        if sha256(REPO / name) != digest:
            raise ValueError(f"Changed Phase 19.4 input {name}")
    return plan, commit


def recipes(plan, names):
    specs = plan["recipes"].copy()
    if "P6" in names:
        phase11.checked_commit(COMBINATION)
        lock = read_json(COMBINATION)
        if lock["plan_sha256"] != sha256(PLAN):
            raise ValueError("Wrong P6 development lock")
        specs["P6"] = lock["recipe"]
    return {name: specs[name] for name in names}


def checkpoint_path(scope, name, seed):
    return REGISTER / scope / f"{name}_seed{seed}_best.pt"


def outcome_path(scope, name, seed):
    return WORK / scope / f"{name}_seed{seed}.json"


@torch.inference_mode()
def parameters(model, histories):
    model.eval()
    theta = torch.cat([model(batch) for batch in histories.split(1024)]).numpy()
    if (not np.isfinite(theta).all() or (theta < optimize.LOWER).any() or (theta > optimize.UPPER).any()):
        raise ValueError("GRU produced parameters outside the frozen physiological bounds")
    return theta


def check_train_scope(final, scope):
    data = phase14.load_split(final, "development")
    frame = data.frame
    config = read_json(training.CONFIG_PATH)
    windows = build_windows(frame, "development", stride=config["window_stride_steps"])
    if len(windows.records) != 36499:
        raise ValueError("Development population differs from the archived benchmark")
    if scope == "full":
        return data, frame, windows, None
    assignments = phase8.patient_folds(frame, read_json(phase8.CONFIG))
    pd.testing.assert_frame_equal(assignments, pd.read_csv(phase8.RESULTS / "fold_assignments.csv"), check_dtype=False)
    number = int(scope[-1])
    held_rows = phase8.select_fold_rows(frame, assignments, number)
    held_windows = phase8.select_fold_rows(windows.records, assignments, number)
    fit = phase8.select_windows(windows, ~held_windows)
    holdout = phase8.select_windows(windows, held_windows)
    if set(fit.records.patient_id).intersection(holdout.records.patient_id):
        raise AssertionError("Training and held-out patients overlap")
    return data, frame.loc[~held_rows], fit, holdout


def fold_outcomes(name, seed, model, heldout):
    history, replay, futures, target = phase7.forecast_inputs(heldout)
    theta = parameters(model, history)
    rows = []
    for mode, future in futures.items():
        prediction, _, negative = simulate_batch(replay, future, theta, np.full(len(theta), 70.))
        rows.extend({**row, "negative_egp_window_rate": float((negative > 0).mean())}
                    for row in curve_metric_rows(name, seed, mode, prediction, target, heldout.records)
                    if row["patient_id"] == "all")
    return rows


def fit(plan, scope, names, seeds):
    specs = recipes(plan, names)
    final, _ = verify_research_assets()
    data, frame, training_windows, heldout = check_train_scope(final, scope)
    original = read_json(training.CONFIG_PATH)
    configure_torch(original)
    budget = plan["epochs"] * ceil(len(training_windows.dataset) / original["batch_size"])
    normalization = {}
    (WORK / scope).mkdir(parents=True, exist_ok=True)
    for name, recipe in specs.items():
        extras = tuple(recipe["extras"])
        if extras not in normalization:
            normalization[extras] = fit_normalization(frame, training_windows, extras)
        identity = {"plan_sha256": sha256(PLAN), "scope": scope, "training_windows": len(training_windows.records),
                    "fit_patients": sorted(training_windows.records.patient_id.unique()),
                    "heldout_patients": [] if heldout is None else sorted(heldout.records.patient_id.unique())}
        factory = ParameterFactory(recipe, normalization[extras], identity)
        for seed in seeds:
            output = outcome_path(scope, name, seed)
            checkpoint = checkpoint_path(scope, name, seed)
            if output.is_file():
                existing = read_json(output)
                if (existing["factory_signature"] != factory.signature or not checkpoint.is_file()
                        or existing["checkpoint_sha256"] != sha256(checkpoint)):
                    raise ValueError(f"Existing research result changed for {scope} {name}/{seed}")
                continue
            objective, capture = None, nullcontext()
            if recipe["physiology_loss"]:
                objective = PhysiologyObjective(optimize.advance, MULTIPLIERS, plan["physiology_loss"])
                capture = patch.object(optimize, "advance", objective.record)
            with capture:
                model, history, summary = training.train_one(
                    name, MULTIPLIERS, seed, data, training_windows, None, fixed_epochs=plan["epochs"],
                    checkpoint_dir=REGISTER / scope, objective=objective, model_factory=factory,
                )
            last = torch.load(checkpoint.with_name(checkpoint.name.replace("_best.pt", "_last.pt")),
                              map_location="cpu", weights_only=True)
            steps = {int(state["step"].item()) for state in last["optimizer"]["state"].values()}
            if summary["optimizer_updates"] != budget or summary["selection_windows"] or steps != {budget}:
                raise ValueError("Mismatch in the fixed update budget")
            results = [] if heldout is None else fold_outcomes(name, seed, model, heldout)
            payload = {"factory_signature": factory.signature, "checkpoint_sha256": sha256(checkpoint),
                       "fitting": summary, "history": history,
                       "fold_metrics": pd.DataFrame(results).to_dict("records")}
            temporary = output.with_suffix(".tmp")
            write_json(temporary, payload)
            temporary.replace(output)
            print(f"{scope} {name} seed {seed}: saved {budget} verified optimizer updates", flush=True)


def collect(scopes, names):
    for scope in scopes:
        for name in names:
            for seed in SEEDS:
                outcome = read_json(outcome_path(scope, name, seed))
                if outcome["factory_signature"]["plan_sha256"] != sha256(PLAN):
                    raise ValueError(f"Training plan mismatch for {scope} {name} seed {seed}")
                if sha256(checkpoint_path(scope, name, seed)) != outcome["checkpoint_sha256"]:
                    raise ValueError(f"Changed checkpoint for {scope} {name} seed {seed}")
                yield scope, name, seed, outcome


def screen(plan, names):
    rows = []
    for scope, name, seed, item in collect(FOLDS, names):
        rows.extend({**row, "fold": scope} for row in item["fold_metrics"])
    metrics = pd.DataFrame(rows)
    comparisons = []
    full = metrics.set_index(["fold", "seed", "scenario", "scope", "horizon_min", "experiment"])
    for scope in FOLDS:
        for seed in SEEDS:
            for mode in SCENARIOS:
                for name in names[1:]:
                    errors = {}
                    for horizon in (60, 120):
                        outcomes = full.loc[(scope, seed, mode, "endpoint", horizon)]
                        errors[horizon] = phase192.deltas(outcomes.loc[name], outcomes.loc["P0"])
                    failed = sum(errors[h][key] < limit if direction == "min" else errors[h][key] > limit
                                 for h, key, direction, limit in plan["selection_margins"])
                    checks = joint_objective(errors[60], errors[120])
                    comparisons.append({
                        "experiment": name, "fold": scope, "seed": seed, "scenario": mode,
                        "risk_budget_violations": failed, "strict_pass": all(checks.values()),
                        "mean_low_high_gain_60": .5 * (errors[60]["delta_low_threshold_accuracy"]
                                                       + errors[60]["delta_high_threshold_accuracy"]),
                        **{f"{k}_{h}": value for h, measures in errors.items() for k, value in measures.items()},
                    })
    changes = pd.DataFrame(comparisons)
    columns = ["risk_budget_violations", "mean_low_high_gain_60", "delta_mae_60", "delta_mae_120"]
    order = (changes.groupby("experiment", as_index=False)[columns].mean()
             .sort_values(columns + ["experiment"], ascending=[True, False, True, True, True]))
    return metrics, changes, order


def joint_objective(change60, change120):
    checks = phase192.strict_objective(change60, change120)
    checks["low60_improved"] = change60["delta_low_threshold_accuracy"] > 0.
    return checks


def combine(plan):
    if COMBINATION.exists():
        raise ValueError("Phase 19.4 combination already locked")
    _, changes, order = screen(plan, SINGLES)
    feature = order[order.experiment.isin(("P1", "P2", "P3"))].iloc[0].experiment
    other = order[order.experiment.isin(("P4", "P5"))].iloc[0].experiment
    recipe = {**plan["recipes"][other], "extras": plan["recipes"][feature]["extras"]}
    changes.to_csv(RESULTS / "dev_singles_changes.csv", index=False)
    order.to_csv(RESULTS / "dev_singles_ranking.csv", index=False)
    write_json(COMBINATION, {"plan_sha256": sha256(PLAN), "components": [feature, other], "recipe": recipe,
                             "ranking_sha256": sha256(RESULTS / "dev_singles_ranking.csv")})
    print(f"Selected {feature} and {other} for P6 using raw held-patient forecasts.", flush=True)


def lock_validation(plan):
    if LOCK.exists():
        raise ValueError("Phase 19.4 validation already locked")
    phase11.checked_commit(COMBINATION)
    metrics, changes, order = screen(plan, MODELS)
    counts = pd.read_csv(phase8.RESULTS / "fold_assignments.csv")
    tables = {"development_metrics": metrics, "development_changes": changes,
              "development_ranking": order, "fold_assignments": counts}
    for name, rows in tables.items():
        rows.to_csv(RESULTS / f"{name}.csv", index=False)
    all_runs, final = [], {}
    for scope, name, seed, item in collect((*FOLDS, "full"), MODELS):
        summary = item["fitting"]
        all_runs.append({"scope": scope, "experiment": name, "seed": seed,
                         "fit_patients": len(item["factory_signature"]["fit_patients"]),
                         "heldout_patients": len(item["factory_signature"]["heldout_patients"]),
                         "fit_windows": summary["training_windows"], "selection_windows": summary["selection_windows"],
                         "epochs": summary["actual_epochs"], "optimizer_updates": summary["optimizer_updates"],
                         "seconds": sum(row["epoch_seconds"] for row in item["history"]),
                         "last_train_loss": item["history"][-1]["train_total_loss"],
                         "checkpoint_sha256": item["checkpoint_sha256"]})
        if scope == "full":
            final[f"{name}/{seed}"] = {"sha256": item["checkpoint_sha256"], "factory": item["factory_signature"]}
    pd.DataFrame(all_runs).to_csv(RESULTS / "training_runs.csv", index=False)
    write_json(LOCK, {
        "plan_sha256": sha256(PLAN), "p6_sha256": sha256(COMBINATION),
        "development_winner": order.iloc[0].experiment, "models": final,
        "evidence_sha256": {name: sha256(RESULTS / f"{name}.csv") for name in (*tables, "training_runs")},
    })
    print(f"Locked {len(final)} final checkpoints before validation. S3 candidate: {order.iloc[0].experiment}.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("fit","combine","lock"))
    parser.add_argument("--scope", choices=(*FOLDS, "full"))
    parser.add_argument("--models", nargs="+", choices=MODELS, default=SINGLES)
    parser.add_argument("--seeds", nargs="+", type=int, choices=SEEDS, default=SEEDS)
    args = parser.parse_args()
    plan, _ = verify_plan()
    RESULTS.mkdir(exist_ok=True)
    with threadpool_limits(limits=1):
        if args.stage == "fit":
            if args.scope is None or LOCK.exists():
                parser.error("Training needs a scope and must precede validation lock")
            fit(plan, args.scope, args.models, args.seeds)
        elif args.stage == "combine":
            combine(plan)
        else:
            lock_validation(plan)


if __name__ == "__main__":
    main()
