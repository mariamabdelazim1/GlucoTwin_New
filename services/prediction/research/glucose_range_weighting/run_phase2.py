"""Run and report Phase 2 development-only balanced batch experiments."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
import torch

from balanced_sampling import BalancedBatchSampler
from common import (
    CONFIG_PATH, HORIZON_INDEX, OUTPUTS, RANGES, ROOT,
    build_windows, load_research_data, range_masks, read_json, sha256, write_json,
)
from run_experiment import evaluate_model, train_one
import optimize

SEEDS = (42, 123, 2026)
EXPERIMENTS = ("A0", "A1", "W1", "S1", "S2", "W1+S1", "W1+S2")
SAMPLING = {
    "S1": ("A1", (15, 70, 15)),
    "S2": ("A1", (20, 60, 20)),
    "W1+S1": ("W1", (15, 70, 15)),
    "W1+S2": ("W1", (20, 60, 20)),
}
WORK = OUTPUTS / "phase2"
RESULTS = ROOT / "phase2"
TABLES = ("metrics", "event_detection_metrics", "per_patient_metrics", "per_patient_event_detection")
REUSED = {("A0", 42), ("W1", 42), *(("A1", seed) for seed in SEEDS)}


def run_path(name: str, seed: int) -> Path:
    return WORK / f"{name}_seed{seed}.json"


def phase1_provenance(config: dict) -> dict:
    results = read_json(ROOT / "results_summary.json")
    compatibility = read_json(ROOT / "dataset_compatibility.json")
    if (results["status"] != "complete"
            or results["checkpoint_sha256_after"] != config["checkpoint_sha256"]
            or compatibility["actual_dataset_sha256"] != config["authorized_exploratory_dataset_sha256"]
            or results["testing_rows_loaded"] or compatibility["testing_rows_loaded"]):
        raise ValueError("Phase 1 results have incompatible provenance")
    return {
        "phase1_base_commit": "9e2cb645c12ff343008007e6ca6b6b1e97faa49c",
        "config_sha256": sha256(CONFIG_PATH),
        "checkpoint_sha256": results["checkpoint_sha256_after"],
        "dataset_sha256": compatibility["actual_dataset_sha256"],
        "development_windows": results["development_windows"],
        "validation_windows": results["validation_windows"],
        "testing_rows_loaded": False,
    }


def reuse_runs(provenance: dict) -> pd.DataFrame:
    runs = pd.read_csv(ROOT / "training_runs.csv")
    rows = runs[[key in REUSED for key in zip(runs.experiment, runs.seed)]].copy()
    trained = rows[rows.experiment != "A0"]
    if (set(zip(rows.experiment, rows.seed)) != REUSED
            or not trained.source_checkpoint_sha256.eq(provenance["checkpoint_sha256"]).all()
            or not trained.training_windows.eq(provenance["development_windows"]).all()
            or not trained.selection_windows.eq(provenance["validation_windows"]).all()):
        raise ValueError("Saved control runs are incompatible with Phase 2")
    return rows


def signature(name: str, seed: int, reference_epochs: int | None, provenance: dict) -> dict:
    return {
        **provenance, "experiment": name, "seed": seed, "reference_epochs": reference_epochs,
        "sampling": list(SAMPLING[name][1]) if name in SAMPLING else None,
        "sampler_version": 1,
    }


def train_seed(seed: int) -> None:
    config = read_json(CONFIG_PATH)
    provenance = phase1_provenance(config)
    previous = reuse_runs(provenance)
    previous = previous[previous.seed.eq(seed)].set_index("experiment")
    data = load_research_data()
    development = build_windows(data.frame, "development", stride=config["window_stride_steps"])
    validation = build_windows(data.frame, "validation", stride=config["window_stride_steps"])
    if len(development.dataset) != provenance["development_windows"] or len(validation.dataset) != provenance["validation_windows"]:
        raise ValueError("Phase 2 windows differ in size from Phase 1")
    torch.set_num_threads(config["threads"])
    if config["compile_rk4"]:
        optimize.advance = torch.compile(optimize.advance, dynamic=True)
    WORK.mkdir(parents=True, exist_ok=True)
    reference_epochs = previous.actual_epochs.astype(int).to_dict()
    plan = (("W1",) if seed != 42 else ()) + tuple(SAMPLING)
    for name in plan:
        reference = SAMPLING[name][0] if name in SAMPLING else "W1"
        quota = SAMPLING[name][1] if name in SAMPLING else None
        budget = reference_epochs[reference] if quota else None
        identity = signature(name, seed, budget, provenance)
        path = run_path(name, seed)
        if path.exists():
            saved = read_json(path)
            if saved["signature"] != identity:
                raise ValueError(f"Saved evaluation identity mismatch for {name} seed {seed}")
            reference_epochs[name] = saved["run"]["actual_epochs"]
            continue

        sampler = BalancedBatchSampler(development, config["batch_size"], quota, seed) if quota else None
        model, _, summary = train_one(
            name, config["experiments"][reference], seed, data, development, validation,
            checkpoint_dir=WORK / "checkpoints", batch_sampler=sampler, fixed_epochs=budget,
        )
        reference_epochs[name] = summary["actual_epochs"]
        if budget is not None and summary["actual_epochs"] != budget:
            raise AssertionError("Sampled training did not match the control budget")
        checkpoint_path = WORK / "checkpoints" / f"{name}_seed{seed}_last.pt"
        last = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
        steps = {int(optimizer_state["step"].item()) for optimizer_state in last["optimizer"]["state"].values()}
        if steps != {summary["optimizer_updates"]}:
            raise AssertionError("Checkpoint optimizer step counts differ from the expected budget")
        draws = sampling_counts(development, sampler, summary["actual_epochs"])
        tables = evaluate_model(name, seed, model, validation, prediction_dir=None)
        payload = {
            "signature": identity,
            "run": {**summary, "reference": reference if quota else None, "source": "phase2"},
            "draws": draws,
            "tables": {key: json.loads(frame.to_json(orient="records", double_precision=15))
                       for key, frame in zip(TABLES, tables)},
        }
        temp = path.with_suffix(".tmp")
        write_json(temp, payload)
        temp.replace(path)
        print(f"{name} seed {seed} complete ({summary['optimizer_updates']} updates)", flush=True)


def sampling_counts(development, sampler, epochs: int) -> dict:
    if sampler is None:
        masks = range_masks(development.dataset.tensors[2][:, HORIZON_INDEX[60]])
        return {name: int(mask.sum()) * epochs for name, mask in masks.items()}
    totals = dict.fromkeys(RANGES, 0)
    for epoch in range(1, epochs + 1):
        sampler.set_epoch(epoch)
        for _ in sampler:
            pass
        for name, observed in zip(RANGES, sampler.epoch_counts):
            totals[name] += int(observed)
    return totals


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--train-seed", type=int, choices=SEEDS)
    action.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.report:
        from phase2_reporting import generate_report
        generate_report()
    else:
        train_seed(args.train_seed)


if __name__ == "__main__":
    main()
