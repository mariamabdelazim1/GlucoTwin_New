#!/usr/bin/env python3
"""Phase 0.5 evaluation of the protected current checkpoint.

The only relaxed condition is the specifically authorized expected/actual
dataset SHA-256 pair. Production code and integrity checks are not modified.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import torch


HERE = Path(__file__).resolve()
PHASE_ROOT = HERE.parents[1]
PREDICTION_ROOT = HERE.parents[3]
REPO_ROOT = HERE.parents[5]
RESULTS = PHASE_ROOT / "results"
FIGURES = PHASE_ROOT / "figures"
LOGS = PHASE_ROOT / "logs"
ATTEMPTS = REPO_ROOT.parent / "attempts"
CHECKPOINT = PREDICTION_ROOT / "baseline/model.pt"
DATASET = PREDICTION_ROOT / "model_ready_5min.parquet"
EXPECTED_CHECKPOINT_SHA = "0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac"
EXPECTED_DATASET_SHA = "95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d"
AUTHORIZED_DATASET_SHA = "21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017"
PARENT_CHECKPOINT_SHA = "23a2bbde9b576ed116ae69c1e08fe2877a9bbabcbd30b847c71f32858157d553"
RESULT_LABEL = "Current checkpoint evaluated on the available research dataset under an authorized dataset-hash override."
HORIZONS = [5, 30, 60, 120]
LONG_HOURS = [2, 4, 6, 12, 24, 48]
RANGES = ["<54", "54-<70", "70-180", ">180-250", ">250"]

sys.path.insert(0, str(PREDICTION_ROOT))
import final_model_adapter as adapter  # noqa: E402
from bolus_optimization.physiology import (  # noqa: E402
    initialize_state, physiological_inputs_from_frame, predict_from_state,
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=REPO_ROOT, text=True).strip()


def json_write(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2, default=str) + "\n", encoding="utf-8")


def authorized_load():
    loaded = adapter.load_final_model(CHECKPOINT, expected_sha256=EXPECTED_CHECKPOINT_SHA)
    actual = sha256(DATASET)
    expected = str(loaded.checkpoint["data_sha256"])
    if expected != EXPECTED_DATASET_SHA or actual != AUTHORIZED_DATASET_SHA:
        raise ValueError(
            "Dataset override is authorized only for the recorded expected/actual hash pair: "
            f"expected={expected}, actual={actual}"
        )
    strict_error = None
    try:
        adapter.verify_dataset(DATASET, loaded.checkpoint)
    except ValueError as error:
        strict_error = str(error)
    if strict_error is None:
        raise RuntimeError("Authorized mismatch path expected strict verification to reject the dataset")
    return loaded, strict_error


def checkpoint_split_map(checkpoint) -> dict[tuple[str, str], str]:
    result = {}
    for key, split in checkpoint["patient_splits"].items():
        dataset, patient = key.strip("()").replace("'", "").split(", ", 1)
        result[(dataset, patient)] = split
    return result


def load_and_validate(loaded, strict_error: str) -> tuple[pd.DataFrame, dict]:
    frame = pd.read_parquet(DATASET)
    frame["timestamp"] = pd.to_datetime(frame["timestamp"])
    frame["cgm_measurement_timestamp"] = pd.to_datetime(frame["cgm_measurement_timestamp"])
    required = ["dataset", "patient_id", "split", "timestamp", *adapter.FEATURES,
                "consumed_carbs_g", "source_minute_count", "cgm_measurement_timestamp"]
    missing = sorted(set(required) - set(frame.columns))
    if missing:
        raise ValueError(f"Missing required columns: {missing}")
    frame = frame.sort_values(["dataset", "patient_id", "timestamp"]).reset_index(drop=True)
    features = list(adapter.FEATURES)
    if features != ["cgm_mg_dl", "basal_rate_u_per_hour", "bolus_u", "carbs_g"]:
        raise ValueError(f"Unexpected feature order: {features}")
    if frame[required].isna().any().any():
        raise ValueError("Missing values in required data")
    if not np.isfinite(frame[features + ["consumed_carbs_g"]].to_numpy()).all():
        raise ValueError("Nonfinite model or physiological input")
    if (frame[["basal_rate_u_per_hour", "bolus_u", "carbs_g", "consumed_carbs_g"]] < 0).any().any():
        raise ValueError("Negative therapy or carbohydrate input")
    if (frame["cgm_mg_dl"] <= 0).any():
        raise ValueError("Nonpositive CGM")
    if frame.duplicated(["dataset", "patient_id", "timestamp"]).any():
        raise ValueError("Duplicate patient timestamps")

    patient_rows = frame[["dataset", "patient_id", "split"]].drop_duplicates()
    if patient_rows.duplicated(["dataset", "patient_id"]).any():
        raise ValueError("Patient crosses splits")
    observed_splits = {(r.dataset, r.patient_id): r.split for r in patient_rows.itertuples()}
    expected_splits = checkpoint_split_map(loaded.checkpoint)
    if observed_splits != expected_splits:
        raise ValueError("Dataset patient splits differ from checkpoint metadata")

    diffs = frame.groupby(["dataset", "patient_id"], sort=False)["timestamp"].diff()
    if (diffs.dropna() != pd.Timedelta(minutes=5)).any():
        raise ValueError("Non-five-minute timestamp gap")
    partial = frame[frame["source_minute_count"] != 5].copy()
    test_partial = partial[partial["split"] == "testing"]
    if len(test_partial):
        raise ValueError("Partial source interval enters the test benchmark")

    checkpoint_mean = loaded.checkpoint["state_dict"]["mean"].numpy()
    checkpoint_scale = loaded.checkpoint["state_dict"]["scale"].numpy()
    if checkpoint_mean.shape != (4,) or checkpoint_scale.shape != (4,) or (checkpoint_scale <= 0).any():
        raise ValueError("Invalid checkpoint normalization")
    test_values = frame.loc[frame.split == "testing", features].to_numpy(np.float64)
    z = (test_values - checkpoint_mean) / checkpoint_scale

    alias_checks = {
        "CGM_equals_cgm_mg_dl": bool(np.array_equal(frame.CGM.to_numpy(), frame.cgm_mg_dl.to_numpy())),
        "CarbSize_equals_carbs_g": bool(np.array_equal(frame.CarbSize.to_numpy(), frame.carbs_g.to_numpy())),
        "Basal_equals_basal_u": bool(np.array_equal(frame.Basal.to_numpy(), frame.basal_u.to_numpy())),
        "TotalBolus_equals_bolus_u": bool(np.array_equal(frame.TotalBolusInsulinDelivered.to_numpy(), frame.bolus_u.to_numpy())),
        "basal_interval_conversion_max_abs_error_u": float(
            np.max(np.abs(frame.basal_u.to_numpy() - frame.basal_rate_u_per_hour.to_numpy() * frame.source_minute_count.to_numpy() / 60))
        ),
        "announced_carbs_total_g": float(frame.carbs_g.sum()),
        "consumed_carbs_total_g": float(frame.consumed_carbs_g.sum()),
        "rows_where_announced_differs_from_consumed": int((frame.carbs_g != frame.consumed_carbs_g).sum()),
    }

    cleaned = ATTEMPTS / "GlucoTwin_2LSTMs/model_ready_5min_cleaned.parquet"
    cleaned_evidence = {"path": str(cleaned), "exists": cleaned.exists()}
    if cleaned.exists():
        clean_frame = pd.read_parquet(cleaned)
        common = list(clean_frame.columns)
        cleaned_evidence.update({
            "sha256": sha256(cleaned),
            "shape": list(clean_frame.shape),
            "current_shape": list(frame.shape),
            "columns": common,
            "common_columns_exactly_equal_in_value_and_order": bool(frame[common].equals(clean_frame[common])),
            "interpretation": "Supports a schema/serialization explanation, but does not prove identity with the unavailable checkpoint-recorded file.",
        })

    compatibility = {
        "result_label": RESULT_LABEL,
        "status": "compatible_for_declared_benchmark_under_authorized_hash_override",
        "strict_production_check_result": "rejected_as_expected",
        "strict_error": strict_error,
        "expected_dataset_sha256": EXPECTED_DATASET_SHA,
        "actual_dataset_sha256": sha256(DATASET),
        "override_scope": "dataset file hash only",
        "checkpoint_sha256": loaded.checkpoint_sha256,
        "required_columns_present": not missing,
        "feature_order": features,
        "feature_units": {
            "cgm_mg_dl": "mg/dL", "basal_rate_u_per_hour": "U/hour",
            "bolus_u": "U per five-minute interval", "carbs_g": "announced g per five-minute interval",
            "consumed_carbs_g": "consumed g per five-minute interval",
        },
        "shape": list(frame.shape),
        "patient_split_counts": patient_rows.split.value_counts().sort_index().to_dict(),
        "patient_splits_exactly_match_checkpoint": observed_splits == expected_splits,
        "duplicate_patient_timestamps": 0,
        "non_five_minute_gaps": 0,
        "missing_required_values": 0,
        "invalid_required_values": 0,
        "partial_source_intervals": int(len(partial)),
        "partial_source_interval_records": partial[["dataset", "patient_id", "split", "timestamp", "source_minute_count"]].to_dict("records"),
        "partial_intervals_in_test": int(len(test_partial)),
        "eligibility_handling": "source_minute_count must equal 5; the single partial terminal validation row is excluded and never enters test evaluation",
        "checkpoint_normalization": {
            "mean": checkpoint_mean.tolist(), "scale": checkpoint_scale.tolist(),
            "test_standardized_abs_max_by_feature": dict(zip(features, np.max(np.abs(z), axis=0).tolist())),
            "test_standardized_p99_abs_by_feature": dict(zip(features, np.percentile(np.abs(z), 99, axis=0).tolist())),
            "finite": bool(np.isfinite(z).all()),
        },
        "timestamp_semantics": "timezone-naive simulator-local start of [t,t+5min)",
        "sensor_measurement_age_minutes": {
            "minimum": float(((frame.timestamp - frame.cgm_measurement_timestamp) / pd.Timedelta(minutes=1)).min()),
            "maximum": float(((frame.timestamp - frame.cgm_measurement_timestamp) / pd.Timedelta(minutes=1)).max()),
        },
        "alias_and_unit_checks": alias_checks,
        "archived_cleaned_dataset_evidence": cleaned_evidence,
        "leakage_assessment": {
            "patient_overlap_across_splits": False,
            "future_cgm_used_as_input": False,
            "overlapping_history_between_adjacent_episodes": True,
            "scenario_a_uses_recorded_future_therapy_and_announced_meals": True,
            "scenario_b_uses_no_new_post_origin_bolus_or_carbohydrate_events": True,
        },
    }
    return frame, compatibility


def build_forecast_arrays(frame: pd.DataFrame):
    histories, future_a, future_b, targets, records = [], [], [], [], []
    excluded = []
    for (dataset, patient), group in frame[frame.split == "testing"].groupby(["dataset", "patient_id"], sort=True):
        group = group.reset_index(drop=True)
        values = group[list(adapter.FEATURES)].to_numpy(np.float32)
        origins = np.arange(adapter.HISTORY, len(group) - adapter.HORIZON, adapter.HORIZON)
        for index in origins:
            window = group.iloc[index - adapter.HISTORY:index + adapter.HORIZON + 1]
            if not window.source_minute_count.eq(5).all():
                excluded.append({"dataset": dataset, "patient_id": patient, "origin": group.timestamp.iloc[index], "reason": "partial_source_interval"})
                continue
            histories.append(values[index - adapter.HISTORY:index + 1])
            known = values[index:index + adapter.HORIZON, 1:].copy()
            deployment = known.copy()
            deployment[1:, 1:] = 0.0
            future_a.append(known)
            future_b.append(deployment)
            targets.append(values[index + 1:index + adapter.HORIZON + 1, 0])
            records.append({"dataset": dataset, "patient_id": patient, "origin": group.timestamp.iloc[index]})
    return (
        torch.from_numpy(np.stack(histories)), torch.from_numpy(np.stack(future_a)),
        torch.from_numpy(np.stack(future_b)), torch.from_numpy(np.stack(targets)),
        pd.DataFrame(records), pd.DataFrame(excluded, columns=["dataset", "patient_id", "origin", "reason"]),
    )


@torch.inference_mode()
def run_forecasts(loaded, histories, future_a, future_b, targets, records, batch_size=2048):
    rows, parameter_frames = [], []
    for start in range(0, len(histories), batch_size):
        stop = min(start + batch_size, len(histories))
        history = histories[start:stop]
        theta = adapter.predict_parameters(loaded, history)
        pred_a = adapter.simulate(history, future_a[start:stop], theta, 70.0, 5)
        pred_b = adapter.simulate(history, future_b[start:stop], theta, 70.0, 5)
        if not torch.isfinite(pred_a).all() or not torch.isfinite(pred_b).all():
            raise RuntimeError(f"Nonfinite forecast in batch {start}:{stop}")
        meta = records.iloc[start:stop].reset_index(drop=True)
        params = pd.DataFrame(theta.numpy(), columns=adapter.PARAM_NAMES)
        parameter_frames.append(pd.concat([meta, params], axis=1))
        observed = targets[start:stop].numpy()
        for scenario, prediction in [("known_future_inputs", pred_a.numpy()), ("deployment_no_new_events", pred_b.numpy())]:
            n = stop - start
            part = pd.DataFrame({
                "dataset": np.repeat(meta.dataset.to_numpy(), adapter.HORIZON),
                "patient_id": np.repeat(meta.patient_id.to_numpy(), adapter.HORIZON),
                "origin": np.repeat(meta.origin.to_numpy(), adapter.HORIZON),
                "horizon_min": np.tile(np.arange(1, adapter.HORIZON + 1) * 5, n),
                "observed_mg_dl": observed.reshape(-1),
                "predicted_mg_dl": prediction.reshape(-1),
                "scenario": scenario,
            })
            part["forecast_timestamp"] = pd.to_datetime(part.origin) + pd.to_timedelta(part.horizon_min, unit="m")
            rows.append(part)
        print(f"forecast batch {start}:{stop}", flush=True)
    return pd.concat(rows, ignore_index=True), pd.concat(parameter_frames, ignore_index=True)


def metrics(frame: pd.DataFrame) -> dict:
    error = frame.predicted_mg_dl.to_numpy(np.float64) - frame.observed_mg_dl.to_numpy(np.float64)
    absolute = np.abs(error)
    return {
        "mae_mg_dl": float(absolute.mean()), "rmse_mg_dl": float(np.sqrt(np.mean(error ** 2))),
        "bias_mg_dl": float(error.mean()), "median_absolute_error_mg_dl": float(np.median(absolute)),
        "p90_absolute_error_mg_dl": float(np.percentile(absolute, 90)),
        "p95_absolute_error_mg_dl": float(np.percentile(absolute, 95)),
        "observations": int(len(frame)), "episodes": int(frame[["dataset", "patient_id", "origin"]].drop_duplicates().shape[0]),
        "patients": int(frame.patient_id.nunique()),
    }


def patient_bootstrap(frame: pd.DataFrame, seed: int) -> tuple[float, float, float]:
    values = frame.assign(ae=(frame.predicted_mg_dl - frame.observed_mg_dl).abs()).groupby("patient_id").ae.mean().to_numpy()
    rng = np.random.default_rng(seed)
    draws = values[rng.integers(0, len(values), size=(10000, len(values)))].mean(axis=1)
    return float(values.mean()), float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))


def summarize_forecasts(predictions: pd.DataFrame):
    summary, per_patient, ranges, detection = [], [], [], []
    for scenario in sorted(predictions.scenario.unique()):
        scenario_frame = predictions[predictions.scenario == scenario]
        for horizon in HORIZONS:
            for scope, subset in [
                ("endpoint", scenario_frame[scenario_frame.horizon_min == horizon]),
                ("trajectory", scenario_frame[scenario_frame.horizon_min <= horizon]),
            ]:
                m = metrics(subset)
                macro, low, high = patient_bootstrap(subset, 42 + horizon + (0 if scope == "endpoint" else 1000))
                summary.append({"scenario": scenario, "scope": scope, "horizon_min": horizon, **m,
                                "macro_patient_mae_mg_dl": macro, "patient_bootstrap_ci95_low": low,
                                "patient_bootstrap_ci95_high": high, "result_label": RESULT_LABEL})
                for patient, group in subset.groupby("patient_id"):
                    per_patient.append({"scenario": scenario, "scope": scope, "horizon_min": horizon,
                                        "patient_id": patient, **metrics(group), "result_label": RESULT_LABEL})

            endpoint = scenario_frame[scenario_frame.horizon_min == horizon].copy()
            endpoint["range"] = np.select(
                [endpoint.observed_mg_dl < 54, endpoint.observed_mg_dl < 70,
                 endpoint.observed_mg_dl <= 180, endpoint.observed_mg_dl <= 250],
                RANGES[:-1], default=RANGES[-1],
            )
            for label in RANGES:
                group = endpoint[endpoint["range"] == label]
                ranges.append({"scenario": scenario, "horizon_min": horizon, "glucose_range": label,
                               **metrics(group), "result_label": RESULT_LABEL})
            for event, threshold, actual, predicted in [
                ("hypoglycemia", 70, endpoint.observed_mg_dl < 70, endpoint.predicted_mg_dl < 70),
                ("hyperglycemia", 180, endpoint.observed_mg_dl > 180, endpoint.predicted_mg_dl > 180),
            ]:
                tp = int((actual & predicted).sum()); tn = int((~actual & ~predicted).sum())
                fp = int((~actual & predicted).sum()); fn = int((actual & ~predicted).sum())
                safe = lambda n, d: float(n / d) if d else math.nan
                precision = safe(tp, tp + fp); recall = safe(tp, tp + fn)
                detection.append({
                    "scenario": scenario, "horizon_min": horizon, "event": event, "threshold_mg_dl": threshold,
                    "recall": recall, "precision": precision, "specificity": safe(tn, tn + fp),
                    "f1": safe(2 * precision * recall, precision + recall),
                    "false_positive_rate": safe(fp, fp + tn), "false_negative_rate": safe(fn, fn + tp),
                    "true_positive": tp, "true_negative": tn, "false_positive": fp, "false_negative": fn,
                    "observations": len(endpoint), "result_label": RESULT_LABEL,
                })
    summary = pd.DataFrame(summary); per_patient = pd.DataFrame(per_patient)
    ranges = pd.DataFrame(ranges); detection = pd.DataFrame(detection)
    summary.to_csv(RESULTS / "forecast_metrics.csv", index=False)
    per_patient.to_csv(RESULTS / "per_patient_metrics.csv", index=False)
    ranges.to_csv(RESULTS / "glucose_range_metrics.csv", index=False)
    detection.to_csv(RESULTS / "event_detection_metrics.csv", index=False)
    comparison_rows = []
    for scope in ["endpoint", "trajectory"]:
        for horizon in HORIZONS:
            selected = summary[(summary.scope == scope) & (summary.horizon_min == horizon)].set_index("scenario")
            known = selected.loc["known_future_inputs"]
            deployment = selected.loc["deployment_no_new_events"]
            comparison_rows.append({
                "scope": scope, "horizon_min": horizon,
                "known_input_mae_mg_dl": known.mae_mg_dl,
                "deployment_mae_mg_dl": deployment.mae_mg_dl,
                "mae_change_deployment_minus_known": deployment.mae_mg_dl - known.mae_mg_dl,
                "known_input_rmse_mg_dl": known.rmse_mg_dl,
                "deployment_rmse_mg_dl": deployment.rmse_mg_dl,
                "rmse_change_deployment_minus_known": deployment.rmse_mg_dl - known.rmse_mg_dl,
                "known_input_bias_mg_dl": known.bias_mg_dl,
                "deployment_bias_mg_dl": deployment.bias_mg_dl,
                "result_label": RESULT_LABEL,
            })
    pd.DataFrame(comparison_rows).to_csv(RESULTS / "scenario_comparison.csv", index=False)
    return summary, per_patient, ranges, detection


def summarize_parameters(parameters: pd.DataFrame):
    lower = np.asarray(adapter.LOWER); upper = np.asarray(adapter.UPPER)
    rows = []
    for index, name in enumerate(adapter.PARAM_NAMES):
        values = parameters[name].to_numpy(np.float64)
        fractions = (np.log(values) - np.log(lower[index])) / (np.log(upper[index]) - np.log(lower[index]))
        patient_means = parameters.groupby("patient_id")[name].mean().to_numpy()
        patient_vars = parameters.groupby("patient_id")[name].var(ddof=0).to_numpy()
        rows.append({
            "parameter": name, "lower_bound": lower[index], "upper_bound": upper[index],
            "minimum": values.min(), "maximum": values.max(), "mean": values.mean(),
            "median": np.median(values), "standard_deviation": values.std(ddof=1),
            "near_lower_percent": 100 * np.mean(fractions <= .01),
            "near_upper_percent": 100 * np.mean(fractions >= .99),
            "within_patient_sd_rms": np.sqrt(patient_vars.mean()),
            "between_patient_sd_of_means": patient_means.std(ddof=1),
            "episodes": len(values), "patients": parameters.patient_id.nunique(), "result_label": RESULT_LABEL,
        })
    stats = pd.DataFrame(rows); stats.to_csv(RESULTS / "parameter_statistics.csv", index=False)
    correlation_rows = []
    for method in ["pearson", "spearman"]:
        matrix = parameters[list(adapter.PARAM_NAMES)].corr(method=method)
        for left in adapter.PARAM_NAMES:
            for right in adapter.PARAM_NAMES:
                correlation_rows.append({"scope": "all_episodes", "patient_id": "ALL", "method": method,
                                         "parameter_1": left, "parameter_2": right,
                                         "correlation": matrix.loc[left, right], "result_label": RESULT_LABEL})
        for patient, group in parameters.groupby("patient_id"):
            matrix = group[list(adapter.PARAM_NAMES)].corr(method=method)
            for left in adapter.PARAM_NAMES:
                for right in adapter.PARAM_NAMES:
                    correlation_rows.append({"scope": "within_patient", "patient_id": patient, "method": method,
                                             "parameter_1": left, "parameter_2": right,
                                             "correlation": matrix.loc[left, right], "result_label": RESULT_LABEL})
    correlations = pd.DataFrame(correlation_rows)
    correlations.to_csv(RESULTS / "parameter_correlations.csv", index=False)
    return stats, correlations


@torch.inference_mode()
def long_term_evaluation(frame: pd.DataFrame, loaded, stride=7 * 288, batch_size=32):
    definitions, histories, glucose_histories, input_histories, futures, targets = [], [], [], [], [], []
    excluded = []
    for (dataset, patient), group in frame[frame.split == "testing"].groupby(["dataset", "patient_id"], sort=True):
        group = group.reset_index(drop=True)
        features = group[list(adapter.FEATURES)].to_numpy(np.float32)
        for index in np.arange(adapter.HISTORY, len(group) - 576, stride):
            used = group.iloc[index - adapter.HISTORY:index + 577]
            if not used.source_minute_count.eq(5).all():
                excluded.append({"dataset": dataset, "patient_id": patient, "origin": group.timestamp.iloc[index], "reason": "partial_source_interval"})
                continue
            histories.append(features[index - adapter.HISTORY:index + 1])
            replay = group.iloc[index - 72:index]
            glucose_histories.append(group.cgm_mg_dl.iloc[index - 72:index + 1].to_numpy(np.float32))
            input_histories.append(physiological_inputs_from_frame(replay).numpy())
            future_frame = group.iloc[index:index + 576]
            futures.append(physiological_inputs_from_frame(future_frame).numpy())
            targets.append(group.cgm_mg_dl.iloc[index + 1:index + 577].to_numpy(np.float32))
            definitions.append({"dataset": dataset, "patient_id": patient, "origin": group.timestamp.iloc[index],
                                "forecast_end": group.timestamp.iloc[index + 576]})
    histories = torch.from_numpy(np.stack(histories)); glucose_histories = torch.from_numpy(np.stack(glucose_histories))
    input_histories = torch.from_numpy(np.stack(input_histories)); futures = torch.from_numpy(np.stack(futures))
    targets = np.stack(targets); definitions = pd.DataFrame(definitions)
    rows = []
    for start in range(0, len(histories), batch_size):
        stop = min(start + batch_size, len(histories))
        theta = adapter.predict_parameters(loaded, histories[start:stop])
        initial = initialize_state(glucose_histories[start:stop], input_histories[start:stop], theta, 70.0, 5)
        if not initial.validity.all_valid:
            raise RuntimeError(f"Long-term initialization failure: {initial.validity.failures}")
        prediction = predict_from_state(initial.state, theta, futures[start:stop], 70.0, 5)
        if not prediction.validity.all_valid or not torch.isfinite(prediction.glucose_mg_dl).all():
            raise RuntimeError(f"Long-term simulation failure: {prediction.validity.failures}")
        meta = definitions.iloc[start:stop].reset_index(drop=True); n = stop - start
        part = pd.DataFrame({
            "dataset": np.repeat(meta.dataset.to_numpy(), 576), "patient_id": np.repeat(meta.patient_id.to_numpy(), 576),
            "origin": np.repeat(meta.origin.to_numpy(), 576), "horizon_min": np.tile(np.arange(1, 577) * 5, n),
            "observed_mg_dl": targets[start:stop].reshape(-1),
            "predicted_mg_dl": prediction.glucose_mg_dl.numpy().reshape(-1),
        })
        part["forecast_timestamp"] = pd.to_datetime(part.origin) + pd.to_timedelta(part.horizon_min, unit="m")
        rows.append(part); print(f"long-term batch {start}:{stop}", flush=True)
    predictions = pd.concat(rows, ignore_index=True)
    metrics_rows = []
    for hours in LONG_HOURS:
        minutes = hours * 60
        for scope, subset in [
            ("endpoint", predictions[predictions.horizon_min == minutes]),
            ("trajectory", predictions[predictions.horizon_min <= minutes]),
        ]:
            m = metrics(subset); macro, low, high = patient_bootstrap(subset, 4200 + hours + (100 if scope == "trajectory" else 0))
            metrics_rows.append({"horizon_hours": hours, "scope": scope, **m,
                                 "macro_patient_mae_mg_dl": macro, "patient_bootstrap_ci95_low": low,
                                 "patient_bootstrap_ci95_high": high, "result_label": RESULT_LABEL})
    metrics_frame = pd.DataFrame(metrics_rows)
    predictions.to_parquet(RESULTS / "long_term_predictions.parquet", index=False)
    definitions.to_csv(RESULTS / "long_term_episode_ids.csv", index=False)
    pd.DataFrame(excluded, columns=["dataset", "patient_id", "origin", "reason"]).to_csv(
        RESULTS / "long_term_exclusions.csv", index=False
    )
    metrics_frame.to_csv(RESULTS / "long_term_metrics.csv", index=False)
    return predictions, definitions, metrics_frame


def parent_comparison(predictions: pd.DataFrame, current_metrics: pd.DataFrame):
    parent_path = ATTEMPTS / "GlucoTwin_GRU_Hovorka/results/test/predictions.csv"
    parent = pd.read_csv(parent_path, parse_dates=["origin"])
    current = predictions[predictions.scenario == "known_future_inputs"].copy()
    keys = ["dataset", "patient_id", "origin", "horizon_min"]
    merged = current.merge(parent, on=keys, how="inner", suffixes=("_current", "_parent"))
    actual_match = bool(np.allclose(merged.observed_mg_dl_current, merged.observed_mg_dl_parent, rtol=0, atol=1e-6))
    rows = []
    for horizon in HORIZONS:
        c = current[current.horizon_min == horizon]
        p = parent[parent.horizon_min == horizon].rename(columns={"gru_hovorka": "predicted_mg_dl"})
        p["observed_mg_dl"] = p["observed_mg_dl"]
        cm = metrics(c); pm = metrics(p)
        rows.append({"horizon_min": horizon, "current_mae_mg_dl": cm["mae_mg_dl"], "parent_mae_mg_dl": pm["mae_mg_dl"],
                     "mae_change_current_minus_parent": cm["mae_mg_dl"] - pm["mae_mg_dl"],
                     "current_rmse_mg_dl": cm["rmse_mg_dl"], "parent_rmse_mg_dl": pm["rmse_mg_dl"],
                     "matched_rows": len(merged[merged.horizon_min == horizon]), "actual_values_match": actual_match,
                     "current_checkpoint_sha256": EXPECTED_CHECKPOINT_SHA, "parent_checkpoint_sha256": PARENT_CHECKPOINT_SHA})
    result = pd.DataFrame(rows); result.to_csv(RESULTS / "parent_current_comparison.csv", index=False)
    return result


def make_figures(predictions, forecast_metrics, per_patient, ranges, detection, parameters, correlations,
                 long_predictions, long_metrics):
    sns.set_theme(style="whitegrid", context="talk")
    def save(name):
        plt.tight_layout(); plt.savefig(FIGURES / name, dpi=300, bbox_inches="tight"); plt.close()
    endpoint = forecast_metrics[forecast_metrics.scope == "endpoint"]
    plt.figure(figsize=(8, 5)); sns.lineplot(endpoint, x="horizon_min", y="mae_mg_dl", hue="scenario", marker="o")
    plt.ylabel("Endpoint MAE (mg/dL)"); plt.xlabel("Horizon (minutes)"); save("forecast_mae_vs_horizon.png")
    plt.figure(figsize=(8, 5)); sns.lineplot(endpoint, x="horizon_min", y="mae_mg_dl", hue="scenario", marker="o")
    plt.ylabel("Endpoint MAE (mg/dL)"); plt.xlabel("Horizon (minutes)"); plt.title("Known inputs vs no-new-events deployment scenario"); save("known_vs_deployment.png")
    trajectory = long_metrics[long_metrics.scope == "trajectory"]
    plt.figure(figsize=(8, 5)); plt.plot(trajectory.horizon_hours, trajectory.mae_mg_dl, marker="o")
    plt.xlabel("Horizon (hours)"); plt.ylabel("Cumulative trajectory MAE (mg/dL)"); save("long_term_open_loop_mae.png")
    hypo = detection[detection.event == "hypoglycemia"]
    plt.figure(figsize=(8, 5)); sns.lineplot(hypo, x="horizon_min", y="recall", hue="scenario", marker="o")
    plt.ylim(0, 1); plt.ylabel("Hypoglycemia recall (<70)"); plt.xlabel("Horizon (minutes)"); save("hypoglycemia_recall_vs_horizon.png")
    known_ranges = ranges[ranges.scenario == "known_future_inputs"].pivot(index="glucose_range", columns="horizon_min", values="mae_mg_dl").reindex(RANGES)
    plt.figure(figsize=(9, 5.5)); sns.heatmap(known_ranges, annot=True, fmt=".1f", cmap="mako")
    plt.xlabel("Horizon (minutes)"); plt.ylabel("Observed glucose range"); save("error_across_glucose_ranges.png")
    fig, axes = plt.subplots(2, 4, figsize=(16, 8)); axes = axes.ravel()
    for idx, name in enumerate(adapter.PARAM_NAMES): sns.histplot(parameters[name], bins=40, kde=True, ax=axes[idx]); axes[idx].set_title(name)
    axes[-1].axis("off"); plt.tight_layout(); fig.savefig(FIGURES / "parameter_distributions.png", dpi=300, bbox_inches="tight"); plt.close(fig)
    corr = correlations[(correlations.scope == "all_episodes") & (correlations.method == "pearson")].pivot(index="parameter_1", columns="parameter_2", values="correlation")
    plt.figure(figsize=(8, 7)); sns.heatmap(corr, annot=True, fmt=".2f", cmap="vlag", center=0, vmin=-1, vmax=1, square=True); save("parameter_correlation_heatmap.png")
    pp = per_patient[(per_patient.scope == "endpoint") & (per_patient.horizon_min == 120)]
    plt.figure(figsize=(10, 5)); sns.barplot(pp, x="patient_id", y="mae_mg_dl", hue="scenario"); plt.xticks(rotation=35, ha="right"); save("per_patient_performance.png")
    known = predictions[predictions.scenario == "known_future_inputs"].copy(); known["ae"] = (known.predicted_mg_dl - known.observed_mg_dl).abs()
    episodes = known.groupby(["dataset", "patient_id", "origin"], as_index=False).ae.mean().sort_values("ae")
    fig, axes = plt.subplots(1, 3, figsize=(18, 5), sharey=True)
    for ax, q, label in zip(axes, [.1, .5, .9], ["good", "median", "poor"]):
        target = episodes.ae.quantile(q); row = episodes.iloc[(episodes.ae - target).abs().argmin()]
        group = known[(known.patient_id == row.patient_id) & (known.origin == row.origin)]
        ax.plot(group.horizon_min, group.observed_mg_dl, label="Actual"); ax.plot(group.horizon_min, group.predicted_mg_dl, label="Predicted")
        ax.set_title(f"{label}: {row.patient_id}"); ax.set_xlabel("Minutes")
    axes[0].set_ylabel("Glucose (mg/dL)"); axes[-1].legend(); plt.tight_layout(); fig.savefig(FIGURES / "actual_vs_predicted_examples.png", dpi=300, bbox_inches="tight"); plt.close(fig)
    long_episodes = long_predictions.assign(ae=(long_predictions.predicted_mg_dl-long_predictions.observed_mg_dl).abs()).groupby(["dataset","patient_id","origin"],as_index=False).ae.mean().sort_values("ae")
    fig, axes = plt.subplots(1, 3, figsize=(18, 5), sharey=True)
    for ax, q, label in zip(axes, [.1, .5, .9], ["good", "median", "poor"]):
        target = long_episodes.ae.quantile(q); row = long_episodes.iloc[(long_episodes.ae-target).abs().argmin()]
        group = long_predictions[(long_predictions.patient_id==row.patient_id)&(long_predictions.origin==row.origin)]
        ax.plot(group.horizon_min/60,group.observed_mg_dl,label="Actual"); ax.plot(group.horizon_min/60,group.predicted_mg_dl,label="Predicted")
        ax.set_title(f"{label}: {row.patient_id}"); ax.set_xlabel("Hours")
    axes[0].set_ylabel("Glucose (mg/dL)"); axes[-1].legend(); plt.tight_layout(); fig.savefig(FIGURES / "representative_48h_trajectories.png",dpi=300,bbox_inches="tight"); plt.close(fig)


def save_manifests(loaded, compatibility, records, excluded, long_definitions):
    episodes = records.copy(); episodes["episode_id"] = episodes.apply(lambda r: f"{r.dataset}|{r.patient_id}|{pd.Timestamp(r.origin).isoformat()}", axis=1)
    episodes["split"] = "testing"; episodes["history_steps"] = adapter.HISTORY; episodes["horizon_steps"] = adapter.HORIZON
    episodes.to_csv(RESULTS / "evaluation_episodes.csv", index=False)
    excluded.to_csv(RESULTS / "forecast_exclusions.csv", index=False)
    manifest = {
        "result_label": RESULT_LABEL, "created_client_date": "2026-12-14", "seed": 42,
        "repository_commit": git("rev-parse", "HEAD"), "branch": git("branch", "--show-current"),
        "checkpoint_sha256": loaded.checkpoint_sha256, "expected_dataset_sha256": EXPECTED_DATASET_SHA,
        "actual_dataset_sha256": sha256(DATASET), "patient_splits": loaded.checkpoint["patient_splits"],
        "forecast_episode_count": len(episodes), "forecast_patient_count": episodes.patient_id.nunique(),
        "forecast_episode_ids_file": "results/evaluation_episodes.csv",
        "forecast_timestamps_file": "results/forecast_predictions.parquet",
        "long_term_episode_count": len(long_definitions), "long_term_patient_count": long_definitions.patient_id.nunique(),
        "eligibility": ["checkpoint split is testing", "289-row history available", "complete target horizon available", "all source_minute_count values equal 5", "finite nonnegative inputs and positive CGM"],
        "exclusions": {"forecast": excluded.to_dict("records"), "dataset_partial_intervals": compatibility["partial_source_interval_records"]},
        "preprocessing": {"feature_order": list(adapter.FEATURES), "history_steps": adapter.HISTORY, "pooled_gru_steps": 97,
                          "normalization_mean": loaded.checkpoint["state_dict"]["mean"].tolist(),
                          "normalization_scale": loaded.checkpoint["state_dict"]["scale"].tolist()},
        "test_used_for_hyperparameter_selection": False,
    }
    json_write(PHASE_ROOT / "benchmark_manifest.json", manifest)
    metadata = {k: v for k, v in loaded.checkpoint.items() if k != "state_dict"}
    metadata.update({"checkpoint_sha256": loaded.checkpoint_sha256,
                     "state_dict_tensor_shapes": {k: list(v.shape) for k, v in loaded.checkpoint["state_dict"].items()}})
    json_write(PHASE_ROOT / "checkpoint_metadata.json", metadata)


def main():
    started = time.time(); RESULTS.mkdir(parents=True, exist_ok=True); FIGURES.mkdir(parents=True, exist_ok=True); LOGS.mkdir(parents=True, exist_ok=True)
    np.random.seed(42); torch.manual_seed(42); torch.set_num_threads(1)
    loaded, strict_error = authorized_load()
    frame, compatibility = load_and_validate(loaded, strict_error)
    json_write(PHASE_ROOT / "dataset_compatibility.json", compatibility)
    histories, future_a, future_b, targets, records, excluded = build_forecast_arrays(frame)
    predictions, parameters = run_forecasts(loaded, histories, future_a, future_b, targets, records)
    predictions.to_parquet(RESULTS / "forecast_predictions.parquet", index=False)
    parameters.to_parquet(RESULTS / "parameter_predictions.parquet", index=False)
    forecast_metrics, per_patient, ranges, detection = summarize_forecasts(predictions)
    parameter_stats, correlations = summarize_parameters(parameters)
    long_predictions, long_definitions, long_metrics = long_term_evaluation(frame, loaded)
    comparison = parent_comparison(predictions, forecast_metrics)
    save_manifests(loaded, compatibility, records, excluded, long_definitions)
    make_figures(predictions, forecast_metrics, per_patient, ranges, detection, parameters, correlations, long_predictions, long_metrics)
    summary = {
        "result_label": RESULT_LABEL, "status": "complete", "elapsed_seconds": time.time() - started,
        "checkpoint_sha256": loaded.checkpoint_sha256, "dataset_sha256": sha256(DATASET),
        "forecast_episodes": len(records), "forecast_patients": records.patient_id.nunique(),
        "long_term_windows": len(long_definitions), "long_term_patients": long_definitions.patient_id.nunique(),
        "raw_gru_hovorka_evaluated": True, "corrected_predictions_evaluated": False,
        "corrected_prediction_reason": "saved residual selection is disabled and is not part of physiological candidate scoring",
    }
    json_write(RESULTS / "baseline_summary.json", summary)
    json_write(PHASE_ROOT / "environment.json", {
        "python": sys.version, "python_executable": sys.executable, "torch": torch.__version__, "numpy": np.__version__,
        "pandas": pd.__version__, "platform": platform.platform(), "machine": platform.machine(), "cpu_count": os.cpu_count(),
        "git_branch": git("branch", "--show-current"), "git_commit": git("rev-parse", "HEAD"),
        "git_status_at_evaluation": git("status", "--short", "--branch"),
    })
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
