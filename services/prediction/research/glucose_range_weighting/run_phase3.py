"""Calibrate, train and evaluate the four independent Phase 3 objectives."""
from __future__ import annotations

import argparse
import json
import math

import numpy as np
import pandas as pd
import torch
from torch.utils.data import Subset

import run_experiment as base
from common import (
    CONFIG_PATH, OUTPUTS, ROOT, build_windows, load_research_data, predict_dataset,
    read_json, sha256, weighted_forecast_loss, write_json,
)
from run_phase2 import SEEDS, TABLES, phase1_provenance, reuse_runs
from transition_loss import A1_MULTIPLIERS, TransitionObjective, auxiliary_loss, transition_mask
from transition_metrics import diagnostic_rows

PHASE3_CONFIG = ROOT / "phase3_config.json"
CALIBRATION = ROOT / "phase3_calibration.json"
WORK = OUTPUTS / "phase3"
RESULTS = ROOT / "phase3"
CANDIDATES = ("T1", "T2", "T3", "T4")
HISTORICAL = ("A0", "A1", "W1", "S2")
PHASE2_COMMIT = "740ebe7c6fa78eaded5291a94e93bf4f67f21b15"
SCENARIOS = ("known_inputs", "deployment_no_new_events")


def context():
    original = read_json(CONFIG_PATH)
    settings = read_json(PHASE3_CONFIG)
    provenance = phase1_provenance(original)
    if read_json(ROOT / "phase2/provenance.json") != provenance:
        raise ValueError("Phase 2 references do not match Phase 1 provenance")
    return original, settings, provenance


def windows(stride, provenance, *, development):
    data = load_research_data()
    split = "development" if development else "validation"
    bundle = build_windows(data.frame, split, stride=stride)
    if len(bundle.dataset) != provenance[f"{split}_windows"]:
        raise ValueError(f"{split} window counts differ from the earlier phases")
    return data, bundle


def calibrate():
    original, settings, provenance = context()
    if CALIBRATION.exists():
        checked_calibration(provenance)
        return
    data, development = windows(original["window_stride_steps"], provenance, development=True)
    torch.set_num_threads(original["threads"])
    count = settings["calibration"]["deterministic_evenly_spaced_windows"]
    indexes = np.linspace(0, len(development.dataset) - 1, count, dtype=int)
    subset = Subset(development.dataset, indexes.tolist())
    prediction, target, _ = predict_dataset(data.final.model, subset, scenario="known_inputs")
    prediction, target = torch.from_numpy(prediction), torch.from_numpy(target)
    origin = development.dataset.tensors[0][indexes, -1, 0]
    a1_loss = float(weighted_forecast_loss(prediction, target, A1_MULTIPLIERS))
    fraction = settings["calibration"]["target_fraction_of_a1_forecast_loss_at_a0"]
    measurements = {name: float(auxiliary_loss(name, prediction, target, origin, settings["experiments"][name]))
                    for name in CANDIDATES[1:]}
    if not all(math.isfinite(value) and value > 0 for value in (a1_loss, *measurements.values())):
        raise ValueError("Nonpositive or nonfinite calibration measurement")
    write_json(CALIBRATION, {
        "phase3_config_sha256": sha256(PHASE3_CONFIG),
        **provenance, "development_calibration_windows": count,
        "a1_forecast_loss_at_a0": a1_loss,
        "transition_target_fraction": float(transition_mask(target, origin).float().mean()),
        "unscaled_auxiliary_losses_at_a0": measurements,
        "coefficients": {name: fraction * a1_loss / value for name, value in measurements.items()},
    })
    print(CALIBRATION.read_text(), end="", flush=True)


def checked_calibration(provenance):
    calibration = read_json(CALIBRATION)
    expected = {**provenance, "phase3_config_sha256": sha256(PHASE3_CONFIG)}
    if any(calibration.get(key) != value for key, value in expected.items()):
        raise ValueError("Phase 3 calibration identity does not match the benchmark")
    return calibration


def run_path(name, seed):
    return WORK / f"{name}_seed{seed}.json"


def run_identity(name, seed, control, provenance):
    return {**provenance, "phase2_base_commit": PHASE2_COMMIT, "experiment": name, "seed": seed,
            "reference_epochs": int(control.actual_epochs), "calibration_sha256": sha256(CALIBRATION)}


def train_seed(seed):
    original, settings, provenance = context()
    calibration = checked_calibration(provenance)
    controls = reuse_runs(provenance).query("experiment == 'A1'").set_index("seed")
    control = controls.loc[seed]
    data, development = windows(original["window_stride_steps"], provenance, development=True)
    validation = build_windows(data.frame, "validation", stride=original["window_stride_steps"])
    if len(validation.dataset) != provenance["validation_windows"]:
        raise ValueError("Validation window counts differ from A1")
    torch.set_num_threads(original["threads"])
    if original["compile_rk4"]:
        base.optimize.advance = torch.compile(base.optimize.advance, dynamic=True)
    WORK.mkdir(parents=True, exist_ok=True)
    for name in CANDIDATES:
        identity = run_identity(name, seed, control, provenance)
        path = run_path(name, seed)
        if path.exists():
            if read_json(path)["signature"] != identity:
                raise ValueError(f"Incompatible cached evaluation for {name} seed {seed}")
            continue
        objective = TransitionObjective(
            name, settings["experiments"][name], calibration["coefficients"].get(name), sha256(CALIBRATION),
        )
        model, _, summary = base.train_one(
            name, A1_MULTIPLIERS, seed, data, development, validation,
            checkpoint_dir=WORK / "checkpoints", fixed_epochs=int(control.actual_epochs), objective=objective,
        )
        expected_updates = int(control.actual_epochs) * math.ceil(len(development.dataset) / original["batch_size"])
        last = torch.load(WORK / "checkpoints" / f"{name}_seed{seed}_last.pt", map_location="cpu", weights_only=True)
        steps = {int(state["step"].item()) for state in last["optimizer"]["state"].values()}
        if steps != {expected_updates} or summary["optimizer_updates"] != expected_updates:
            raise AssertionError("Phase 3 training updates did not match A1")
        diagnostics = []

        def observe(scenario, prediction, target):
            diagnostics.extend(diagnostic_rows(scenario, prediction, target, validation, settings["evaluation"]))

        tables = base.evaluate_model(name, seed, model, validation, prediction_dir=None, observe=observe)
        payload = {
            "signature": identity, "run": {**summary, "source": "phase3"},
            "diagnostics": diagnostics,
            "tables": {key: json.loads(frame.to_json(orient="records", double_precision=15))
                       for key, frame in zip(TABLES, tables)},
        }
        temp = path.with_suffix(".tmp")
        write_json(temp, payload)
        temp.replace(path)
        print(f"{name} seed {seed} complete ({expected_updates} updates)", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--calibrate", action="store_true")
    action.add_argument("--train-seed", type=int, choices=SEEDS)
    action.add_argument("--evaluate-references", action="store_true")
    action.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.calibrate:
        calibrate()
    elif args.train_seed is not None:
        train_seed(args.train_seed)
    else:
        from phase3_reporting import evaluate_references, generate_report
        (evaluate_references if args.evaluate_references else generate_report)()


if __name__ == "__main__":
    main()
