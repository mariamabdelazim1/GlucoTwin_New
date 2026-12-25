"""Retrain the R3 recipe from scratch in patient-disjoint development folds."""
from __future__ import annotations

import argparse
import fcntl

import numpy as np
import pandas as pd
import torch
from sklearn.model_selection import StratifiedKFold

import run_experiment as base
import run_phase5_5 as phase55
import run_phase7 as phase7
from carb_calibration import PATIENT_KEY
from common import FEATURES, OUTPUTS, ROOT, WindowBundle, build_windows, load_research_data, optimize, read_json
from common import sha256, weighted_forecast_loss, write_json
from history_preprocessing import HistoryEncoder
from low_recovery_loss import RecoveryObjective
from phase6_reporting import curve_metric_rows, metric_mean
from physiology_diagnostics import simulate_batch
from run_phase4 import configure_torch
from transition_loss import A1_MULTIPLIERS, auxiliary_loss

CONFIG = ROOT / "phase8_config.json"
WORK = OUTPUTS / "phase8"
RESULTS = ROOT / "phase8"
EXPERIMENT = "R3-CV"


def protocol():
    reference, _, anchor = phase7.benchmark()
    config = read_json(CONFIG)
    return reference, config, {**anchor, "phase7_commit": "f53df99814c75467b256e0ab09303c024fca8267",
                               "phase8_config_sha256": sha256(CONFIG)}


def patient_folds(frame, config):
    if set(frame.split) != {"development"}:
        raise ValueError("The Phase 8 fold population must be development only")
    patients = frame[PATIENT_KEY].drop_duplicates().sort_values(PATIENT_KEY).reset_index(drop=True)
    strata = patients.patient_id.str.split("#", n=1).str[0]
    splitter = StratifiedKFold(n_splits=config["folds"], shuffle=True, random_state=config["split_seed"])
    for fold, (_, heldout) in enumerate(splitter.split(patients, strata), start=1):
        patients.loc[heldout, "fold"] = fold
    return patients.astype({"fold": int})


def select_fold_rows(frame, assignments, fold):
    if set(frame.split) != {"development"}:
        raise ValueError("Folds can only select development rows")
    by_patient = assignments.set_index(PATIENT_KEY).fold
    membership = pd.MultiIndex.from_frame(frame[PATIENT_KEY]).map(by_patient)
    if membership.isna().any() or fold not in set(membership):
        raise ValueError("Missing fold membership")
    return membership == fold


def select_windows(windows, mask):
    indices = np.flatnonzero(mask)
    return WindowBundle(torch.utils.data.TensorDataset(*(tensor[indices] for tensor in windows.dataset.tensors)),
                        windows.records.iloc[indices].reset_index(drop=True), pd.DataFrame())


class ColdStartFactory:
    """The R3 encoder initialized with fold-only moments and nominal physiology."""

    def __init__(self, fit_frame, identity):
        values = fit_frame.loc[fit_frame.source_minute_count.eq(5), FEATURES].to_numpy(np.float64)
        self.mean = values.mean(axis=0).tolist()
        self.scale = np.maximum(values.std(axis=0), 1e-6).tolist()
        self.signature = {**identity, "initialization": "random_gru_nominal_physiology",
                          "feature_mean": self.mean, "feature_scale": self.scale}

    def __call__(self, _final):
        return HistoryEncoder(optimize.ParameterGRU(self.mean, self.scale), 288, None, None)


def calibrate_shape(training, settings, config):
    count = min(len(training.dataset), config["coefficient_windows"])
    ix = np.linspace(0, len(training.dataset) - 1, count, dtype=int)
    history, future, target = (tensor[ix] for tensor in training.dataset.tensors)
    replay = history[:, -73:].contiguous().numpy()
    nominal = np.broadcast_to(np.asarray(optimize.NOMINAL), (count, 7)).copy()
    predictions = torch.from_numpy(simulate_batch(replay, future.numpy(), nominal, np.full(count, 70.))[0])
    point = float(weighted_forecast_loss(predictions, target, A1_MULTIPLIERS))
    shape = float(auxiliary_loss("T4", predictions, target, history[:, -1, 0], settings))
    if not (np.isfinite(point) and np.isfinite(shape) and shape > 0 and point > 0):
        raise ValueError("Invalid fold-training shape calibration")
    return {"windows": count, "point_loss": point, "shape_loss": shape,
            "coefficient": config["coefficient_fraction"] * point / shape}


def fit_fold(fold, seeds):
    reference, config, provenance = protocol()
    configure_torch(reference.original)
    data = load_research_data()
    frame = data.frame[data.frame.split.eq("development")].copy()
    assignments = patient_folds(frame, config)
    held_rows = select_fold_rows(frame, assignments, fold)
    windows = build_windows(frame, "development", stride=reference.original["window_stride_steps"])
    held_windows = select_fold_rows(windows.records, assignments, fold)
    fit = select_windows(windows, ~held_windows)
    heldout = select_windows(windows, held_windows)
    held_patients = sorted(heldout.records.patient_id.unique())
    fit_patients = sorted(fit.records.patient_id.unique())
    if set(held_patients) & set(fit_patients):
        raise AssertionError("A patient crosses the fold boundary")
    identity = {**provenance, "fold": fold, "fit_patients": fit_patients, "heldout_patients": held_patients,
                "fit_windows": len(fit.dataset), "heldout_windows": len(heldout.dataset)}
    factory = ColdStartFactory(frame.loc[~held_rows], identity)
    shape = reference.phase3["experiments"]["T4"]
    calibration = calibrate_shape(fit, shape, config)
    name = f"fold{fold}"
    register = WORK / "checkpoints"
    WORK.mkdir(parents=True, exist_ok=True)
    for seed in seeds:
        path = WORK / f"{name}_seed{seed}.json"
        with path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if path.is_file():
                if read_json(path)["identity"] != identity:
                    raise ValueError("Fold result identity changed")
                continue
            objective = RecoveryObjective({"low": 2.}, shape, calibration["coefficient"], {}, identity)
            model, _, run = base.train_one(
                name, objective.multipliers, seed, data, fit, None, checkpoint_dir=register,
                fixed_epochs=config["epochs"], objective=objective, model_factory=factory,
            )
            if run["selection_windows"] or run["best_epoch"] != config["epochs"]:
                raise AssertionError("Held-out performance cannot select a fold checkpoint")
            _, replay, futures, actual = phase7.forecast_inputs(heldout)
            model.eval()
            with torch.inference_mode():
                parameters = torch.cat([model(batch) for batch in heldout.dataset.tensors[0].split(1024)]).numpy()
            tables = []
            for scenario, future in futures.items():
                prediction = simulate_batch(replay, future, parameters, np.full(len(actual), 70.))[0]
                tables.extend(curve_metric_rows(EXPERIMENT, seed, scenario, prediction, actual, heldout.records))
            patient_metrics = pd.DataFrame(tables).query("patient_id != 'all'").assign(fold=fold)
            patient_metrics.to_csv(WORK / f"{name}_seed{seed}.csv", index=False)
            checkpoint = register / f"{name}_seed{seed}_best.pt"
            write_json(path, {"identity": identity, "run": run, "factory": factory.signature,
                              "shape_calibration": calibration, "checkpoint_sha256": sha256(checkpoint)})
            print(f"Scored {len(heldout.dataset):,} disjoint windows from fold {fold}, seed {seed}.", flush=True)


def summarize():
    _, config, provenance = protocol()
    frame = load_research_data().frame.query("split == 'development'")
    assignments = patient_folds(frame, config)
    records, runs = [], []
    for fold in range(1, config["folds"] + 1):
        patients = set(assignments.loc[assignments.fold.eq(fold), "patient_id"])
        for seed in config["seeds"]:
            name = f"fold{fold}_seed{seed}"
            run = read_json(WORK / f"{name}.json")
            if (any(run["identity"].get(key) != value for key, value in provenance.items())
                    or set(run["identity"]["heldout_patients"]) != patients
                    or set(run["identity"]["fit_patients"]) != set(assignments.patient_id) - patients
                    or run["checkpoint_sha256"] != sha256(WORK / "checkpoints" / f"{name}_best.pt")):
                raise ValueError(f"Fold artifact mismatch for {name}")
            metrics = pd.read_csv(WORK / f"{name}.csv")
            if set(metrics.patient_id) != patients or set(metrics.seed) != {seed}:
                raise ValueError(f"Unexpected out-of-fold cohort for {name}")
            records.append(metrics)
            runs.append({"fold": fold, "seed": seed, "fit_patients": len(run["identity"]["fit_patients"]),
                         "heldout_patients": len(patients), "heldout_windows": run["identity"]["heldout_windows"],
                         "fit_windows": run["identity"]["fit_windows"], "epochs": run["run"]["actual_epochs"],
                         "optimizer_updates": run["run"]["optimizer_updates"], "selection_windows": run["run"]["selection_windows"],
                         "t4_coefficient": run["shape_calibration"]["coefficient"],
                         "feature_mean": run["factory"]["feature_mean"], "feature_scale": run["factory"]["feature_scale"],
                         "checkpoint_sha256": run["checkpoint_sha256"]})
    rows = pd.concat(records, ignore_index=True)
    keys = ["patient_id", "seed", "scenario", "scope", "horizon_min"]
    if rows.duplicated(keys).any() or len(rows) != len(assignments) * len(config["seeds"]) * 2 * 4:
        raise AssertionError("Out-of-fold patient coverage is incomplete or repeated")
    RESULTS.mkdir(exist_ok=True)
    assignments.to_csv(RESULTS / "fold_assignments.csv", index=False)
    rows.to_csv(RESULTS / "patient_by_seed.csv", index=False)
    means = metric_mean(rows, per_patient=True)
    means.to_csv(RESULTS / "patient_mean_sd.csv", index=False)
    pd.DataFrame(runs).to_csv(RESULTS / "training_runs.csv", index=False)
    write_json(RESULTS / "provenance.json", provenance)
    from phase8_9_reporting import report_phase8
    report_phase8(rows, config)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--fold", type=int, choices=range(1, 4))
    action.add_argument("--report", action="store_true")
    parser.add_argument("--seed", action="append", type=int, choices=(42, 123, 2026))
    args = parser.parse_args()
    if args.report:
        summarize()
    else:
        fit_fold(args.fold, args.seed or read_json(CONFIG)["seeds"])


if __name__ == "__main__":
    main()
