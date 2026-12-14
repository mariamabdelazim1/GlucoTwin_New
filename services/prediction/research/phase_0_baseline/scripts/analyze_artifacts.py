#!/usr/bin/env python3
"""Build Phase 0 audit tables and figures without rerunning incompatible inference.

All forecast and parameter results read here are preserved historical outputs from
the parent checkpoint. Current-checkpoint long-rollout and optimizer outputs are
also preserved artifacts and carry their original dataset-mismatch limitations.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pyarrow
import scipy
import seaborn as sns
import sklearn
import torch


HERE = Path(__file__).resolve()
PREDICTION_ROOT = HERE.parents[3]
REPO_ROOT = HERE.parents[5]
PHASE_ROOT = HERE.parents[1]
RESULTS = PHASE_ROOT / "results"
FIGURES = PHASE_ROOT / "figures"
LOGS = PHASE_ROOT / "logs"
ATTEMPTS = REPO_ROOT.parent / "attempts"
PARENT_ROOT = ATTEMPTS / "GlucoTwin_GRU_Hovorka"
PARENT_RESULTS = PARENT_ROOT / "results/test"

CURRENT_CHECKPOINT_SHA = "0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac"
PARENT_CHECKPOINT_SHA = "23a2bbde9b576ed116ae69c1e08fe2877a9bbabcbd30b847c71f32858157d553"
EXPECTED_DATASET_SHA = "95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d"
AVAILABLE_DATASET_SHA = "21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017"
PARAMS = ["si1", "si2", "si3", "tmax_i", "tmax_g", "egp0", "f01"]
LOWER = np.array([0.0002, 0.00005, 0.001, 15.0, 10.0, 0.002, 0.001])
UPPER = np.array([0.02, 0.005, 0.1, 180.0, 180.0, 0.05, 0.03])
NOMINAL = np.array([0.00512, 0.00082, 0.052, 55.0, 40.0, 0.0161, 0.0097])
HORIZONS = [5, 30, 60, 120]
RANGE_ORDER = ["<54", "54-<70", "70-180", ">180-250", ">250"]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def command(*args: str) -> str:
    return subprocess.check_output(args, cwd=REPO_ROOT, text=True).strip()


def metric(values: pd.DataFrame, pred: str = "gru_hovorka") -> dict[str, float | int]:
    error = values[pred].to_numpy(np.float64) - values["observed_mg_dl"].to_numpy(np.float64)
    absolute = np.abs(error)
    return {
        "mae_mg_dl": float(absolute.mean()),
        "rmse_mg_dl": float(np.sqrt(np.mean(error**2))),
        "bias_mg_dl": float(error.mean()),
        "median_absolute_error_mg_dl": float(np.median(absolute)),
        "p90_absolute_error_mg_dl": float(np.percentile(absolute, 90)),
        "p95_absolute_error_mg_dl": float(np.percentile(absolute, 95)),
        "n": int(len(values)),
        "patients": int(values["patient_id"].nunique()),
    }


def bootstrap_patient_ci(frame: pd.DataFrame, pred: str, seed: int = 42) -> tuple[float, float]:
    by_patient = []
    for _, group in frame.groupby("patient_id", sort=True):
        error = group[pred].to_numpy(np.float64) - group["observed_mg_dl"].to_numpy(np.float64)
        by_patient.append(float(np.abs(error).mean()))
    values = np.asarray(by_patient)
    if len(values) < 2:
        return math.nan, math.nan
    rng = np.random.default_rng(seed)
    draws = values[rng.integers(0, len(values), size=(10000, len(values)))].mean(axis=1)
    return float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))


def range_name(values: pd.Series) -> pd.Categorical:
    labels = np.select(
        [values < 54, values < 70, values <= 180, values <= 250],
        RANGE_ORDER[:-1],
        default=RANGE_ORDER[-1],
    )
    return pd.Categorical(labels, categories=RANGE_ORDER, ordered=True)


def save_environment() -> dict:
    checkpoint = PREDICTION_ROOT / "baseline/model.pt"
    dataset = PREDICTION_ROOT / "model_ready_5min.parquet"
    payload = torch.load(checkpoint, map_location="cpu", weights_only=False)
    environment = {
        "generated_at_client_date": "2026-12-14",
        "python_executable": sys.executable,
        "python": sys.version,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "logical_cpu_count": os.cpu_count(),
        "torch": torch.__version__,
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "pyarrow": pyarrow.__version__,
        "scipy": scipy.__version__,
        "scikit_learn": sklearn.__version__,
        "matplotlib": plt.matplotlib.__version__,
        "seaborn": sns.__version__,
        "cuda_available": torch.cuda.is_available(),
        "mps_built": torch.backends.mps.is_built(),
        "mps_available": torch.backends.mps.is_available(),
        "git_branch": command("git", "branch", "--show-current"),
        "git_commit": command("git", "rev-parse", "HEAD"),
        "git_status_before_phase0_artifacts": "## onboarding-redesign...origin/onboarding-redesign [ahead 1]",
        "git_status_at_generation": command("git", "status", "--short", "--branch"),
        "checkpoint": str(checkpoint),
        "checkpoint_sha256": sha256(checkpoint),
        "dataset": str(dataset),
        "dataset_sha256": sha256(dataset),
        "checkpoint_expected_dataset_sha256": EXPECTED_DATASET_SHA,
        "compatible": sha256(dataset) == EXPECTED_DATASET_SHA,
    }
    (PHASE_ROOT / "environment.json").write_text(
        json.dumps(environment, indent=2) + "\n", encoding="utf-8"
    )
    checkpoint_metadata = {
        key: value for key, value in payload.items()
        if key != "state_dict"
    }
    checkpoint_metadata.update({
        "checkpoint_path": str(checkpoint),
        "checkpoint_sha256": sha256(checkpoint),
        "state_dict_tensor_shapes": {
            key: list(value.shape) for key, value in payload["state_dict"].items()
        },
        "state_dict_scalers": {
            key: payload["state_dict"][key].tolist()
            for key in ["mean", "scale", "lower", "upper"]
            if key in payload["state_dict"]
        },
        "architecture_parameter_count": 47111,
        "architecture_tensor_trace": [
            {"stage": "raw history", "shape": ["B", 289, 4]},
            {"stage": "older history", "shape": ["B", 288, 4]},
            {"stage": "15-minute pooled history", "shape": ["B", 96, 4]},
            {"stage": "pooled history plus current boundary", "shape": ["B", 97, 4]},
            {"stage": "normalized GRU input", "shape": ["B", 97, 4]},
            {"stage": "two-layer GRU output", "shape": ["B", 97, 64]},
            {"stage": "last-state plus temporal-mean context", "shape": ["B", 128]},
            {"stage": "bounded physiological parameters", "shape": ["B", 7]},
        ],
        "trace_status": "checkpoint_and_source_verified_static_trace; real compatible sample forward blocked by dataset hash mismatch",
    })
    (RESULTS / "checkpoint_metadata.json").write_text(
        json.dumps(checkpoint_metadata, indent=2, default=str) + "\n", encoding="utf-8"
    )
    split_definition = {
        "source": "current checkpoint patient_splits",
        "checkpoint_sha256": sha256(checkpoint),
        "patient_splits": payload["patient_splits"],
    }
    (RESULTS / "split_definitions.json").write_text(
        json.dumps(split_definition, indent=2) + "\n", encoding="utf-8"
    )
    return environment


def audit_dataset() -> dict:
    path = PREDICTION_ROOT / "model_ready_5min.parquet"
    frame = pd.read_parquet(path)
    frame["timestamp"] = pd.to_datetime(frame["timestamp"])
    if "cgm_measurement_timestamp" in frame:
        frame["cgm_measurement_timestamp"] = pd.to_datetime(frame["cgm_measurement_timestamp"])
    key = ["dataset", "patient_id"]
    grouped = frame.groupby(key, sort=True)
    patient_rows = []
    for (dataset, patient), group in grouped:
        diffs = group.sort_values("timestamp")["timestamp"].diff().dropna()
        patient_rows.append({
            "dataset": dataset,
            "patient_id": patient,
            "split": str(group["split"].iloc[0]),
            "rows": int(len(group)),
            "first_timestamp": str(group["timestamp"].min()),
            "last_timestamp": str(group["timestamp"].max()),
            "span_days": float((group["timestamp"].max() - group["timestamp"].min()) / pd.Timedelta(days=1)),
            "complete_days_equivalent": float(len(group) / 288),
            "five_minute_differences": int((diffs == pd.Timedelta(minutes=5)).sum()),
            "non_five_minute_differences": int((diffs != pd.Timedelta(minutes=5)).sum()),
            "missing_values": int(group.isna().sum().sum()),
        })
    pd.DataFrame(patient_rows).to_csv(RESULTS / "dataset_patient_statistics.csv", index=False)

    numeric = [
        "cgm_mg_dl", "basal_rate_u_per_hour", "basal_u", "bolus_u", "carbs_g",
        "consumed_carbs_g", "source_minute_count",
    ]
    distribution = frame[numeric].describe(percentiles=[.01, .05, .25, .5, .75, .95, .99]).T
    distribution.to_csv(RESULTS / "dataset_numeric_distributions.csv")
    diffs = grouped["timestamp"].diff()
    cgm = frame["cgm_mg_dl"]
    summary = {
        "path": str(path),
        "sha256": sha256(path),
        "shape": list(frame.shape),
        "columns": list(frame.columns),
        "dtypes": {name: str(dtype) for name, dtype in frame.dtypes.items()},
        "datasets": sorted(frame["dataset"].astype(str).unique().tolist()),
        "patients": int(frame[key].drop_duplicates().shape[0]),
        "split_patient_counts": frame[key + ["split"]].drop_duplicates()["split"].value_counts().sort_index().to_dict(),
        "split_row_counts": frame["split"].value_counts().sort_index().to_dict(),
        "first_timestamp": str(frame["timestamp"].min()),
        "last_timestamp": str(frame["timestamp"].max()),
        "timezone": str(frame["timestamp"].dt.tz),
        "timestamp_semantics": "timezone-naive simulation-local; start of [t,t+5min)",
        "missing_by_column": {k: int(v) for k, v in frame.isna().sum().items()},
        "duplicate_patient_timestamps": int(frame.duplicated(key + ["timestamp"]).sum()),
        "five_minute_differences": int((diffs == pd.Timedelta(minutes=5)).sum()),
        "non_five_minute_differences": int((diffs.notna() & (diffs != pd.Timedelta(minutes=5))).sum()),
        "partial_source_intervals": int((frame["source_minute_count"] != 5).sum()),
        "invalid_glucose_nonpositive": int((cgm <= 0).sum()),
        "invalid_glucose_nonfinite": int((~np.isfinite(cgm)).sum()),
        "negative_basal_rate": int((frame["basal_rate_u_per_hour"] < 0).sum()),
        "negative_bolus": int((frame["bolus_u"] < 0).sum()),
        "negative_announced_carbs": int((frame["carbs_g"] < 0).sum()),
        "negative_consumed_carbs": int((frame["consumed_carbs_g"] < 0).sum()),
        "hypoglycemia_below_70_count": int((cgm < 70).sum()),
        "hypoglycemia_below_70_percent": float((cgm < 70).mean() * 100),
        "severe_hypoglycemia_below_54_count": int((cgm < 54).sum()),
        "severe_hypoglycemia_below_54_percent": float((cgm < 54).mean() * 100),
        "hyperglycemia_above_180_count": int((cgm > 180).sum()),
        "hyperglycemia_above_180_percent": float((cgm > 180).mean() * 100),
        "hyperglycemia_above_250_count": int((cgm > 250).sum()),
        "hyperglycemia_above_250_percent": float((cgm > 250).mean() * 100),
        "patient_weight_columns": [name for name in frame.columns if "weight" in name.lower() or name.lower() == "bw"],
        "known_exclusions": {
            "child#008": "source simulation produced zero usable rows",
            "child#003_terminal_row": "one four-minute partial terminal interval retained",
        },
    }
    (RESULTS / "dataset_summary.json").write_text(
        json.dumps(summary, indent=2, default=str) + "\n", encoding="utf-8"
    )
    return summary


def analyze_parent_forecasts() -> tuple[pd.DataFrame, pd.DataFrame]:
    source = PARENT_RESULTS / "predictions.csv"
    frame = pd.read_csv(source, parse_dates=["origin"])
    frame["error"] = frame["gru_hovorka"] - frame["observed_mg_dl"]
    frame["absolute_error"] = frame["error"].abs()
    frame["glucose_range"] = range_name(frame["observed_mg_dl"])
    provenance = {
        "result_status": "previously_saved_parent_checkpoint_heldout_test",
        "checkpoint_sha256": PARENT_CHECKPOINT_SHA,
        "current_checkpoint_sha256": CURRENT_CHECKPOINT_SHA,
        "not_current_checkpoint": True,
        "source_file": str(source),
    }
    episode_ids = frame[["dataset", "patient_id", "origin"]].drop_duplicates().sort_values(
        ["dataset", "patient_id", "origin"]
    )
    episode_ids = episode_ids.assign(
        split="test",
        history_steps=288,
        horizon_steps=24,
        checkpoint_sha256=PARENT_CHECKPOINT_SHA,
        result_status="previously_saved_parent_checkpoint_heldout_test",
    )
    episode_ids.to_csv(RESULTS / "evaluation_episodes.csv", index=False)

    endpoint_rows, trajectory_rows, patient_rows = [], [], []
    for horizon in HORIZONS:
        endpoint = frame[frame["horizon_min"] == horizon]
        pooled = metric(endpoint)
        per_patient = []
        for patient, group in endpoint.groupby("patient_id"):
            row = metric(group)
            row.update(patient_id=patient, horizon_min=horizon, metric_scope="endpoint", **provenance)
            patient_rows.append(row)
            per_patient.append(row)
        low, high = bootstrap_patient_ci(endpoint, "gru_hovorka", seed=42 + horizon)
        endpoint_rows.append({
            "horizon_min": horizon, "aggregation": "pooled", **pooled,
            "macro_patient_mae_mg_dl": float(np.mean([x["mae_mg_dl"] for x in per_patient])),
            "patient_bootstrap_macro_mae_ci95_low": low,
            "patient_bootstrap_macro_mae_ci95_high": high,
            **provenance,
        })

        trajectory = frame[frame["horizon_min"] <= horizon]
        pooled = metric(trajectory)
        per_patient = []
        for patient, group in trajectory.groupby("patient_id"):
            row = metric(group)
            row.update(patient_id=patient, horizon_min=horizon, metric_scope="trajectory_5_to_horizon", **provenance)
            patient_rows.append(row)
            per_patient.append(row)
        low, high = bootstrap_patient_ci(trajectory, "gru_hovorka", seed=142 + horizon)
        trajectory_rows.append({
            "horizon_min": horizon, "aggregation": "pooled", **pooled,
            "macro_patient_mae_mg_dl": float(np.mean([x["mae_mg_dl"] for x in per_patient])),
            "patient_bootstrap_macro_mae_ci95_low": low,
            "patient_bootstrap_macro_mae_ci95_high": high,
            **provenance,
        })

    endpoints = pd.DataFrame(endpoint_rows)
    trajectories = pd.DataFrame(trajectory_rows)
    endpoints.to_csv(RESULTS / "forecast_metrics.csv", index=False)
    trajectories.to_csv(RESULTS / "trajectory_metrics.csv", index=False)
    pd.DataFrame(patient_rows).to_csv(RESULTS / "per_patient_metrics.csv", index=False)

    range_rows = []
    for horizon in HORIZONS:
        subset = frame[frame["horizon_min"] == horizon]
        for label in RANGE_ORDER:
            group = subset[subset["glucose_range"] == label]
            if len(group):
                m = metric(group)
                range_rows.append({
                    "horizon_min": horizon, "glucose_range": label,
                    "mae_mg_dl": m["mae_mg_dl"], "rmse_mg_dl": m["rmse_mg_dl"],
                    "bias_mg_dl": m["bias_mg_dl"], "n": m["n"],
                    "percentage": 100.0 * len(group) / len(subset), **provenance,
                })
            else:
                range_rows.append({
                    "horizon_min": horizon, "glucose_range": label,
                    "mae_mg_dl": np.nan, "rmse_mg_dl": np.nan,
                    "bias_mg_dl": np.nan, "n": 0, "percentage": 0.0, **provenance,
                })
    ranges = pd.DataFrame(range_rows)
    ranges.to_csv(RESULTS / "glucose_range_metrics.csv", index=False)

    hypo_rows = []
    for horizon in HORIZONS:
        subset = frame[frame["horizon_min"] == horizon]
        actual = subset["observed_mg_dl"].to_numpy() < 70
        predicted = subset["gru_hovorka"].to_numpy() < 70
        tp, tn = int((actual & predicted).sum()), int((~actual & ~predicted).sum())
        fp, fn = int((~actual & predicted).sum()), int((actual & ~predicted).sum())
        safe = lambda n, d: float(n / d) if d else np.nan
        precision, recall = safe(tp, tp + fp), safe(tp, tp + fn)
        f1 = safe(2 * precision * recall, precision + recall) if np.isfinite(precision) and np.isfinite(recall) else np.nan
        hypo_rows.append({
            "horizon_min": horizon, "threshold_mg_dl": 70,
            "sensitivity_recall": recall, "specificity": safe(tn, tn + fp),
            "precision": precision, "f1": f1,
            "false_positive_rate": safe(fp, fp + tn),
            "false_negative_rate": safe(fn, fn + tp),
            "true_positive": tp, "true_negative": tn, "false_positive": fp, "false_negative": fn,
            "n": int(len(subset)), **provenance,
        })
    pd.DataFrame(hypo_rows).to_csv(RESULTS / "hypoglycemia_metrics.csv", index=False)
    return frame, ranges


def analyze_parameters() -> tuple[pd.DataFrame, pd.DataFrame]:
    source = PARENT_RESULTS / "predicted_parameters.csv"
    frame = pd.read_csv(source, parse_dates=["origin"])
    fractions = (np.log(frame[PARAMS].to_numpy()) - np.log(LOWER)) / (np.log(UPPER) - np.log(LOWER))
    rows = []
    for index, name in enumerate(PARAMS):
        values = frame[name].to_numpy(np.float64)
        patient_means = frame.groupby("patient_id")[name].mean().to_numpy()
        patient_vars = frame.groupby("patient_id")[name].var(ddof=0).to_numpy()
        rows.append({
            "parameter": name, "lower_bound": LOWER[index], "upper_bound": UPPER[index],
            "nominal": NOMINAL[index], "minimum": values.min(), "maximum": values.max(),
            "mean": values.mean(), "median": np.median(values), "standard_deviation": values.std(ddof=1),
            "p05": np.percentile(values, 5), "p95": np.percentile(values, 95),
            "near_lower_percent": 100 * np.mean(fractions[:, index] <= .01),
            "near_upper_percent": 100 * np.mean(fractions[:, index] >= .99),
            "near_bound_definition": "within 1% of log-space bound interval",
            "within_patient_sd_rms": float(np.sqrt(patient_vars.mean())),
            "between_patient_sd_of_means": float(patient_means.std(ddof=1)),
            "observations": len(values), "patients": frame["patient_id"].nunique(),
            "result_status": "previously_saved_parent_checkpoint_heldout_test",
            "checkpoint_sha256": PARENT_CHECKPOINT_SHA,
            "not_current_checkpoint": True,
        })
    stats = pd.DataFrame(rows)

    diagnostics = json.load((PREDICTION_ROOT / "results/basal_diagnostics/diagnostics.json").open())
    pilot_records = []
    for window in diagnostics["windows"]:
        record = dict(window["audit"]["initialization"]["estimated_parameters"])
        record.update(window["identity"])
        record["decision_timestamp"] = window["decision_timestamp"]
        pilot_records.append(record)
    pilot = pd.DataFrame(pilot_records)
    pilot_rows = []
    for index, name in enumerate(PARAMS):
        values = pilot[name].to_numpy(np.float64)
        fraction = (np.log(values) - np.log(LOWER[index])) / (np.log(UPPER[index]) - np.log(LOWER[index]))
        pilot_rows.append({
            "parameter": name, "lower_bound": LOWER[index], "upper_bound": UPPER[index],
            "nominal": NOMINAL[index], "minimum": values.min(), "maximum": values.max(),
            "mean": values.mean(), "median": np.median(values), "standard_deviation": values.std(ddof=1),
            "p05": np.percentile(values, 5), "p95": np.percentile(values, 95),
            "near_lower_percent": 100 * np.mean(fraction <= .01),
            "near_upper_percent": 100 * np.mean(fraction >= .99),
            "near_bound_definition": "within 1% of log-space bound interval",
            "within_patient_sd_rms": np.nan, "between_patient_sd_of_means": values.std(ddof=1),
            "observations": len(values), "patients": pilot["patient_id"].nunique(),
            "result_status": "previously_saved_current_checkpoint_development_pilot_with_dataset_hash_mismatch",
            "checkpoint_sha256": CURRENT_CHECKPOINT_SHA, "not_current_checkpoint": False,
        })
    stats = pd.concat([stats, pd.DataFrame(pilot_rows)], ignore_index=True)
    stats.to_csv(RESULTS / "parameter_statistics.csv", index=False)
    pilot.to_csv(RESULTS / "current_checkpoint_pilot_parameter_observations.csv", index=False)

    pearson = frame[PARAMS].corr(method="pearson")
    spearman = frame[PARAMS].corr(method="spearman")
    corr_rows = []
    for method, matrix in [("pearson", pearson), ("spearman", spearman)]:
        for left in PARAMS:
            for right in PARAMS:
                corr_rows.append({
                    "method": method, "parameter_1": left, "parameter_2": right,
                    "correlation": matrix.loc[left, right],
                    "result_status": "previously_saved_parent_checkpoint_heldout_test",
                    "checkpoint_sha256": PARENT_CHECKPOINT_SHA,
                })
    pd.DataFrame(corr_rows).to_csv(RESULTS / "parameter_correlations.csv", index=False)
    hourly = frame.assign(hour=frame["origin"].dt.hour).groupby("hour")[PARAMS].agg(["mean", "std", "count"])
    hourly.to_csv(RESULTS / "parameter_by_time_of_day.csv")
    return frame, pearson


def long_term_and_optimizer() -> pd.DataFrame:
    diagnostics_path = PREDICTION_ROOT / "results/basal_diagnostics/diagnostics.json"
    diagnostics = json.load(diagnostics_path.open())
    long_term_episode_ids = []
    for window in diagnostics["windows"]:
        record = dict(window["identity"])
        record.update({
            "decision_timestamp": window["decision_timestamp"],
            "simulation_origin_timestamp": window["audit"]["initialization"]["gru_boundary_timestamp"],
            "checkpoint_sha256": CURRENT_CHECKPOINT_SHA,
            "dataset_sha256": AVAILABLE_DATASET_SHA,
            "result_status": "previously_saved_current_checkpoint_development_pilot_with_dataset_hash_mismatch",
        })
        long_term_episode_ids.append(record)
    pd.DataFrame(long_term_episode_ids).to_csv(RESULTS / "long_term_episode_ids.csv", index=False)
    prefixes = diagnostics["aggregate"]["equally_weighted_patient_prefix_metrics"]
    rows = []
    for hours in [2, 4, 6, 12, 24, 48]:
        item = prefixes[str(hours * 12)]
        rows.append({
            "horizon_hours": hours,
            "trajectory_mae_mg_dl": item["mae_mg_dl"]["mean"],
            "trajectory_rmse_mg_dl": item["rmse_mg_dl"]["mean"],
            "trajectory_bias_mg_dl": item["mean_signed_error_mg_dl"]["mean"],
            "patients": diagnostics["aggregate"]["patient_count"],
            "episodes": diagnostics["aggregate"]["window_count"],
            "valid_predictions": diagnostics["aggregate"]["window_count"] * hours * 12,
            "metric_definition": "patient-equal mean of cumulative prefix metrics from one continuous 48h replay",
            "endpoint_error": np.nan,
            "result_status": "previously_saved_current_checkpoint_development_pilot_with_dataset_hash_mismatch",
            "checkpoint_sha256": CURRENT_CHECKPOINT_SHA,
            "dataset_sha256": AVAILABLE_DATASET_SHA,
            "strict_open_loop": True,
            "parameters_refreshed": False,
            "future_cgm_correction": False,
        })
    long_term = pd.DataFrame(rows)
    long_term.to_csv(RESULTS / "long_term_metrics.csv", index=False)

    optimizer_dir = PREDICTION_ROOT / "results/expanded_exploratory_20u_no_insulin_penalty_20261113_165200"
    metrics = json.load((optimizer_dir / "metrics.json").open())
    config = json.load((optimizer_dir / "effective_configuration.json").open())
    provenance = json.load((optimizer_dir / "provenance.json").open())
    optimizer = {
        "result_status": "previously_saved_exploratory_with_dataset_hash_mismatch",
        "source_directory": str(optimizer_dir),
        "metrics": metrics,
        "configuration": config,
        "provenance": provenance,
        "independent_ground_truth": False,
        "interpretation": "Both arms are model-generated counterfactual simulations; these are not observed outcomes.",
    }
    (RESULTS / "optimizer_baseline.json").write_text(
        json.dumps(optimizer, indent=2) + "\n", encoding="utf-8"
    )
    return long_term


def make_figures(predictions: pd.DataFrame, ranges: pd.DataFrame, parameters: pd.DataFrame,
                 pearson: pd.DataFrame, long_term: pd.DataFrame) -> None:
    sns.set_theme(style="whitegrid", context="talk")
    endpoint = pd.read_csv(RESULTS / "forecast_metrics.csv")
    per_patient = pd.read_csv(RESULTS / "per_patient_metrics.csv")

    def save(name: str) -> None:
        plt.tight_layout()
        plt.savefig(FIGURES / name, dpi=300, bbox_inches="tight")
        plt.close()

    plt.figure(figsize=(7.5, 5))
    plt.plot(endpoint.horizon_min, endpoint.mae_mg_dl, marker="o", linewidth=2.5)
    plt.xlabel("Prediction horizon (minutes)"); plt.ylabel("Endpoint MAE (mg/dL)")
    plt.title("Historical parent-checkpoint held-out endpoint MAE"); save("forecast_mae_vs_horizon.png")

    plt.figure(figsize=(7.5, 5))
    plt.plot(endpoint.horizon_min, endpoint.rmse_mg_dl, marker="o", linewidth=2.5, color="#C44E52")
    plt.xlabel("Prediction horizon (minutes)"); plt.ylabel("Endpoint RMSE (mg/dL)")
    plt.title("Historical parent-checkpoint held-out endpoint RMSE"); save("forecast_rmse_vs_horizon.png")

    plt.figure(figsize=(7.5, 5))
    plt.plot(long_term.horizon_hours, long_term.trajectory_mae_mg_dl, marker="o", linewidth=2.5, color="#55A868")
    plt.xlabel("Open-loop horizon (hours)"); plt.ylabel("Cumulative trajectory MAE (mg/dL)")
    plt.title("Saved current-checkpoint development pilot (5 patients)"); save("long_term_open_loop_mae.png")

    pivot = ranges.pivot(index="glucose_range", columns="horizon_min", values="mae_mg_dl").reindex(RANGE_ORDER)
    plt.figure(figsize=(9, 5.5)); sns.heatmap(pivot, annot=True, fmt=".1f", cmap="mako", cbar_kws={"label": "MAE (mg/dL)"})
    plt.xlabel("Horizon (minutes)"); plt.ylabel("Actual target glucose range (mg/dL)")
    plt.title("Historical parent-checkpoint endpoint error by target range"); save("prediction_error_by_glucose_range.png")

    plt.figure(figsize=(7.5, 5))
    plt.axhline(0, color="black", linewidth=1)
    plt.plot(endpoint.horizon_min, endpoint.bias_mg_dl, marker="o", linewidth=2.5, color="#8172B2")
    plt.xlabel("Prediction horizon (minutes)"); plt.ylabel("Prediction bias (mg/dL)")
    plt.title("Historical parent-checkpoint endpoint bias"); save("prediction_bias_vs_horizon.png")

    pp = per_patient[(per_patient.metric_scope == "endpoint") & (per_patient.horizon_min == 120)]
    plt.figure(figsize=(8, 5)); sns.boxplot(data=pp, y="mae_mg_dl", color="#4C72B0"); sns.stripplot(data=pp, y="mae_mg_dl", color="black", size=7)
    plt.ylabel("Per-patient 120-minute endpoint MAE (mg/dL)"); plt.xlabel("")
    plt.title("Historical parent-checkpoint held-out patients"); save("per_patient_mae_distribution.png")

    fig, axes = plt.subplots(2, 4, figsize=(16, 8)); axes = axes.ravel()
    for index, name in enumerate(PARAMS):
        sns.histplot(parameters[name], bins=35, kde=True, ax=axes[index], color="#4C72B0")
        axes[index].set_title(name); axes[index].set_xlabel("Predicted value")
    axes[-1].axis("off"); fig.suptitle("Historical parent-checkpoint held-out parameter distributions", y=1.01)
    plt.tight_layout(); fig.savefig(FIGURES / "physiological_parameter_distributions.png", dpi=300, bbox_inches="tight"); plt.close(fig)

    plt.figure(figsize=(8, 7)); sns.heatmap(pearson, annot=True, fmt=".2f", cmap="vlag", center=0, vmin=-1, vmax=1, square=True)
    plt.title("Historical parent-checkpoint Pearson correlations"); save("parameter_correlation_heatmap.png")

    hourly = parameters.assign(hour=parameters.origin.dt.hour).groupby("hour")[PARAMS].mean()
    normalized = (np.log(hourly) - np.log(LOWER)) / (np.log(UPPER) - np.log(LOWER))
    plt.figure(figsize=(11, 6))
    for name in PARAMS: plt.plot(normalized.index, normalized[name], marker="o", label=name)
    plt.xlabel("Forecast-origin hour (simulation-local)"); plt.ylabel("Mean log-bound fraction")
    plt.xticks(range(0, 24, 2)); plt.legend(ncol=4, fontsize=10)
    plt.title("Historical parent-checkpoint parameter variation by time of day"); save("parameter_variation_by_time_of_day.png")

    episode = predictions.groupby(["dataset", "patient_id", "origin"], as_index=False).agg(
        trajectory_mae=("absolute_error", "mean")
    ).sort_values("trajectory_mae")
    selected = []
    for label, quantile in [("good (p10)", .10), ("median (p50)", .50), ("poor (p90)", .90)]:
        target = episode.trajectory_mae.quantile(quantile)
        row = episode.iloc[(episode.trajectory_mae - target).abs().argmin()]
        selected.append((label, row))
    fig, axes = plt.subplots(1, 3, figsize=(18, 5), sharey=True)
    selection_records = []
    for ax, (label, row) in zip(axes, selected):
        group = predictions[(predictions.dataset == row.dataset) & (predictions.patient_id == row.patient_id) & (predictions.origin == row.origin)]
        ax.plot(group.horizon_min, group.observed_mg_dl, label="Actual", linewidth=2.5)
        ax.plot(group.horizon_min, group.gru_hovorka, label="GRU–Hovorka", linewidth=2.5)
        ax.set_title(f"{label}\n{row.patient_id}, MAE={row.trajectory_mae:.1f}")
        ax.set_xlabel("Minutes after origin")
        selection_records.append({"criterion": label, **row.to_dict()})
    axes[0].set_ylabel("Glucose (mg/dL)"); axes[-1].legend()
    fig.suptitle("Representative historical parent-checkpoint held-out episodes", y=1.03)
    plt.tight_layout(); fig.savefig(FIGURES / "representative_actual_vs_predicted.png", dpi=300, bbox_inches="tight"); plt.close(fig)
    pd.DataFrame(selection_records).to_csv(RESULTS / "representative_episode_selection.csv", index=False)

    source_48h = PREDICTION_ROOT / "results/basal_diagnostics/PadovaBaseline-adult-004-202701040000.png"
    if source_48h.exists():
        shutil.copy2(source_48h, FIGURES / "actual_vs_simulated_48h_saved_pilot.png")


def main() -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    FIGURES.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    environment = save_environment()
    dataset = audit_dataset()
    predictions, ranges = analyze_parent_forecasts()
    parameters, pearson = analyze_parameters()
    long_term = long_term_and_optimizer()
    make_figures(predictions, ranges, parameters, pearson, long_term)
    summary = {
        "phase": 0,
        "status": "audit_complete_current_checkpoint_evaluation_blocked",
        "current_checkpoint_sha256": CURRENT_CHECKPOINT_SHA,
        "current_checkpoint_expected_dataset_sha256": EXPECTED_DATASET_SHA,
        "available_dataset_sha256": AVAILABLE_DATASET_SHA,
        "strict_current_checkpoint_forecast_evaluation_completed": False,
        "block_reason": "Exact checkpoint-compatible dataset is not locally available; strict compatibility check was not bypassed.",
        "historical_parent_forecast_artifacts_analyzed": True,
        "historical_parent_checkpoint_sha256": PARENT_CHECKPOINT_SHA,
        "saved_current_checkpoint_long_term_pilot_analyzed": True,
        "dataset_shape": dataset["shape"],
        "git_commit": environment["git_commit"],
    }
    (RESULTS / "baseline_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
