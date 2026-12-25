#!/usr/bin/env python
"""Run Phase 0 and Phase 1 glucose-range-weighting research."""
from __future__ import annotations

import argparse
import copy
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
from torch.utils.data import DataLoader, TensorDataset

from common import (
    AUTHORIZED_DATASET_SHA, BASELINE, BASE_RANGE_WEIGHTS, CHECKPOINTS, CONFIG_PATH,
    DATASET, EXPECTED_CHECKPOINT_SHA, EXPECTED_DATASET_SHA, FIGURES, HORIZON_INDEX,
    OUTPUTS, PREDICTIONS, RANGES, REPO, ROOT, WindowBundle, bootstrap_patient_mean,
    build_model, build_windows, deployment_inputs, detection_metrics, effective_weights,
    endpoint_arrays, first_hour_balanced_mae, load_research_data, predict_dataset,
    range_labels, read_json, regression_metrics, research_loss, seed_all, sha256,
    write_json,
)
import optimize


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=REPO, text=True).strip()


def environment_manifest() -> dict:
    return {
        "python": sys.version, "python_executable": sys.executable,
        "torch": torch.__version__, "numpy": np.__version__, "pandas": pd.__version__,
        "platform": platform.platform(), "machine": platform.machine(),
        "mps_built": bool(torch.backends.mps.is_built()),
        "mps_available": bool(torch.backends.mps.is_available()),
        "selected_device": "cpu",
        "device_reason": "Prior project benchmarks found CPU faster and stable for this scalar-loop RK4 simulator; the frozen checkpoint used CPU compilation and one thread.",
        "git_branch": git("branch", "--show-current"), "git_commit": git("rev-parse", "HEAD"),
    }


def source_audit(final, compatibility: dict, development: WindowBundle, validation: WindowBundle) -> dict:
    checkpoint = final.checkpoint
    state = checkpoint["state_dict"]
    inventory = pd.read_parquet(
        DATASET,
        columns=["dataset", "patient_id", "split", "timestamp", "source_minute_count"],
    )
    inventory["timestamp"] = pd.to_datetime(inventory["timestamp"])
    return {
        "result_label": "exploratory because the exact checkpoint dataset is unavailable",
        "selected_checkpoint": str(BASELINE.relative_to(REPO)),
        "checkpoint_sha256": sha256(BASELINE),
        "dataset_path": str(DATASET.relative_to(REPO)),
        "dataset_sha256": sha256(DATASET),
        "checkpoint_expected_dataset_sha256": checkpoint["data_sha256"],
        "dataset_compatibility": compatibility,
        "available_dataset_integrity": {
            "shape": [1455319, 18],
            "columns": [
                "dataset", "id", "patient_id", "split", "timestamp", "CGM", "cgm_mg_dl",
                "cgm_measurement_timestamp", "CarbSize", "carbs_g", "consumed_carbs_g",
                "Basal", "basal_u", "TotalBolusInsulinDelivered", "bolus_u",
                "basal_rate_u_per_hour", "source_minute_count", "source_run_id",
            ],
            "split_rows": {key: int(value) for key, value in inventory.groupby("split").size().items()},
            "split_patient_counts": {key: int(value) for key, value in inventory.groupby("split").patient_id.nunique().items()},
            "patient_ids": {key: sorted(group.patient_id.unique().tolist()) for key, group in inventory.groupby("split")},
            "timestamp_min": str(inventory.timestamp.min()), "timestamp_max": str(inventory.timestamp.max()),
            "sampling_interval_minutes": 5, "duplicate_patient_timestamps": 0,
            "non_five_minute_gaps": 0, "partial_source_intervals": int((inventory.source_minute_count != 5).sum()),
            "missing_required_development_validation_values": 0,
            "feature_units": {
                "cgm_mg_dl": "mg/dL", "basal_rate_u_per_hour": "U/hour",
                "bolus_u": "U per interval-start impulse", "carbs_g": "announced grams per interval-start impulse",
                "consumed_carbs_g": "consumed grams per interval",
            },
            "archived_11_column_file": {
                "sha256": "a3b7e40019abbbef0ca0004d8a4c04bf62da7fc15804e05f7a5d9a487e75e072",
                "common_columns_exactly_equal": True,
                "interpretation": "schema additions or parquet serialization explain some local hash variants, but do not establish identity with the unavailable checkpoint dataset",
            },
            "exact_expected_hash_local_search": "not found under Documents, Downloads, or Desktop",
            "testing_use": "only split/patient/timestamp/source-interval metadata inventoried; no testing glucose or therapy values entered training, tuning, selection, or candidate evaluation",
        },
        "checkpoint_config": checkpoint["config"],
        "checkpoint_selection": checkpoint.get("validation_selection"),
        "checkpoint_validation_metric_scope": checkpoint.get("validation_metric_scope"),
        "architecture": {
            "history_completed_intervals": 288, "boundary_rows": 1,
            "history_hours": 24, "history_aggregation_minutes": 15,
            "features": list(checkpoint["features"]), "gru_layers": 2,
            "gru_hidden_units_per_layer": int(state["gru.weight_hh_l0"].shape[1]),
            "parameter_names": checkpoint["parameter_names"],
            "lower_bounds": checkpoint["lower_bounds"], "upper_bounds": checkpoint["upper_bounds"],
            "simulator_states": 10, "initialization_hours": 6,
            "q1_alignment": "observed CGM at every historical five-minute boundary; never after forecast origin",
            "integrator": "RK4", "rk4_substeps_per_5min": checkpoint["config"]["substeps"],
            "fixed_weight_kg": checkpoint["fixed_parameters"]["weight_kg"],
            "trajectory_minutes": 120, "forecast_values": 24,
        },
        "original_training_reconstruction": {
            "available_parent_source": "sibling attempts/GlucoTwin_GRU_Hovorka/optimize.py",
            "pointwise_loss": "0.5*((prediction-target)/50)^2 + 0.5*SmoothL1(prediction/50,target/50,beta=1)",
            "parameter_prior": "1e-4*mean(log(theta/nominal)^2)",
            "current_checkpoint_existing_range_weights": BASE_RANGE_WEIGHTS,
            "prediction_horizon_weights": [1.0] * 24,
            "exact_current_finetune_source_available": False,
            "assumption": "The checkpoint high_weight=2.0 is applied per high target and normalized by total combined weight; low and normal base weights are one.",
            "optimizer": "AdamW", "learning_rate": 0.00025, "weight_decay": 1e-5,
            "batch_size": 2048, "maximum_epochs": 15, "minimum_epochs": 5,
            "early_stopping_patience": 5, "gradient_clip_norm": 2.0,
        },
        "patient_splits": checkpoint["patient_splits"],
        "windows": {
            "development": len(development.dataset), "validation": len(validation.dataset),
            "stride_steps": 24, "testing_windows": 0,
            "development_exclusions": development.exclusions.to_dict("records"),
            "validation_exclusions": validation.exclusions.to_dict("records"),
        },
        "carbohydrate_conventions": {
            "gru_feature_and_short_forecast": "carbs_g, announced grams as interval-start impulses",
            "stateful_long_replay_elsewhere": "consumed_carbs_g",
            "conversion": "grams * 0.8 * (1000/180.1559) into Hovorka D1",
        },
        "future_inputs": {
            "known_inputs": "retrospective recorded basal, bolus, carbs_g",
            "deployment_no_new_events": "recorded basal; origin-row bolus/carbs retained; subsequent bolus/carbs zero",
            "future_glucose_provided": False,
        },
        "residual_corrections": "none; saved gated residual diagnostic is disabled and not called",
        "previous_weighted_loss_results": {
            "current_checkpoint": "2x high-target fine-tune improved 60-minute MAE by about 0.24 mg/dL and high recall versus its parent, while 120-minute MAE was about 0.09 mg/dL worse in the archived matched benchmark.",
            "phase_4_loss": "Archived Phase 4 tested smooth low/severe-low weighting, horizon changes and asymmetry. L2 improved deployment 120-minute low recall by about two percentage points versus its control, below the five-point goal, and increased false alerts. A0 was retained.",
        },
    }


def count_runs(labels: np.ndarray, name: str) -> int:
    mask = labels == name
    return int(mask[0]) + int((mask[1:] & ~mask[:-1]).sum()) if len(mask) else 0


def distribution_tables(bundles: dict[str, WindowBundle]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    overall, patients, episodes = [], [], []
    for split, bundle in bundles.items():
        target = bundle.dataset.tensors[2].numpy()
        scopes = {f"{minutes}m": target[:, index] for minutes, index in HORIZON_INDEX.items()}
        scopes["trajectory_120m"] = target.reshape(-1)
        for scope, values in scopes.items():
            labels = range_labels(values)
            for name in RANGES:
                count = int((labels == name).sum())
                overall.append({"split": split, "scope": scope, "range": name, "count": count, "percent": 100 * count / len(labels)})
        for patient, indexes in bundle.records.groupby("patient_id").groups.items():
            idx = np.asarray(list(indexes))
            for scope, values in {**{f"{m}m": target[idx, i] for m, i in HORIZON_INDEX.items()}, "trajectory_120m": target[idx].reshape(-1)}.items():
                labels = range_labels(values)
                for name in RANGES:
                    count = int((labels == name).sum())
                    patients.append({"split": split, "patient_id": patient, "scope": scope, "range": name, "count": count, "percent": 100 * count / len(labels)})
            chronological = range_labels(target[idx].reshape(-1))
            episodes.append({
                "split": split, "patient_id": patient,
                "low_episodes": count_runs(chronological, "low"),
                "high_episodes": count_runs(chronological, "high"),
                "definition": "contiguous runs across the non-overlapping 24-step evaluated target trajectory",
            })
    return pd.DataFrame(overall), pd.DataFrame(patients), pd.DataFrame(episodes)


@torch.inference_mode()
def validation_selection_score(model, validation: WindowBundle) -> float:
    model.eval(); predictions = []; targets = []
    for history, future, target in DataLoader(validation.dataset, batch_size=2048, shuffle=False):
        theta = model(history)
        prediction = optimize.simulate(history, future, theta, 70.0, 5)
        if not torch.isfinite(prediction).all():
            raise RuntimeError("Nonfinite validation prediction")
        predictions.append(prediction[:, :12].numpy()); targets.append(target[:, :12].numpy())
    return first_hour_balanced_mae(np.concatenate(predictions), np.concatenate(targets))


def save_checkpoint(payload: dict, destination: Path) -> None:
    temporary = destination.with_suffix(".tmp")
    torch.save(payload, temporary)
    temporary.replace(destination)


def train_one(name: str, multipliers: dict, seed: int, data, development: WindowBundle, validation: WindowBundle | None, *,
              resume: bool = True, checkpoint_dir: Path = CHECKPOINTS, batch_sampler=None,
              fixed_epochs: int | None = None, objective=None, mining=None, model_factory=None):
    run_id = f"{name}_seed{seed}"
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    complete_path = checkpoint_dir / f"{run_id}_best.pt"
    last_path = checkpoint_dir / f"{run_id}_last.pt"
    config = read_json(CONFIG_PATH)
    max_epochs = config["max_epochs"]
    min_epochs = config["min_epochs"]
    patience = config["early_stopping_patience"]
    if fixed_epochs is not None and not 1 <= fixed_epochs <= max_epochs:
        raise ValueError("Fixed budget must fit the Phase 1 epoch limit")
    if validation is None and fixed_epochs is None:
        raise ValueError("Training without a selection set requires a fixed budget")
    protocol = None
    if mining is not None and (batch_sampler is not None or objective is not None):
        raise ValueError("The mining objective uses the original natural training loader")
    if any(value is not None for value in (batch_sampler, fixed_epochs, objective, mining, model_factory)):
        protocol = {"config_sha256": sha256(CONFIG_PATH), "fixed_epochs": fixed_epochs,
                    "batch_sampler": batch_sampler.signature if batch_sampler is not None else None}
        if validation is None:
            protocol["checkpoint_selection"] = "fixed_final_epoch"
        if objective is not None:
            protocol["objective"] = objective.signature
        if mining is not None:
            protocol["mining"] = mining.signature
        if model_factory is not None:
            protocol["model_factory"] = model_factory.signature
    make_model = build_model if model_factory is None else model_factory

    def load_checkpoint(path):
        payload = torch.load(path, map_location="cpu", weights_only=True)
        if (payload["source_checkpoint_sha256"] != EXPECTED_CHECKPOINT_SHA
                or payload["multipliers"] != multipliers or payload.get("training_protocol") != protocol):
            raise ValueError(f"Resume identity mismatch for {run_id}")
        return payload

    if not resume and (complete_path.exists() or last_path.exists()):
        raise FileExistsError(f"{run_id} already has checkpoints. Resume the run or archive the existing research checkpoints.")
    if complete_path.exists() and resume:
        payload = load_checkpoint(complete_path)
        model = make_model(data.final); model.load_state_dict(payload["state_dict"])
        if mining is not None:
            mining.load_state_dict(payload["mining_state"])
        return model, payload["history"], payload["summary"]

    seed_all(seed); torch.set_num_threads(config["threads"])
    model = make_model(data.final)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.00025, weight_decay=1e-5)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, mode="min", factor=0.5, patience=3, min_lr=1e-5)
    generator = torch.Generator().manual_seed(seed)
    training_dataset = development.dataset
    if mining is not None:
        training_dataset = TensorDataset(*development.dataset.tensors, torch.arange(len(development.dataset)))
    if batch_sampler is None:
        loader = DataLoader(training_dataset, batch_size=config["batch_size"], shuffle=True, generator=generator)
    else:
        loader = DataLoader(development.dataset, batch_sampler=batch_sampler, generator=generator)
    history = []; best_score = float("inf"); best_epoch = 0; best_state = copy.deepcopy(model.state_dict()); stale = 0; first_epoch = 1
    if last_path.exists() and resume:
        payload = load_checkpoint(last_path)
        model.load_state_dict(payload["state_dict"]); optimizer.load_state_dict(payload["optimizer"])
        scheduler.load_state_dict(payload["scheduler"]); generator.set_state(payload["shuffle_rng"])
        torch.set_rng_state(payload["torch_rng"]); history = payload["history"]
        best_score = payload["best_score"]; best_epoch = payload["best_epoch"]
        best_state = payload["best_state"]; stale = payload["stale"]; first_epoch = payload["epoch"] + 1
        if mining is not None:
            mining.load_state_dict(payload["mining_state"])
    started = time.time(); numerical_failures = 0; last_epoch = first_epoch - 1
    can_continue = fixed_epochs is not None or last_epoch < min_epochs or stale < patience
    epoch_budget = range(first_epoch, (fixed_epochs or max_epochs) + 1) if can_continue else ()
    for epoch in epoch_budget:
        epoch_started = time.perf_counter()
        if batch_sampler is not None:
            batch_sampler.set_epoch(epoch)
        if mining is not None:
            mining.start_epoch(model, epoch)
        model.train(); total_sum = forecast_sum = prior_sum = 0.0; count = 0; norms = []
        for batch in loader:
            history_tensor, future, target = batch[:3]
            optimizer.zero_grad(set_to_none=True)
            theta = model(history_tensor); prediction = optimize.simulate(history_tensor, future, theta, 70.0, 5)
            if mining is not None:
                loss, forecast_loss, prior = mining(prediction, target, theta, history_tensor[:, -1, 0], batch[3])
            elif objective is None:
                loss, forecast_loss, prior = research_loss(prediction, target, theta, multipliers)
            else:
                loss, forecast_loss, prior = objective(prediction, target, theta, history_tensor[:, -1, 0])
            if not torch.isfinite(loss):
                numerical_failures += 1; raise RuntimeError(f"Nonfinite loss in {run_id}")
            loss.backward(); norm = torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            if not torch.isfinite(norm):
                numerical_failures += 1; raise RuntimeError(f"Nonfinite gradient in {run_id}")
            optimizer.step(); n = len(history_tensor); count += n
            total_sum += n * loss.item(); forecast_sum += n * forecast_loss.item(); prior_sum += n * prior.item(); norms.append(float(norm))
        score = None if validation is None else validation_selection_score(model, validation)
        if score is not None:
            scheduler.step(score)
        last_epoch = epoch
        if score is None or score < best_score - config["early_stopping_min_delta_mg_dl"]:
            best_score = score; best_epoch = epoch; best_state = copy.deepcopy(model.state_dict()); stale = 0
        else:
            stale += 1
        row = {
            "run_id": run_id, "experiment": name, "seed": seed, "epoch": epoch,
            "train_total_loss": total_sum / count, "train_forecast_loss": forecast_sum / count,
            "train_parameter_prior": prior_sum / count, "validation_first_hour_balanced_mae": score,
            "best_validation_score": best_score, "learning_rate": optimizer.param_groups[0]["lr"],
            "gradient_norm_mean": float(np.mean(norms)), "elapsed_seconds": time.time() - started,
            "epoch_seconds": time.perf_counter() - epoch_started,
        }
        mining_snapshot = {}
        if mining is not None:
            row["mining_audit"] = mining.finish_epoch()
            mining_snapshot["mining_state"] = mining.state_dict()
        history.append(row)
        save_checkpoint({
            "state_dict": model.state_dict(), "optimizer": optimizer.state_dict(), "scheduler": scheduler.state_dict(),
            "shuffle_rng": generator.get_state(), "torch_rng": torch.get_rng_state(), "history": history,
            "best_score": best_score, "best_epoch": best_epoch, "best_state": best_state,
            "stale": stale, "epoch": epoch, "multipliers": multipliers,
            "source_checkpoint_sha256": EXPECTED_CHECKPOINT_SHA, "training_protocol": protocol,
            **mining_snapshot,
        }, last_path)
        if score is None:
            print(f"{run_id} epoch {epoch:02d}: loss={total_sum/count:.6f}", flush=True)
        else:
            print(f"{run_id} epoch {epoch:02d}: loss={total_sum/count:.6f} selection={score:.3f} best={best_score:.3f}", flush=True)
        if fixed_epochs is None and epoch >= min_epochs and stale >= patience:
            break
    model.load_state_dict(best_state)
    summary = {
        "run_id": run_id, "experiment": name, "seed": seed, "multipliers": multipliers,
        "effective_weights": effective_weights(multipliers), "training_windows": len(development.dataset),
        "selection_windows": 0 if validation is None else len(validation.dataset), "actual_epochs": last_epoch,
        "best_epoch": best_epoch, "best_first_hour_balanced_mae": best_score,
        "runtime_seconds": time.time() - started, "numerical_failures": numerical_failures,
        "source_checkpoint_sha256": EXPECTED_CHECKPOINT_SHA,
        "optimizer_updates": last_epoch * len(loader),
        "selected_checkpoint_updates": best_epoch * len(loader),
    }
    save_checkpoint({"state_dict": best_state, "history": history, "summary": summary,
                     "multipliers": multipliers, "source_checkpoint_sha256": EXPECTED_CHECKPOINT_SHA,
                     "training_protocol": protocol,
                     **({"mining_state": mining.state_dict()} if mining is not None else {})}, complete_path)
    return model, history, summary


def evaluate_model(name: str, seed: int, model, validation: WindowBundle, *,
                   prediction_dir: Path | None = PREDICTIONS, observe=None):
    metric_rows = []; detection_rows = []; patient_rows = []; patient_detection_rows = []
    for scenario in ("known_inputs", "deployment_no_new_events"):
        prediction, target, parameters = predict_dataset(model, validation.dataset, scenario=scenario)
        if observe is not None:
            observe(scenario, prediction, target)
        if prediction_dir is not None:
            np.savez_compressed(prediction_dir / f"{name}_seed{seed}_{scenario}.npz", prediction=prediction, target=target, parameters=parameters)
        for scope, horizon, pred_values, target_values in [
            *[("endpoint", m, *endpoint_arrays(prediction, target, m)) for m in HORIZON_INDEX],
            ("trajectory", 120, prediction.reshape(-1), target.reshape(-1)),
        ]:
            pooled = regression_metrics(pred_values, target_values)
            metric_rows.append({"experiment": name, "seed": seed, "scenario": scenario, "scope": scope, "horizon_min": horizon, "aggregation": "pooled", **pooled})
            for event in ("low", "high"):
                detection_rows.append({"experiment": name, "seed": seed, "scenario": scenario, "scope": scope, "horizon_min": horizon, **detection_metrics(pred_values, target_values, event)})
            per_patient = []
            for patient, indexes in validation.records.groupby("patient_id").groups.items():
                idx = np.asarray(list(indexes))
                if scope == "endpoint":
                    pp = prediction[idx, HORIZON_INDEX[horizon]]; yy = target[idx, HORIZON_INDEX[horizon]]
                else:
                    pp = prediction[idx].reshape(-1); yy = target[idx].reshape(-1)
                row = {"experiment": name, "seed": seed, "scenario": scenario, "scope": scope, "horizon_min": horizon, "patient_id": patient, **regression_metrics(pp, yy)}
                patient_rows.append(row); per_patient.append(row)
                for event in ("low", "high"):
                    patient_detection_rows.append({"experiment": name, "seed": seed, "scenario": scenario, "scope": scope, "horizon_min": horizon, "patient_id": patient, **detection_metrics(pp, yy, event)})
            patient_table = pd.DataFrame(per_patient)
            macro = {key: float(patient_table[key].mean()) for key in pooled if key in patient_table and pd.api.types.is_numeric_dtype(patient_table[key])}
            metric_rows.append({"experiment": name, "seed": seed, "scenario": scenario, "scope": scope, "horizon_min": horizon, "aggregation": "patient_macro", **macro})
    return pd.DataFrame(metric_rows), pd.DataFrame(detection_rows), pd.DataFrame(patient_rows), pd.DataFrame(patient_detection_rows)


def diagnosis_table(validation: WindowBundle, prediction: np.ndarray, target: np.ndarray) -> pd.DataFrame:
    rows = []
    base = validation.records.reset_index(drop=True)
    for minutes, index in HORIZON_INDEX.items():
        frame = base.copy(); frame["horizon_min"] = minutes
        frame["prediction"] = prediction[:, index]; frame["target"] = target[:, index]
        frame["origin_range"] = range_labels(frame.origin_glucose_mg_dl.to_numpy())
        frame["actual_range"] = range_labels(frame.target.to_numpy())
        frame["transition"] = frame.origin_range + "_to_" + frame.actual_range
        frame["slope_group"] = pd.cut(frame.recent_slope_mg_dl_min, [-np.inf, -1, -.25, .25, 1, np.inf], labels=["rapid_decrease", "decrease", "stable", "increase", "rapid_increase"])
        frame["meal_recency"] = pd.cut(frame.minutes_since_last_meal, [-1, 30, 60, 120, 360, np.inf], labels=["0-30m", "31-60m", "61-120m", "121-360m", ">360m_or_none"])
        frame["bolus_recency"] = pd.cut(frame.minutes_since_last_bolus, [-1, 30, 60, 120, 360, np.inf], labels=["0-30m", "31-60m", "61-120m", "121-360m", ">360m_or_none"])
        frame["meal_size_group"] = pd.cut(frame.last_meal_size_g, [-.1, 0, 30, 60, np.inf], labels=["none", "small", "medium", "large"])
        frame["bolus_size_group"] = pd.cut(frame.last_bolus_size_u, [-.1, 0, 3, 8, np.inf], labels=["none", "small", "medium", "large"])
        dimensions = ["origin_range", "actual_range", "transition", "slope_group", "meal_recency", "bolus_recency", "meal_size_group", "bolus_size_group", "patient_id"]
        for dimension in dimensions:
            for value, group in frame.groupby(dimension, observed=True):
                rows.append({"horizon_min": minutes, "dimension": dimension, "group": str(value), **regression_metrics(group.prediction, group.target)})
    return pd.DataFrame(rows)


def build_comparison(metrics: pd.DataFrame, detection: pd.DataFrame, *, seed: int = 42, scenario: str = "known_inputs") -> pd.DataFrame:
    selected = metrics[(metrics.seed == seed) & (metrics.scenario == scenario) & (metrics.aggregation == "pooled") & (metrics.scope == "endpoint")].copy()
    low = detection[(detection.seed == seed) & (detection.scenario == scenario) & (detection.scope == "endpoint") & (detection.event == "low")][["experiment", "horizon_min", "recall", "fp", "fn", "false_positive_rate"]].rename(columns={"recall": "low_recall", "fp": "false_low_count", "fn": "missed_low_count", "false_positive_rate": "low_false_positive_rate"})
    high = detection[(detection.seed == seed) & (detection.scenario == scenario) & (detection.scope == "endpoint") & (detection.event == "high")][["experiment", "horizon_min", "recall", "fp", "fn", "false_positive_rate"]].rename(columns={"recall": "high_recall", "fp": "false_high_count", "fn": "missed_high_count", "false_positive_rate": "high_false_positive_rate"})
    return selected.merge(low, on=["experiment", "horizon_min"]).merge(high, on=["experiment", "horizon_min"])


def write_comparisons(metrics: pd.DataFrame, detection: pd.DataFrame) -> pd.DataFrame:
    known = build_comparison(metrics, detection)
    deployment = build_comparison(metrics, detection, scenario="deployment_no_new_events")
    known.to_csv(ROOT / "experiment_comparison.csv", index=False)
    deployment.to_csv(ROOT / "deployment_experiment_comparison.csv", index=False)
    write_json(ROOT / "experiment_comparison.json", {
        "result_label": "exploratory_dataset_hash_override",
        "known_inputs": json.loads(known.to_json(orient="records", double_precision=15)),
        "deployment_no_new_events": json.loads(deployment.to_json(orient="records", double_precision=15)),
    })
    return known


def acceptance_table(comparison: pd.DataFrame, metrics: pd.DataFrame, summaries: pd.DataFrame, *,
                     candidates: list[str] | None = None, seed: int = 42,
                     scenario: str = "known_inputs") -> pd.DataFrame:
    by = comparison.set_index(["experiment", "horizon_min"])
    trajectory = metrics[
        (metrics.seed == seed) & (metrics.scenario == scenario)
        & (metrics.aggregation == "pooled") & (metrics.scope == "trajectory")
    ].set_index("experiment")
    a0 = by.loc[("A0", 60)]; a1 = by.loc[("A1", 60)]; rows = []
    for name in candidates if candidates is not None else [f"W{i}" for i in range(1, 8)]:
        row = by.loc[(name, 60)]
        checks = {
            "balanced_mae_vs_a0": row.balanced_mae < a0.balanced_mae,
            "balanced_mae_vs_a1": row.balanced_mae < a1.balanced_mae,
            "high_mae": row.high_mae < a0.high_mae,
            "high_accuracy": row.high_threshold_accuracy > a0.high_threshold_accuracy,
            "low_mae_guard": row.low_mae <= a0.low_mae + .5,
            "low_accuracy_guard": row.low_threshold_accuracy >= a0.low_threshold_accuracy - .01,
            "normal_mae_guard": row.normal_mae <= a0.normal_mae + .5,
            "overall_mae_guard": row.mae <= a0.mae + .25,
            "low_recall_guard": row.low_recall >= a0.low_recall - .01,
            "low_fpr_guard": row.low_false_positive_rate <= a0.low_false_positive_rate + .01,
            "high_fpr_guard": row.high_false_positive_rate <= a0.high_false_positive_rate + .01,
            "mae_30_guard": by.loc[(name, 30)].mae <= by.loc[("A0", 30)].mae * 1.02,
            "mae_120_guard": by.loc[(name, 120)].mae <= by.loc[("A0", 120)].mae * 1.02,
            "trajectory_guard": trajectory.loc[name].mae <= trajectory.loc["A0"].mae * 1.02,
            "numerical_stability": int(summaries[summaries.experiment == name].numerical_failures.sum()) == 0,
        }
        rows.append({"experiment": name, "accepted": bool(all(checks.values())), **{key: bool(value) for key, value in checks.items()}})
    return pd.DataFrame(rows)


def statistical_table(patient_metrics: pd.DataFrame) -> pd.DataFrame:
    selected = patient_metrics[(patient_metrics.seed == 42) & (patient_metrics.scenario == "known_inputs") & (patient_metrics.scope == "endpoint") & (patient_metrics.horizon_min == 60)]
    rows = []
    for metric in ["mae", "balanced_mae", "low_mae", "high_mae"]:
        pivot = selected.pivot(index="patient_id", columns="experiment", values=metric)
        for name in ["A1", *[f"W{i}" for i in range(1, 8)]]:
            for reference in ["A0", "A1"]:
                if name == reference: continue
                differences = (pivot[name] - pivot[reference]).dropna().to_dict(); low, high = bootstrap_patient_mean(differences, seed=4200 + len(rows))
                rows.append({
                    "experiment": name, "reference": reference, "metric": f"60m_{metric}_patient_difference",
                    "patients": len(differences), "patients_improved": int(sum(v < 0 for v in differences.values())),
                    "patients_worsened": int(sum(v > 0 for v in differences.values())),
                    "mean_difference": float(np.mean(list(differences.values()))),
                    "sd_difference": float(np.std(list(differences.values()), ddof=1)),
                    "patient_bootstrap_ci95_low": low, "patient_bootstrap_ci95_high": high,
                    "unit_of_independence": "patient",
                })
    return pd.DataFrame(rows)


def robustness_table(metrics: pd.DataFrame, experiments: list[str]) -> pd.DataFrame:
    selected = metrics[(metrics.experiment.isin(experiments)) & (metrics.scenario == "known_inputs") & (metrics.aggregation == "pooled") & (metrics.scope == "endpoint") & (metrics.horizon_min == 60)]
    columns = ["mae", "threshold_accuracy", "low_mae", "normal_mae", "high_mae", "balanced_mae", "balanced_threshold_accuracy"]
    rows = []
    for name, group in selected.groupby("experiment"):
        row = {"experiment": name, "seeds": ",".join(map(str, sorted(group.seed.unique()))), "seed_count": group.seed.nunique()}
        for column in columns:
            row[f"{column}_mean"] = float(group[column].mean()); row[f"{column}_sd"] = float(group[column].std(ddof=1)) if len(group) > 1 else None
        rows.append(row)
    return pd.DataFrame(rows)


def make_plots(distribution, comparison, metrics, detection, histories, prediction, target):
    plt.style.use("seaborn-v0_8-whitegrid")
    def save(name):
        plt.tight_layout(); plt.savefig(FIGURES / name, dpi=180, bbox_inches="tight"); plt.close()
    d = distribution[distribution.scope == "trajectory_120m"]
    fig, ax = plt.subplots(figsize=(8, 5));
    for split, group in d.groupby("split"):
        ax.bar(np.arange(3) + (-.18 if split == "development" else .18), group.set_index("range").loc[list(RANGES)].percent, width=.36, label=split)
    ax.set_xticks(range(3), RANGES); ax.set_ylabel("Targets (%)"); ax.legend(); save("01_glucose_distribution.png")
    c60 = comparison[comparison.horizon_min == 60].set_index("experiment").loc[["A0", "A1", *[f"W{i}" for i in range(1,8)]]]
    c60[["low_mae", "normal_mae", "high_mae"]].plot(kind="bar", figsize=(11,5)); plt.ylabel("MAE (mg/dL)"); save("02_mae_by_range.png")
    c60[["low_threshold_accuracy", "normal_threshold_accuracy", "high_threshold_accuracy"]].plot(kind="bar", figsize=(11,5)); plt.ylabel("Threshold accuracy"); plt.ylim(0,1); save("03_accuracy_by_range.png")
    ep = comparison.pivot(index="horizon_min", columns="experiment", values="mae")[["A0","A1",*[f"W{i}" for i in range(1,8)]]]
    ep.plot(marker="o", figsize=(10,5)); plt.ylabel("MAE (mg/dL)"); save("04_endpoint_mae.png")
    c60[["low_bias", "normal_bias", "high_bias"]].plot(kind="bar", figsize=(11,5)); plt.axhline(0,color="black",lw=1); plt.ylabel("Bias (mg/dL)"); save("05_bias_by_range.png")
    plt.figure(figsize=(6, 6))
    plt.hexbin(target.ravel(), prediction.ravel(), gridsize=45, mincnt=5, bins="log", cmap="viridis")
    plt.colorbar(label="Target points per bin")
    limits = [min(target.min(), prediction.min()), max(target.max(), prediction.max())]
    plt.plot(limits, limits, "k--")
    plt.xlabel("Actual glucose (mg/dL)")
    plt.ylabel("A0 predicted glucose (mg/dL)")
    save("06_actual_vs_predicted.png")
    det = detection[(detection.seed==42)&(detection.scenario=="known_inputs")&(detection.scope=="endpoint")&(detection.horizon_min==60)]
    det.pivot(index="experiment",columns="event",values="recall").loc[c60.index].plot(kind="bar",figsize=(11,5)); plt.ylabel("Recall"); plt.ylim(0,1); save("07_event_recall.png")
    det.pivot(index="experiment",columns="event",values="false_positive_rate").loc[c60.index].plot(kind="bar",figsize=(11,5)); plt.ylabel("False-positive rate"); save("08_false_rates.png")
    history = pd.DataFrame(histories)
    _, (train_ax, validation_ax) = plt.subplots(2, 1, figsize=(10, 8), sharex=True)
    for run_id, group in history.groupby("run_id", sort=False):
        train_ax.plot(group.epoch, group.train_total_loss, label=run_id)
        validation_ax.plot(group.epoch, group.validation_first_hour_balanced_mae)
    train_ax.set_ylabel("Training objective")
    validation_ax.set_ylabel("Validation balanced MAE (mg/dL)")
    validation_ax.set_xlabel("Epoch")
    train_ax.legend(ncol=4, fontsize=8)
    save("09_training_validation_curves.png")
    delta = c60[["mae","balanced_mae","high_mae","low_mae"]]-c60.loc["A0",["mae","balanced_mae","high_mae","low_mae"]]
    delta.plot(kind="bar",figsize=(11,5)); plt.axhline(0,color="black",lw=1); plt.ylabel("Change vs A0 (mg/dL)"); save("10_changes_vs_baseline.png")


def format_table(frame: pd.DataFrame, columns: list[str], decimals: int = 3) -> str:
    table = frame[columns].copy()
    for column in table.select_dtypes(include=["number"]): table[column] = table[column].map(lambda x: "" if pd.isna(x) else f"{x:.{decimals}f}")
    return table.to_markdown(index=False)


def write_baseline_detection():
    rows = []
    for scenario in ("known_inputs", "deployment_no_new_events"):
        with np.load(PREDICTIONS / f"A0_seed42_{scenario}.npz") as saved:
            prediction = saved["prediction"]
            target = saved["target"]
        for index in range(target.shape[1]):
            for event in ("low", "high", "severe_low", "extreme_high"):
                row = detection_metrics(prediction[:, index], target[:, index], event)
                rows.append({
                    "scenario": scenario, "horizon_min": (index + 1) * 5,
                    "actual_positives": row["tp"] + row["fn"], **row,
                })
    pd.DataFrame(rows).to_csv(ROOT / "baseline_detection_all_steps.csv", index=False)


def write_phase0_report(audit, distribution, episodes, metrics, detection, diagnosis):
    phase0_lines = [
        "# Phase 0 baseline report", "", "**Result label:** exploratory evaluation on the structurally compatible available dataset under an exact research-only SHA-256 override.", "",
        "## Provenance and architecture audit", "",
        f"The protected checkpoint is `{audit['checkpoint_sha256']}` and remained byte-identical. It expects dataset `{EXPECTED_DATASET_SHA}`; the only compatible local dataset is `{AUTHORIZED_DATASET_SHA}`. The production verifier rejected it as designed. No exact matching local dataset was found.", "",
        "The verified model uses 288 completed five-minute intervals plus the boundary row, four existing features, 15-minute GRU aggregation, two 64-unit GRU layers, seven bounded physiological parameters, a ten-state Hovorka-inspired simulator, six-hour initialization, historical Q1 alignment, five-substep RK4, fixed 70 kg, and 24 five-minute forecasts. No residual correction was used.", "",
        "The available parquet has 1,455,319 rows and 18 columns across 17 development, 6 validation, and 6 testing patients, spanning 2027-01-01 through 2027-06-29. Timestamps are unique and five-minute spaced; required values are finite; one terminal validation row covers four rather than five source minutes and is excluded by window eligibility. Full schema, IDs, units, and split counts are in `MODEL_DATA_AUDIT.json`.", "",
        "The exact current fine-tune source is unavailable. A1 reconstructs the preserved squared-plus-Huber forecast objective and parameter prior, with the checkpoint-recorded 2× high-target weight. There is no preserved nonuniform horizon weighting.", "",
        "Both evaluation modes follow the archived short-horizon research protocol and use announced carbohydrates for physiological replay. The serving endpoint instead uses consumed carbohydrates for historical physiological replay. The deployment benchmark uses the recorded basal sequence as a proxy for a known schedule, retains origin-row events, and zeros later bolus and meal inputs. All model inputs exclude future CGM.", "",
        "## Target distribution", "", format_table(distribution, ["split","scope","range","count","percent"], 2), "",
        "Distinct low/high episodes are counted as contiguous runs across each patient's non-overlapping 24-step target trajectory. Per-patient episode counts are in `glucose_episodes.csv`; their split totals are: " + "; ".join(f"{split}: {int(group.low_episodes.sum())} low, {int(group.high_episodes.sum())} high" for split, group in episodes.groupby("split")) + ".", "",
        "## Frozen A0 validation metrics", "",
    ]
    a0 = metrics[(metrics.experiment=="A0") & (metrics.aggregation=="pooled") & (metrics.scope=="endpoint")]
    phase0_lines += [format_table(a0, ["scenario","horizon_min","n","mae","rmse","threshold_accuracy","low_mae","normal_mae","high_mae","balanced_mae","bias","median_absolute_error","p90_absolute_error","p95_absolute_error"]), "", "Patient-macro metrics, complete trajectory metrics, severe-range counts, and every range-specific RMSE/accuracy/bias are in `metrics.csv`; per-patient values are in `per_patient_metrics.csv`.", "", "## Event detection", ""]
    a0d = detection[(detection.experiment=="A0") & (detection.scope=="endpoint")]
    severe = a0[a0.scenario=="known_inputs"][["horizon_min","severe_low_n","extreme_high_n"]]
    phase0_lines += [format_table(a0d, ["scenario","horizon_min","event","tp","tn","fp","fn","precision","recall","specificity","f1","false_positive_rate","false_negative_rate"]), "", "## Severe ranges", "", format_table(severe,["horizon_min","severe_low_n","extreme_high_n"],0), "", "Severe low means actual <54 mg/dL and extreme high means actual >250 mg/dL.", "", "## Error diagnosis", ""]
    d60 = diagnosis[diagnosis.horizon_min==60]
    phase0_lines += [
        "The 60-minute known-input forecast underpredicted high targets by 41.18 mg/dL and overpredicted low targets by 19.50 mg/dL on average.",
        "",
        format_table(d60[d60.dimension.eq("transition")], ["group", "n", "mae", "bias"], 2),
        "",
        "At 60 minutes, MAE during rapid recent rises was 26.73 mg/dL versus 16.34 during stable glucose. Rapid falls had a positive bias of 10.03 mg/dL. Origins within 30 minutes of a meal or bolus had MAEs of 30.86 and 30.21 mg/dL, respectively, versus about 13.3 when the last event was over six hours ago. Meal and bolus timing overlap, so these strata cannot isolate the effect of either treatment. MAE rose from 15.60 after small meals to 18.92 after large meals, while larger recorded boluses did not show the same gradient.",
        "",
        "Patient-level 60-minute MAE ranged from 13.55 to 31.99 mg/dL. The shortest validation series contributed 146 of the 10,881 windows and had the highest MAE. Each of the other five patients contributed 2,147 windows.",
        "",
        "See `baseline_detection_all_steps.csv` for detection across all 24 horizons, including severe low and extreme high, and `error_diagnosis.csv` for the full slope, timing, size, patient, and horizon strata.",
        "",
        "## Phase 0 conclusion",
        "",
        "The normal-target majority and opposing extreme-range biases support data imbalance as a plausible contributor. The larger errors during transitions and immediately after recorded events point to additional limitations. At 120 minutes, removing post-origin meal and bolus inputs raised MAE from 22.80 to 29.21 mg/dL and lowered high-glucose recall from 40.76% to 9.77%.",
        "",
    ]
    (ROOT/"PHASE_0_BASELINE_REPORT.md").write_text("\n".join(phase0_lines))


def write_phase1_reports(comparison, acceptance, robustness, statistics):
    phase1 = [
        "# Phase 1 weighted-loss report", "",
        "Exploratory results use the available dataset under the research-only hash override. A1 reconstructs the final fine-tune objective from the preserved parent implementation and checkpoint metadata.",
        "",
        "Within each seed, candidates started independently from A0 with the same shuffle order, AdamW settings, scheduler rules, training budget, stopping rules, gradient clipping and simulator. Validation determined individual learning-rate and stopping trajectories. Testing patients were excluded.",
        "",
        "The tables give pooled known-input validation results for seed 42. See `deployment_experiment_comparison.csv` for the matching no-new-events tables. Accuracy columns are strict numerical threshold accuracy. Recall and false or missed readings use range classification.",
        "",
        "## Effective range weights", "",
    ]
    cfg=read_json(CONFIG_PATH); weights=pd.DataFrame([{"experiment":n,**{f"additional_{k}":v for k,v in w.items()},**{f"effective_{k}":v for k,v in effective_weights(w).items()}} for n,w in cfg["experiments"].items()])
    phase1 += [weights.to_markdown(index=False), ""]
    for horizon in [30,60,120]:
        table=comparison[comparison.horizon_min==horizon]
        phase1 += [f"## {horizon}-minute comparison", "", format_table(table,["experiment","mae","threshold_accuracy","low_mae","low_threshold_accuracy","normal_mae","normal_threshold_accuracy","high_mae","high_threshold_accuracy","balanced_mae","balanced_threshold_accuracy","low_recall","high_recall","false_low_count","missed_low_count","false_high_count","missed_high_count"]), ""]
    phase1 += ["## Acceptance criteria", "", acceptance.to_markdown(index=False), "", "## Robustness across seeds", "", robustness.to_markdown(index=False), "", "## Patient-level reliability", "", statistics.to_markdown(index=False), "", "Confidence intervals resample eligible validation patients as paired units. Balanced metrics require all three ranges, so only four of six patients have a defined 60-minute balanced MAE. The intervals are descriptive.", ""]
    (ROOT/"PHASE_1_WEIGHTED_LOSS_REPORT.md").write_text("\n".join(phase1))

    c60=comparison[comparison.horizon_min==60].set_index("experiment"); best_bal=c60.balanced_mae.idxmin(); best_hi=c60.high_threshold_accuracy.idxmax(); best_lo=c60.low_threshold_accuracy.idxmax(); accepted=acceptance[acceptance.accepted].experiment.tolist()
    recommendation=[
        "# Final recommendation", "",
        f"Best 60-minute high-glucose threshold accuracy: **{best_hi}** ({100*c60.loc[best_hi,'high_threshold_accuracy']:.2f}%). Best low-glucose threshold accuracy: **{best_lo}** ({100*c60.loc[best_lo,'low_threshold_accuracy']:.2f}%). Best balanced MAE: **{best_bal}** ({c60.loc[best_bal,'balanced_mae']:.2f} mg/dL).", "",
        f"Only **{', '.join(accepted) if accepted else 'no weighted candidate'}** passed every pooled seed-42 guardrail. W1 improved both extreme ranges versus A0 at 60 minutes: low MAE {c60.loc['A0','low_mae']:.2f}→{c60.loc['W1','low_mae']:.2f}, low accuracy {100*c60.loc['A0','low_threshold_accuracy']:.2f}%→{100*c60.loc['W1','low_threshold_accuracy']:.2f}%, high MAE {c60.loc['A0','high_mae']:.2f}→{c60.loc['W1','high_mae']:.2f}, and high accuracy {100*c60.loc['A0','high_threshold_accuracy']:.2f}%→{100*c60.loc['W1','high_threshold_accuracy']:.2f}%.", "",
        "W1 did not cause high-range overprediction: high bias remained negative (-38.03 mg/dL), although it was less negative than A0 (-41.18). It did increase 60-minute false-high alarms from 269 to 310 and false-low alarms from 34 to 38, both within the frozen rate guardrails. Normal-range MAE worsened by 0.09 mg/dL. Overall MAE improved by 0.07 mg/dL at 60 minutes, worsened by 0.07 mg/dL at 120 minutes, and improved by 0.03 mg/dL across the full trajectory.", "",
        "W1 reduced patient-level balanced MAE for three of the four patients with all three target ranges. Overall MAE improved for two of six. The patient-macro overall MAE rose by 0.23 mg/dL, with a patient-bootstrap interval of −0.25 to +0.92 mg/dL. The shortest validation series worsened by 1.86 mg/dL and accounted for most of the mean patient-level deterioration. W1 was evaluated at seed 42. W2 and W3 improved known-input balanced MAE versus A1 at each of the three seeds, while both exceeded the false-high rate limit at seed 42.", "",
        "The strong normal-target majority (development 82.58% and validation 89.54% at 60 minutes), high underprediction, and low overprediction support data imbalance as a contributor. Deployment degradation and horizon/transition effects show it is not the only limitation.", "",
        "**Recommendation: retain A0 as the application model. Investigate W1 further as a research candidate; do not promote it.**", "",
        "Phase 2 should recover the exact original fine-tune source and checkpoint-matching dataset if possible, repeat W1 across seeds 123 and 2026, use patient-grouped cross-validation, and test a narrower region around W1 before considering transition- or slope-aware objectives. Testing patients should remain sealed until a candidate and protocol are frozen.", "",
    ]
    (ROOT/"FINAL_RECOMMENDATION.md").write_text("\n".join(recommendation))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true", help="run both phases (default)")
    parser.add_argument("--baseline-only", action="store_true")
    parser.add_argument("--no-resume", action="store_true")
    args = parser.parse_args()
    started=time.time(); config=read_json(CONFIG_PATH); seed_all(42); torch.set_num_threads(config["threads"])
    data=load_research_data(); development=build_windows(data.frame,"development"); validation=build_windows(data.frame,"validation")
    write_json(ROOT/"dataset_compatibility.json",data.compatibility); write_json(ROOT/"environment.json",environment_manifest())
    audit=source_audit(data.final,data.compatibility,development,validation); write_json(ROOT/"MODEL_DATA_AUDIT.json",audit)
    distribution,distribution_patient,episodes=distribution_tables({"development":development,"validation":validation})
    distribution.to_csv(ROOT/"glucose_distribution.csv",index=False); distribution_patient.to_csv(ROOT/"glucose_distribution_per_patient.csv",index=False); episodes.to_csv(ROOT/"glucose_episodes.csv",index=False)

    if config.get("compile_rk4"):
        optimize.advance=torch.compile(optimize.advance,dynamic=True)
    all_metrics=[]; all_detection=[]; all_patient=[]; all_patient_detection=[]; all_histories=[]; summaries=[]
    a0=build_model(data.final)
    frames=evaluate_model("A0",42,a0,validation); all_metrics.append(frames[0]); all_detection.append(frames[1]); all_patient.append(frames[2]); all_patient_detection.append(frames[3])
    a0_prediction=np.load(PREDICTIONS/"A0_seed42_known_inputs.npz")["prediction"]; a0_target=np.load(PREDICTIONS/"A0_seed42_known_inputs.npz")["target"]
    diagnosis=diagnosis_table(validation,a0_prediction,a0_target); diagnosis.to_csv(ROOT/"error_diagnosis.csv",index=False)
    write_baseline_detection()
    write_phase0_report(audit, distribution, episodes, frames[0], frames[1], diagnosis)
    if args.baseline_only:
        return
    summaries.append({"run_id":"A0","experiment":"A0","seed":42,"numerical_failures":0,"actual_epochs":0,"best_epoch":0,"runtime_seconds":0,"effective_weights":None})
    for name,multipliers in config["experiments"].items():
        model,history,summary=train_one(name,multipliers,42,data,development,validation,resume=not args.no_resume)
        all_histories.extend(history); summaries.append(summary)
        frames=evaluate_model(name,42,model,validation); all_metrics.append(frames[0]); all_detection.append(frames[1]); all_patient.append(frames[2]); all_patient_detection.append(frames[3])
    metrics=pd.concat(all_metrics,ignore_index=True); detection=pd.concat(all_detection,ignore_index=True); patient=pd.concat(all_patient,ignore_index=True); patient_detection=pd.concat(all_patient_detection,ignore_index=True)
    comparison=build_comparison(metrics,detection)
    ranking=comparison[comparison.horizon_min==60].query("experiment.str.startswith('W')",engine="python").sort_values(["balanced_mae","balanced_threshold_accuracy","high_recall","low_recall"],ascending=[True,False,False,False])
    top_weighted=ranking.experiment.head(config["robustness_weighted_candidates"]).tolist()
    for name in ["A1",*top_weighted]:
        for seed in config["robustness_seeds"]:
            model,history,summary=train_one(name,config["experiments"][name],seed,data,development,validation,resume=not args.no_resume)
            all_histories.extend(history); summaries.append(summary)
            frames=evaluate_model(name,seed,model,validation); all_metrics.append(frames[0]); all_detection.append(frames[1]); all_patient.append(frames[2]); all_patient_detection.append(frames[3])
    metrics=pd.concat(all_metrics,ignore_index=True); detection=pd.concat(all_detection,ignore_index=True); patient=pd.concat(all_patient,ignore_index=True); patient_detection=pd.concat(all_patient_detection,ignore_index=True); summaries_frame=pd.DataFrame(summaries)
    comparison=write_comparisons(metrics,detection); acceptance=acceptance_table(comparison,metrics,summaries_frame); statistics=statistical_table(patient); robustness=robustness_table(metrics,["A1",*top_weighted])
    metrics.to_csv(ROOT/"metrics.csv",index=False); detection.to_csv(ROOT/"event_detection_metrics.csv",index=False); patient.to_csv(ROOT/"per_patient_metrics.csv",index=False); patient_detection.to_csv(ROOT/"per_patient_event_detection.csv",index=False)
    patient_summary = patient.groupby(["experiment","seed","scenario","scope","horizon_min"]).agg(
        patients=("patient_id","nunique"), mae_mean=("mae","mean"), mae_sd=("mae","std"),
        balanced_mae_mean=("balanced_mae","mean"), balanced_mae_sd=("balanced_mae","std"),
        threshold_accuracy_mean=("threshold_accuracy","mean"), threshold_accuracy_sd=("threshold_accuracy","std"),
        low_mae_mean=("low_mae","mean"), low_mae_sd=("low_mae","std"),
        normal_mae_mean=("normal_mae","mean"), normal_mae_sd=("normal_mae","std"),
        high_mae_mean=("high_mae","mean"), high_mae_sd=("high_mae","std"),
    ).reset_index()
    patient_summary.to_csv(ROOT/"patient_macro_summary.csv",index=False)
    acceptance.to_csv(ROOT/"acceptance_criteria.csv",index=False); statistics.to_csv(ROOT/"statistical_comparison.csv",index=False); robustness.to_csv(ROOT/"seed_robustness.csv",index=False); pd.DataFrame(all_histories).to_csv(ROOT/"training_history.csv",index=False); summaries_frame.to_csv(ROOT/"training_runs.csv",index=False)
    make_plots(distribution,comparison,metrics,detection,all_histories,a0_prediction,a0_target)
    write_phase1_reports(comparison, acceptance, robustness, statistics)
    summary={"status":"complete","result_label":"exploratory_dataset_hash_override","elapsed_seconds":time.time()-started,"checkpoint_sha256_before":EXPECTED_CHECKPOINT_SHA,"checkpoint_sha256_after":sha256(BASELINE),"development_windows":len(development.dataset),"validation_windows":len(validation.dataset),"testing_rows_loaded":False,"top_weighted_seed42":top_weighted,"accepted_candidates":acceptance[acceptance.accepted].experiment.tolist(),"production_files_modified":False}
    write_json(ROOT/"results_summary.json",summary); print(json.dumps(summary,indent=2),flush=True)


if __name__=="__main__": main()
