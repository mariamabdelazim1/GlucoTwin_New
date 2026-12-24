"""Run Phase 4 hard-example mining and aggregate the validation benchmark."""
from __future__ import annotations

import argparse
import json
import math

import pandas as pd
import torch

import run_experiment as base
from common import OUTPUTS, ROOT, build_windows, read_json, sha256, write_json
from hard_example_mining import MiningObjective, development_scores
from phase3_reporting import reference_identity
from run_phase3 import CALIBRATION, SEEDS, TABLES, checked_calibration, context as phase3_context, windows
from transition_loss import A1_MULTIPLIERS
from transition_metrics import diagnostic_rows

PHASE4_CONFIG = ROOT / "phase4_config.json"
PHASE3_COMMIT = "5a2a992771962974b721c487ab7e62ebe6d9b7d9"
WORK = OUTPUTS / "phase4"
RESULTS = ROOT / "phase4"
INITIAL_SCORES = WORK / "a0_development_scores.pt"
HISTORICAL = ("A0", "A1", "T4")


def context():
    original, phase3, provenance = phase3_context()
    calibration = checked_calibration(provenance)
    identity = reference_identity(provenance)
    previous = read_json(ROOT / "phase3/provenance.json")
    if any(previous.get(key) != value for key, value in identity.items()):
        raise ValueError("Phase 3 references do not match earlier benchmark provenance")
    if set(phase3["experiments"]["T4"]["interval_scales_mg_dl"]) != {"15", "30", "60"}:
        raise ValueError("T4 settings no longer match the expected intervals")
    configuration = read_json(PHASE4_CONFIG)
    return original, phase3, calibration, configuration, {
        **identity, "phase3_base_commit": PHASE3_COMMIT,
        "phase4_config_sha256": sha256(PHASE4_CONFIG),
        "phase3_metrics_sha256": sha256(ROOT / "phase3/metrics.csv"),
        "phase3_diagnostic_sha256": sha256(ROOT / "phase3/diagnostic_by_seed.csv"),
    }


def historical_rows(name):
    frame = pd.read_csv(ROOT / "phase3" / f"{name}.csv")
    return frame[frame.experiment.isin(HISTORICAL)].copy()


def configure_torch(original):
    torch.set_num_threads(original["threads"])
    if original["compile_rk4"]:
        base.optimize.advance = torch.compile(base.optimize.advance, dynamic=True)


def load_initial_scores(provenance):
    cached = torch.load(INITIAL_SCORES, map_location="cpu", weights_only=True)
    scores = cached["scores"]
    if (cached["identity"] != provenance or scores.shape != (provenance["development_windows"],)
            or not torch.isfinite(scores).all() or (scores < 0).any()):
        raise ValueError("A0 development difficulty cache is incompatible")
    return scores


def prepare():
    original, _, _, _, provenance = context()
    if INITIAL_SCORES.exists():
        load_initial_scores(provenance)
        return
    data, development = windows(original["window_stride_steps"], provenance, development=True)
    configure_torch(original)
    scores = development_scores(data.final.model, development, original["batch_size"])
    WORK.mkdir(parents=True, exist_ok=True)
    base.save_checkpoint({"identity": provenance, "scores": scores}, INITIAL_SCORES)
    print(f"Cached frozen A0 difficulty for {len(scores):,} development windows.", flush=True)


def run_path(name, seed):
    return WORK / f"{name}_seed{seed}.json"


def run_identity(name, seed, control, provenance):
    return {**provenance, "experiment": name, "seed": seed, "control": control.experiment,
            "reference_epochs": int(control.actual_epochs), "reference_updates": int(control.optimizer_updates)}


def train_seed(seed, family):
    original, phase3, calibration, config, provenance = context()
    scores = load_initial_scores(provenance)
    a0_scores_sha256 = sha256(INITIAL_SCORES)
    controls = historical_rows("training_runs").query("seed == @seed").set_index("experiment", drop=False)
    data, development = windows(original["window_stride_steps"], provenance, development=True)
    validation = build_windows(data.frame, "validation", stride=original["window_stride_steps"])
    if len(validation.dataset) != provenance["validation_windows"]:
        raise ValueError("Validation window counts differ from the controls")
    configure_torch(original)
    for name, settings in config["experiments"].items():
        if family != "all" and settings["control"] != family:
            continue
        control = controls.loc[settings["control"]]
        identity = run_identity(name, seed, control, provenance)
        path = run_path(name, seed)
        if path.exists():
            saved = read_json(path)
            if saved["signature"] != identity or saved["a0_scores_sha256"] != a0_scores_sha256:
                raise ValueError(f"Incompatible cached evaluation for {name} seed {seed}")
            continue
        use_shape = settings["control"] == "T4"
        shape = phase3["experiments"]["T4"] if use_shape else None
        coefficient = calibration["coefficients"]["T4"] if use_shape else None
        mining = MiningObjective(
            development, scores, settings, config, original["batch_size"], shape, coefficient,
            provenance={**identity, "a0_scores_sha256": a0_scores_sha256},
        )
        model, history, summary = base.train_one(
            name, A1_MULTIPLIERS, seed, data, development, validation,
            checkpoint_dir=WORK / "checkpoints", fixed_epochs=int(control.actual_epochs), mining=mining,
        )
        expected_updates = int(control.actual_epochs) * math.ceil(len(development.dataset) / original["batch_size"])
        last = torch.load(WORK / "checkpoints" / f"{name}_seed{seed}_last.pt", map_location="cpu", weights_only=True)
        steps = {int(state["step"].item()) for state in last["optimizer"]["state"].values()}
        if steps != {expected_updates} or summary["optimizer_updates"] != int(control.optimizer_updates) or mining.epochs != summary["actual_epochs"]:
            raise AssertionError("Mining training updates did not match the control")
        diagnostics = []

        def observe(scenario, prediction, target):
            diagnostics.extend(diagnostic_rows(scenario, prediction, target, validation, phase3["evaluation"]))

        tables = base.evaluate_model(name, seed, model, validation, prediction_dir=None, observe=observe)
        payload = {
            "signature": identity, "a0_scores_sha256": a0_scores_sha256,
            "run": {**summary, "source": "phase4", "reference": settings["control"], "shape_coefficient": coefficient},
            "diagnostics": diagnostics,
            "mining_epochs": [{"epoch": row["epoch"], **row["mining_audit"]} for row in history],
            "persistence": mining.persistence(),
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
    action.add_argument("--prepare", action="store_true")
    action.add_argument("--train-seed", type=int, choices=SEEDS)
    action.add_argument("--report", action="store_true")
    parser.add_argument("--family", choices=("all", "A1", "T4"), default="all")
    args = parser.parse_args()
    if args.prepare:
        prepare()
    elif args.train_seed is not None:
        train_seed(args.train_seed, args.family)
    else:
        from phase4_reporting import generate_report
        generate_report()


if __name__ == "__main__":
    main()
