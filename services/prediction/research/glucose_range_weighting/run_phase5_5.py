"""Verify the frozen baseline and run matched P3 loss experiments."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import fcntl
import hashlib
import json
import math

import numpy as np
import pandas as pd
import torch
from torch.utils.data import Subset

import run_experiment as base
import run_phase5 as phase5
from common import (
    CHECKPOINTS, EXPECTED_CHECKPOINT_SHA, FEATURES, HORIZON_INDEX, OUTPUTS, ROOT, _checkpoint_split_map,
    build_model, build_windows, deployment_inputs, load_research_data, predict_dataset, read_json, sha256, write_json,
)
from low_recovery_loss import RecoveryObjective, falling_loss, falling_steps, point_loss
from run_phase3 import SEEDS, TABLES, WORK as PHASE3_WORK
from run_phase4 import configure_torch
from transition_loss import A1_MULTIPLIERS
from transition_metrics import diagnostic_rows

CONFIG = ROOT / "phase5_5_config.json"
WORK = OUTPUTS / "phase5_5"
RESULTS = ROOT / "phase5_5"
CALIBRATION = ROOT / "phase5_5_calibration.json"
AUDIT = WORK / "validation_audit.json"
CONTROLS = ("A0", "A1", "T4", "P3")


@dataclass(frozen=True)
class Protocol:
    original: dict
    phase3: dict
    shape_coefficient: float
    model_factory: phase5.PreprocessingFactory
    settings: dict
    provenance: dict


def context():
    original, phase3, calibration, phase5_config, provenance = phase5.context()
    prior = read_json(phase5.RESULTS / "provenance.json")
    if any(prior.get(key) != value for key, value in provenance.items()):
        raise ValueError("Phase 5 archive does not match the research inputs")
    preparation = phase5.checked_preparation(provenance)
    factory = phase5.factory_for("P3", phase5_config, preparation)
    return Protocol(original, phase3, calibration["coefficients"]["T4"], factory, read_json(CONFIG), {
        **provenance, "phase5_base_commit": "59fade98a2b03f4e34633bcd5ce27807dcc142e6",
        "phase5_metrics_sha256": sha256(phase5.RESULTS / "metrics.csv"),
        "phase5_runs_sha256": sha256(phase5.RESULTS / "training_runs.csv"),
        "phase5_5_config_sha256": sha256(CONFIG),
    })


def training_controls():
    frame = pd.read_csv(phase5.RESULTS / "training_runs.csv")
    return frame[frame.experiment.isin(CONTROLS)]


def tensor_digest(array):
    return hashlib.sha256(np.asarray(array, dtype="<f4").tobytes()).hexdigest()


def audit_validation(data, validation, original):
    """Enumerate eligible origins separately from build_windows and verify alignment."""
    records = validation.records
    selected = data.frame[data.frame.split.eq("validation")]
    keys = set(_checkpoint_split_map(data.final.checkpoint).items())
    expected = {key for key, split in keys if split == "validation"}
    patients = []
    offset = 0
    history, known, targets = (tensor.numpy() for tensor in validation.dataset.tensors)
    for (dataset, patient), group in selected.groupby(["dataset", "patient_id"], sort=True):
        n = len(group)
        history_steps, horizon = original["history_steps"], original["horizon_steps"]
        candidates = np.arange(history_steps, n - horizon, original["window_stride_steps"])
        bad_rows = np.r_[0, np.cumsum(group.source_minute_count.to_numpy() != 5)]
        eligible = candidates[bad_rows[candidates + horizon + 1] == bad_rows[candidates - history_steps]]
        end = offset + len(eligible)
        actual = records.iloc[offset:end]
        if (not actual.dataset.eq(str(dataset)).all() or not actual.patient_id.eq(str(patient)).all()
                or not np.array_equal(actual.local_index, eligible)
                or not np.array_equal(actual.origin.to_numpy(), group.timestamp.iloc[eligible].to_numpy())):
            raise ValueError(f"Evaluation origin audit failed for {dataset}/{patient}")
        values = group[FEATURES].to_numpy(dtype=np.float32)
        np.testing.assert_array_equal(targets[offset:end], values[eligible[:, None] + np.arange(1, horizon + 1), 0])
        np.testing.assert_array_equal(known[offset:end], values[eligible[:, None] + np.arange(horizon), 1:])
        np.testing.assert_array_equal(history[offset:end], values[eligible[:, None] + np.arange(-history_steps, 1)])
        patients.append({"dataset": str(dataset), "patient_id": str(patient), "windows": len(eligible),
                         "excluded_windows": len(candidates) - len(eligible)})
        offset = end
    observed = {(row["dataset"], row["patient_id"]) for row in patients}
    if observed != expected or len(patients) != 6 or offset != 10881 or offset != len(records):
        raise ValueError("Independent validation audit differs from the six-patient Phase 5 cohort")
    patient_archive = pd.read_csv(phase5.RESULTS / "per_patient_metrics.csv").query(
        "experiment == 'A0' and scenario == 'known_inputs' and scope == 'endpoint' and horizon_min == 60"
    )
    if {row["patient_id"]: row["windows"] for row in patients} != dict(zip(patient_archive.patient_id, patient_archive.n)):
        raise ValueError("Validation patients or window counts differ from Phase 5")
    return {
        "patients": patients, "window_count": offset,
        "origins_sha256": hashlib.sha256(records[["dataset", "patient_id", "origin"]].to_csv(index=False).encode()).hexdigest(),
        "history_sha256": tensor_digest(history), "targets_sha256": tensor_digest(targets),
        "known_inputs_sha256": tensor_digest(known),
        "deployment_inputs_sha256": tensor_digest(deployment_inputs(validation.dataset.tensors[1]).numpy()),
    }


def evaluate(name, seed, model, validation, settings, *, verify_baseline=False):
    diagnostics = []
    independent = []

    def observe(scenario, prediction, target):
        np.testing.assert_array_equal(target, validation.dataset.tensors[2].numpy())
        diagnostics.extend(diagnostic_rows(scenario, prediction, target, validation, settings))
        if verify_baseline:
            for horizon, index in HORIZON_INDEX.items():
                actual = target[:, index]
                error = np.abs(prediction[:, index] - actual)
                low, high = actual < 70, actual > 180
                hits = error < np.where(high, 30.0, 22.0)
                for label, mask in (("overall", np.ones_like(low)), ("low", low),
                                    ("normal", ~(low | high)), ("high", high)):
                    independent.append({"scenario": scenario, "horizon_min": horizon, "range": label,
                                        "windows": int(mask.sum()), "correct": int(hits[mask].sum()),
                                        "threshold_accuracy": float(hits[mask].mean()),
                                        "mae": float(error[mask].mean(dtype=np.float64))})

    tables = base.evaluate_model(name, seed, model, validation, prediction_dir=None, observe=observe)
    return dict(zip(TABLES, tables)), diagnostics, independent


def check_reference(name, seed, metrics):
    archived = pd.read_csv(phase5.RESULTS / "metrics.csv").query(
        "experiment == @name and seed == @seed and aggregation == 'pooled'"
    )
    keys = ["scenario", "scope", "horizon_min"]
    measured = metrics.query("aggregation == 'pooled'").set_index(keys).sort_index()
    expected = archived.set_index(keys).sort_index()
    columns = list(expected.select_dtypes(include="number").columns)
    pd.testing.assert_frame_equal(measured[columns], expected[columns], check_dtype=False, rtol=1e-6, atol=1e-7)
    return float((measured[columns] - expected[columns]).abs().max().max())


def save_run(name, seed, signature, run, tables, diagnostics):
    path = WORK / f"{name}_seed{seed}.json"
    temporary = path.with_suffix(".tmp")
    write_json(temporary, {"signature": signature, "run": run, "diagnostics": diagnostics,
                           "tables": {key: json.loads(frame.to_json(orient="records", double_precision=15))
                                      for key, frame in tables.items()}})
    temporary.replace(path)


def load_validation(protocol, data):
    validation = build_windows(data.frame, "validation", stride=protocol.original["window_stride_steps"])
    audit = audit_validation(data, validation, protocol.original)
    return validation, audit


def calibrate(protocol, data, development):
    if set(development.records.split) != {"development"}:
        raise ValueError("R5 calibration requires development windows")
    settings = protocol.settings["falling_trend"]
    history, _, target = development.dataset.tensors
    noise_floor = settings["noise_floor_mg_dl_per_step"]
    steps, falling = falling_steps(target, history[:, -1, 0], noise_floor)
    scale = float(steps[falling].double().square().mean().sqrt())
    indexes = np.linspace(0, len(target) - 1, settings["calibration_windows"], dtype=int)
    model = protocol.model_factory(data.final)
    prediction, actual, _ = predict_dataset(model, Subset(development.dataset, indexes.tolist()), scenario="known_inputs")
    prediction, actual = torch.from_numpy(prediction), torch.from_numpy(actual)
    base_loss = float(point_loss(prediction, actual, A1_MULTIPLIERS))
    auxiliary = float(falling_loss(prediction, actual, history[indexes, -1, 0], noise_floor, scale))
    if not all(math.isfinite(x) and x > 0 for x in (scale, base_loss, auxiliary)):
        raise ValueError("Invalid R5 calibration measurements")
    return {"provenance": protocol.provenance, "development_windows": len(target), "falling_steps": int(falling.sum()),
            **settings, "scale_mg_dl": scale, "unscaled_falling_loss": auxiliary,
            "initial_point_loss": base_loss, "coefficient": settings["initial_fraction_of_point_loss"] * base_loss / auxiliary}


def prepare():
    protocol = context()
    configure_torch(protocol.original)
    data = load_research_data()
    validation, audit = load_validation(protocol, data)
    tables, diagnostics, independent = evaluate(
        "A0", 42, data.final.model, validation, protocol.phase3["evaluation"], verify_baseline=True,
    )
    pooled = tables["metrics"].query("aggregation == 'pooled' and scope == 'endpoint'").set_index(
        ["scenario", "horizon_min"],
    )
    for row in independent:
        reference = pooled.loc[(row["scenario"], row["horizon_min"])]
        prefix = "" if row["range"] == "overall" else row["range"] + "_"
        np.testing.assert_allclose([row["threshold_accuracy"], row["mae"]],
                                   [reference[prefix + "threshold_accuracy"], reference[prefix + "mae"]], rtol=1e-8)
    audit.update({"provenance": protocol.provenance, "A0_independent": independent,
                  "A0_max_absolute_difference_vs_phase5": check_reference("A0", 42, tables["metrics"])})
    WORK.mkdir(parents=True, exist_ok=True)
    save_run("A0", 42, run_identity(protocol, audit, "A0", 42),
             {"experiment": "A0", "seed": 42, "numerical_failures": 0, "source": "frozen_phase5_5_reevaluation"},
             tables, diagnostics)
    write_json(AUDIT, audit)
    print(f"Reproduced frozen A0 on {audit['window_count']:,} windows from {len(audit['patients'])} patients.", flush=True)
    development = build_windows(data.frame, "development", stride=protocol.original["window_stride_steps"])
    if len(development.dataset) != protocol.provenance["development_windows"]:
        raise ValueError("Development cohort differs from P3")
    if CALIBRATION.exists():
        checked_calibration(protocol)
    else:
        write_json(CALIBRATION, calibrate(protocol, data, development))
    print(f"R5 development-only coefficient {checked_calibration(protocol)['coefficient']:.6f}.", flush=True)


def checked_calibration(protocol):
    calibration = read_json(CALIBRATION)
    if calibration["provenance"] != protocol.provenance:
        raise ValueError("R5 calibration provenance differs from the current protocol")
    return calibration


def validation_digests(audit):
    return {key: value for key, value in audit.items() if key.endswith("_sha256")}


def checked_audit(protocol, audit):
    expected = read_json(AUDIT)
    if expected["provenance"] != protocol.provenance or validation_digests(audit) != validation_digests(expected):
        raise ValueError("Evaluation windows differ from the frozen A0 reevaluation")
    return expected


def run_identity(protocol, audit, name, seed, control=None):
    identity = {"provenance": protocol.provenance, "validation": validation_digests(audit),
                "experiment": name, "seed": seed}
    if control is not None:
        identity.update({"reference_epochs": int(control.actual_epochs), "reference_updates": int(control.optimizer_updates),
                         "calibration_sha256": sha256(CALIBRATION)})
    return identity


def cached_run(name, seed, identity):
    path = WORK / f"{name}_seed{seed}.json"
    if not path.exists():
        return None
    payload = read_json(path)
    if payload["signature"] != identity:
        raise ValueError(f"Incompatible cached evaluation for {name} seed {seed}")
    return payload


def evaluate_controls():
    protocol = context()
    configure_torch(protocol.original)
    data = load_research_data()
    validation, audit = load_validation(protocol, data)
    checked_audit(protocol, audit)
    paths = {"A1": CHECKPOINTS, "T4": PHASE3_WORK / "checkpoints", "P3": phase5.WORK / "checkpoints"}
    for name, directory in paths.items():
        for seed in SEEDS:
            identity = run_identity(protocol, audit, name, seed)
            if cached_run(name, seed, identity):
                continue
            checkpoint_path = directory / f"{name}_seed{seed}_best.pt"
            saved = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
            if saved["source_checkpoint_sha256"] != EXPECTED_CHECKPOINT_SHA or saved["summary"]["run_id"] != f"{name}_seed{seed}":
                raise ValueError(f"Incompatible reference checkpoint {checkpoint_path.name}")
            factory = protocol.model_factory if name == "P3" else build_model
            model = factory(data.final)
            model.load_state_dict(saved["state_dict"], strict=True)
            tables, diagnostics, _ = evaluate(name, seed, model, validation, protocol.phase3["evaluation"])
            difference = check_reference(name, seed, tables["metrics"])
            save_run(name, seed, identity, {**saved["summary"], "source": "reused_checkpoint_reevaluated",
                     "checkpoint_sha256": sha256(checkpoint_path), "max_metric_delta_vs_phase5": difference}, tables, diagnostics)
            print(f"Reproduced {name} seed {seed} from its saved checkpoint.", flush=True)


def train_seed(seed, variants):
    protocol = context()
    falling = checked_calibration(protocol)
    configure_torch(protocol.original)
    data = load_research_data()
    validation, audit = load_validation(protocol, data)
    checked_audit(protocol, audit)
    development = build_windows(data.frame, "development", stride=protocol.original["window_stride_steps"])
    control = training_controls().query("experiment == 'P3' and seed == @seed").iloc[0]
    if len(development.dataset) != control.training_windows:
        raise ValueError("Development windows differ from P3")
    for name in variants:
        with (WORK / f"{name}_seed{seed}.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            identity = run_identity(protocol, audit, name, seed, control)
            if cached_run(name, seed, identity):
                continue
            objective = RecoveryObjective(protocol.settings["experiments"][name], protocol.phase3["experiments"]["T4"],
                                          protocol.shape_coefficient, falling, identity)
            model, history, summary = base.train_one(
                name, objective.multipliers, seed, data, development, validation, checkpoint_dir=WORK / "checkpoints",
                fixed_epochs=int(control.actual_epochs), objective=objective, model_factory=protocol.model_factory,
            )
            budget = int(control.optimizer_updates)
            last = torch.load(WORK / "checkpoints" / f"{name}_seed{seed}_last.pt", map_location="cpu", weights_only=True)
            steps = {int(state["step"].item()) for state in last["optimizer"]["state"].values()}
            if steps != {budget} or summary["optimizer_updates"] != budget:
                raise AssertionError("Optimizer update count differs from P3")
            tables, diagnostics, _ = evaluate(name, seed, model, validation, protocol.phase3["evaluation"])
            save_run(name, seed, identity, {**summary, "source": "phase5_5", "reference": "P3",
                     "shape_coefficient": protocol.shape_coefficient,
                     "training_wall_seconds": sum(row["epoch_seconds"] for row in history)}, tables, diagnostics)
            print(f"{name} seed {seed} complete ({budget} updates).", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare", action="store_true")
    action.add_argument("--controls", action="store_true")
    action.add_argument("--train-seed", type=int, choices=SEEDS)
    action.add_argument("--report", action="store_true")
    parser.add_argument("--variant", action="append", choices=tuple(read_json(CONFIG)["experiments"]))
    args = parser.parse_args()
    if args.prepare:
        prepare()
    elif args.controls:
        evaluate_controls()
    elif args.train_seed is not None:
        variants = args.variant or list(read_json(CONFIG)["experiments"])
        WORK.mkdir(parents=True, exist_ok=True)
        train_seed(args.train_seed, variants)
    else:
        from phase5_5_reporting import generate_report
        generate_report()


if __name__ == "__main__":
    main()
