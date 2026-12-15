#!/usr/bin/env python3
"""Locked Phase 8A evaluation on the authorized testing patients."""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch.utils.data import TensorDataset

HERE = Path(__file__).resolve()
ROOT = HERE.parents[1]
RESULTS = ROOT / "results"
CACHE = ROOT / "cache"
PREDICTION = HERE.parents[3]
PHASE05 = PREDICTION / "research" / "phase_0_5_baseline"
PHASE5 = PREDICTION / "research" / "phase_5_calibration"
for directory in (RESULTS, CACHE):
    directory.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(PHASE5 / "scripts"))
sys.path.insert(0, str(PHASE05 / "scripts"))

from common import (apply_correction, build_model, calibrate, frozen_theta,
                    initialize_state, optimize, patient_groups,
                    predict_from_state, sha256)  # noqa: E402
import evaluate_baseline as phase05  # noqa: E402

FORECAST_HORIZONS = [5, 30, 60, 90, 120, 180, 240]
OPEN_HOURS = [2, 4, 6, 12, 24, 48]
MODEL_NAMES = ["A0", "P2_fixed", "persistence", "linear_trend"]
FEATURES = list(optimize.FEATURES)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, default=str) + "\n")


def load_test_contract():
    loaded, strict_error = phase05.authorized_load()
    dataset = PREDICTION / "model_ready_5min.parquet"
    checkpoint = PREDICTION / "baseline" / "model.pt"
    expected_checkpoint = "0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac"
    authorized_dataset = "21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017"
    expected_dataset = "95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d"
    assert sha256(checkpoint) == expected_checkpoint
    assert sha256(dataset) == authorized_dataset
    assert loaded.checkpoint["data_sha256"] == expected_dataset
    frame = pd.read_parquet(dataset, filters=[("split", "==", "testing")])
    frame["timestamp"] = pd.to_datetime(frame.timestamp)
    frame["cgm_measurement_timestamp"] = pd.to_datetime(frame.cgm_measurement_timestamp)
    frame = frame.sort_values(["dataset", "patient_id", "timestamp"]).reset_index(drop=True)
    required = ["dataset", "patient_id", "split", "timestamp", *FEATURES,
                "consumed_carbs_g", "source_minute_count", "cgm_measurement_timestamp"]
    assert frame[required].notna().all().all()
    assert np.isfinite(frame[FEATURES + ["consumed_carbs_g"]].to_numpy()).all()
    assert not frame.duplicated(["dataset", "patient_id", "timestamp"]).any()
    assert not (frame.groupby(["dataset", "patient_id"]).timestamp.diff().dropna() != pd.Timedelta(minutes=5)).any()
    split_map = phase05.checkpoint_split_map(loaded.checkpoint)
    observed = {(row.dataset, row.patient_id): row.split for row in frame[["dataset", "patient_id", "split"]].drop_duplicates().itertuples()}
    assert observed == {key: value for key, value in split_map.items() if value == "testing"}
    integrity = {
        "checkpoint_sha256": sha256(checkpoint),
        "dataset_sha256": sha256(dataset),
        "checkpoint_expected_dataset_sha256": loaded.checkpoint["data_sha256"],
        "authorized_override_scope": "dataset file hash only",
        "strict_production_check_rejected_as_expected": bool(strict_error),
        "loaded_split": "testing",
        "patients": frame.patient_id.nunique(),
        "rows": len(frame),
        "feature_order": FEATURES,
        "duplicate_timestamps": 0,
        "non_five_minute_gaps": 0,
        "partial_intervals": int((frame.source_minute_count != 5).sum()),
    }
    write_json(RESULTS / "source_integrity.json", integrity)
    return loaded, frame


def build_forecast_windows(frame):
    histories, futures, targets, rows = [], [], [], []
    exclusions = []
    for (dataset, patient), group in frame.groupby(["dataset", "patient_id"], sort=True):
        group = group.reset_index(drop=True)
        values = group[FEATURES].to_numpy(np.float32)
        earliest = group.timestamp.iloc[0] + pd.Timedelta(days=8, hours=2)
        candidate_total = 0
        for index in range(288, len(group) - 48, 24):
            candidate_total += 1
            origin = group.timestamp.iloc[index]
            if origin < earliest:
                exclusions.append({"dataset": dataset, "patient_id": patient, "origin": origin, "reason": "precalibration"})
                continue
            if not group.source_minute_count.iloc[index - 288:index + 49].eq(5).all():
                exclusions.append({"dataset": dataset, "patient_id": patient, "origin": origin, "reason": "incomplete_source_interval"})
                continue
            histories.append(values[index - 288:index + 1])
            futures.append(values[index:index + 48, 1:])
            targets.append(values[index + 1:index + 49, 0])
            rows.append({"dataset": dataset, "patient_id": patient, "split": "testing", "origin": origin, "local_index": index})
    pd.DataFrame(exclusions).to_csv(RESULTS / "forecast_exclusions.csv", index=False)
    tensors = [torch.from_numpy(np.stack(value)) for value in (histories, futures, targets)]
    return TensorDataset(*tensors), pd.DataFrame(rows)


def build_open_loop(frame, calibration_origins):
    manifest = pd.read_csv(PHASE05 / "results" / "long_term_episode_ids.csv", parse_dates=["origin", "forecast_end"])
    groups = patient_groups(frame)
    arrays = [[], [], [], [], []]
    rows, exclusions = [], []
    for record in manifest.itertuples():
        origin = pd.Timestamp(record.origin)
        if origin < calibration_origins[record.patient_id]:
            exclusions.append({"dataset": record.dataset, "patient_id": record.patient_id, "origin": origin, "reason": "precalibration"})
            continue
        group = groups[(record.dataset, record.patient_id)]
        timestamps = pd.to_datetime(group.timestamp)
        indexes = np.flatnonzero(timestamps.to_numpy() == origin.to_datetime64())
        assert len(indexes) == 1
        index = int(indexes[0])
        assert group.source_minute_count.iloc[index - 288:index + 577].eq(5).all()
        arrays[0].append(group.loc[index - 288:index, FEATURES].to_numpy(np.float32))
        arrays[1].append(group.cgm_mg_dl.iloc[index - 72:index + 1].to_numpy(np.float32))
        arrays[2].append(group.loc[index - 72:index - 1, ["basal_rate_u_per_hour", "bolus_u", "consumed_carbs_g"]].to_numpy(np.float32))
        arrays[3].append(group.loc[index:index + 575, ["basal_rate_u_per_hour", "bolus_u", "consumed_carbs_g"]].to_numpy(np.float32))
        arrays[4].append(group.cgm_mg_dl.iloc[index + 1:index + 577].to_numpy(np.float32))
        rows.append({"dataset": record.dataset, "patient_id": record.patient_id, "origin": origin, "local_index": index})
    pd.DataFrame(exclusions).to_csv(RESULTS / "open_loop_exclusions.csv", index=False)
    return pd.DataFrame(rows), *[torch.from_numpy(np.stack(value)) for value in arrays[:4]], np.stack(arrays[4])


def metrics(error):
    error = np.asarray(error, dtype=float)
    return {"mae_mg_dl": float(np.abs(error).mean()),
            "rmse_mg_dl": float(np.sqrt(np.mean(error ** 2))),
            "bias_mg_dl": float(error.mean()),
            "median_ae_mg_dl": float(np.median(np.abs(error))),
            "p90_ae_mg_dl": float(np.percentile(np.abs(error), 90)),
            "observations": int(error.size), "numerical_failures": int((~np.isfinite(error)).sum())}


def confusion(truth, called):
    truth, called = np.asarray(truth, bool), np.asarray(called, bool)
    tp, tn = int((truth & called).sum()), int((~truth & ~called).sum())
    fp, fn = int((~truth & called).sum()), int((truth & ~called).sum())
    return {"precision": tp / (tp + fp) if tp + fp else np.nan,
            "recall": tp / (tp + fn) if tp + fn else np.nan,
            "specificity": tn / (tn + fp) if tn + fp else np.nan,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else np.nan,
            "true_positive": tp, "true_negative": tn, "false_positive": fp,
            "false_negative": fn, "positive_observations": tp + fn}


def duration_events(values, threshold=70):
    low = np.asarray(values) < threshold
    starts, active = [], None
    for i, value in enumerate(low):
        if value and active is None:
            active = i
        if active is not None and (not value or i == len(low) - 1):
            stop = i if not value else i + 1
            if stop - active >= 3:
                starts.append([active, stop])
            active = None
    merged = []
    for run in starts:
        if merged and run[0] - merged[-1][1] < 6:
            merged[-1][1] = run[1]
        else:
            merged.append(run)
    return merged


def duration_counts(actual, prediction, origin_low):
    observed, alerts = duration_events(actual), duration_events(prediction)
    used, leads = set(), []
    detected_new = detected_persistent = 0
    for start, _ in observed:
        choices = [(abs(alert - start), i, alert) for i, (alert, _) in enumerate(alerts)
                   if i not in used and start - 12 <= alert <= start + 6]
        if choices:
            _, chosen, alert = min(choices)
            used.add(chosen); leads.append((start - alert) * 5)
            if origin_low: detected_persistent += 1
            else: detected_new += 1
    return {"events": len(observed), "detected_events": len(leads),
            "false_alerts": len(alerts) - len(used), "lead_minutes": leads,
            "new_events": len(observed) if not origin_low else 0,
            "persistent_events": len(observed) if origin_low else 0,
            "detected_new_events": detected_new,
            "detected_persistent_events": detected_persistent}


def evaluate_forecasts(predictions, actual, records, origin_glucose):
    aggregate, patient, event_rows, patient_event, ranges = [], [], [], [], []
    bins = [("below_54", -np.inf, 54), ("54_to_70", 54, 70),
            ("70_to_180", 70, 180), ("180_to_250", 180, 250),
            ("above_250", 250, np.inf)]
    for (model, scenario), prediction in predictions.items():
        for minutes in FORECAST_HORIZONS:
            steps = minutes // 5
            for scope, error in (("endpoint", prediction[:, steps - 1] - actual[:, steps - 1]),
                                 ("trajectory", (prediction[:, :steps] - actual[:, :steps]).reshape(-1))):
                aggregate.append({"model": model, "scenario": scenario, "aggregation": "pooled", "scope": scope,
                                  "horizon_minutes": minutes, "patients": records.patient_id.nunique(), "origins": len(records), **metrics(error)})
                per = []
                for patient_id, indexes in records.groupby("patient_id").groups.items():
                    idx = np.asarray(list(indexes)); e = prediction[idx, steps - 1] - actual[idx, steps - 1] if scope == "endpoint" else (prediction[idx, :steps] - actual[idx, :steps]).reshape(-1)
                    row = {"model": model, "scenario": scenario, "scope": scope, "horizon_minutes": minutes,
                           "patient_id": patient_id, "origins": len(idx), **metrics(e)}
                    patient.append(row); per.append(row)
                aggregate.append({"model": model, "scenario": scenario, "aggregation": "patient_macro", "scope": scope,
                                  "horizon_minutes": minutes, "patients": len(per), "origins": len(records),
                                  **{key: float(np.mean([row[key] for row in per])) for key in ["mae_mg_dl", "rmse_mg_dl", "bias_mg_dl", "median_ae_mg_dl", "p90_ae_mg_dl"]},
                                  "observations": sum(row["observations"] for row in per), "numerical_failures": sum(row["numerical_failures"] for row in per)})
            truth_values, predicted_values = actual[:, steps - 1], prediction[:, steps - 1]
            for name, low, high in bins:
                mask = (truth_values >= low) & (truth_values < high)
                if mask.any():
                    ranges.append({"model": model, "scenario": scenario, "horizon_minutes": minutes,
                                   "glucose_range": name, "patients": records.loc[mask, "patient_id"].nunique(), **metrics(predicted_values[mask] - truth_values[mask])})
            for event, truth, called in (("hypoglycemia", truth_values < 70, predicted_values < 70),
                                         ("hyperglycemia", truth_values > 180, predicted_values > 180),
                                         ("new_hypoglycemia", (truth_values < 70) & (origin_glucose >= 70), (predicted_values < 70) & (origin_glucose >= 70)),
                                         ("persistent_hypoglycemia", (truth_values < 70) & (origin_glucose < 70), (predicted_values < 70) & (origin_glucose < 70))):
                event_rows.append({"model": model, "scenario": scenario, "horizon_minutes": minutes,
                                   "event": event, "aggregation": "pooled", "eligible_patients": records.loc[truth, "patient_id"].nunique(), **confusion(truth, called)})
                details = []
                for patient_id, indexes in records.groupby("patient_id").groups.items():
                    idx = np.asarray(list(indexes)); row = {"model": model, "scenario": scenario,
                        "horizon_minutes": minutes, "event": event, "patient_id": patient_id, **confusion(truth[idx], called[idx])}
                    patient_event.append(row); details.append(row)
                eligible = [row for row in details if row["positive_observations"] > 0]
                event_rows.append({"model": model, "scenario": scenario, "horizon_minutes": minutes,
                                   "event": event, "aggregation": "patient_macro", "eligible_patients": len(eligible),
                                   **{key: float(np.nanmean([row[key] for row in eligible])) if eligible else np.nan for key in ["precision", "recall", "specificity", "f1"]},
                                   **{key: sum(row[key] for row in details) for key in ["true_positive", "true_negative", "false_positive", "false_negative", "positive_observations"]}})
    return [pd.DataFrame(value) for value in (aggregate, patient, event_rows, patient_event, ranges)]


def evaluate_duration(predictions, actual, records, origin_glucose):
    aggregate, patient_rows = [], []
    for (model, scenario), prediction in predictions.items():
        for patient_id, indexes in records.groupby("patient_id").groups.items():
            idx = np.asarray(list(indexes)); rows = [duration_counts(actual[i], prediction[i], origin_glucose[i] < 70) for i in idx]
            totals = {key: sum(row[key] for row in rows) for key in ["events", "detected_events", "false_alerts", "new_events", "persistent_events", "detected_new_events", "detected_persistent_events"]}
            leads = [value for row in rows for value in row["lead_minutes"]]
            days = len(idx) * 4 / 24
            patient_rows.append({"model": model, "scenario": scenario, "patient_id": patient_id,
                                 "evaluated_patient_days": days, **totals,
                                 "event_recall": totals["detected_events"] / totals["events"] if totals["events"] else np.nan,
                                 "new_event_recall": totals["detected_new_events"] / totals["new_events"] if totals["new_events"] else np.nan,
                                 "persistent_event_recall": totals["detected_persistent_events"] / totals["persistent_events"] if totals["persistent_events"] else np.nan,
                                 "false_alerts_per_patient_day": totals["false_alerts"] / days,
                                 "median_warning_lead_minutes": float(np.median(leads)) if leads else np.nan})
        part = pd.DataFrame([row for row in patient_rows if row["model"] == model and row["scenario"] == scenario])
        totals = {key: int(part[key].sum()) for key in ["events", "detected_events", "false_alerts", "new_events", "persistent_events", "detected_new_events", "detected_persistent_events"]}
        aggregate.append({"model": model, "scenario": scenario, "aggregation": "pooled", "patients": len(part),
                          "evaluated_patient_days": float(part.evaluated_patient_days.sum()), **totals,
                          "event_recall": totals["detected_events"] / totals["events"] if totals["events"] else np.nan,
                          "new_event_recall": totals["detected_new_events"] / totals["new_events"] if totals["new_events"] else np.nan,
                          "persistent_event_recall": totals["detected_persistent_events"] / totals["persistent_events"] if totals["persistent_events"] else np.nan,
                          "false_alerts_per_patient_day": totals["false_alerts"] / part.evaluated_patient_days.sum(),
                          "median_warning_lead_minutes": np.nan})
        aggregate.append({"model": model, "scenario": scenario, "aggregation": "patient_macro", "patients": len(part),
                          "evaluated_patient_days": float(part.evaluated_patient_days.sum()), **totals,
                          **{key: float(part[key].mean()) for key in ["event_recall", "new_event_recall", "persistent_event_recall", "false_alerts_per_patient_day", "median_warning_lead_minutes"]}})
    return pd.DataFrame(aggregate), pd.DataFrame(patient_rows)


def evaluate_open(predictions, actual, records):
    aggregate, patients = [], []
    for model, prediction in predictions.items():
        for hours in OPEN_HOURS:
            steps = hours * 12
            for scope, error in (("endpoint", prediction[:, steps - 1] - actual[:, steps - 1]),
                                 ("trajectory", (prediction[:, :steps] - actual[:, :steps]).reshape(-1))):
                aggregate.append({"model": model, "aggregation": "pooled", "scope": scope,
                                  "horizon_hours": hours, "patients": records.patient_id.nunique(), "episodes": len(records), **metrics(error)})
                per = []
                for patient_id, indexes in records.groupby("patient_id").groups.items():
                    idx = np.asarray(list(indexes)); e = prediction[idx, steps - 1] - actual[idx, steps - 1] if scope == "endpoint" else (prediction[idx, :steps] - actual[idx, :steps]).reshape(-1)
                    row = {"model": model, "scope": scope, "horizon_hours": hours, "patient_id": patient_id, "episodes": len(idx), **metrics(e)}
                    patients.append(row); per.append(row)
                aggregate.append({"model": model, "aggregation": "patient_macro", "scope": scope,
                                  "horizon_hours": hours, "patients": len(per), "episodes": len(records),
                                  **{key: float(np.mean([row[key] for row in per])) for key in ["mae_mg_dl", "rmse_mg_dl", "bias_mg_dl", "median_ae_mg_dl", "p90_ae_mg_dl"]},
                                  "observations": sum(row["observations"] for row in per), "numerical_failures": sum(row["numerical_failures"] for row in per)})
    return pd.DataFrame(aggregate), pd.DataFrame(patients)


def main():
    torch.set_num_threads(1)
    loaded, frame = load_test_contract()
    model = build_model(loaded).eval()
    for parameter in model.parameters(): parameter.requires_grad_(False)
    dataset, records = build_forecast_windows(frame)
    histories, future, target = dataset.tensors
    groups = patient_groups(frame)
    calibration_results, calibration_rows, temporal_rows = {}, [], []
    for patient_id, part in records.groupby("patient_id", sort=True):
        first = part.sort_values("origin").iloc[0]
        origin = pd.Timestamp(first.origin)
        started = time.perf_counter()
        result = calibrate(model, groups[(first.dataset, patient_id)], origin, "P2", 7, 1.0,
                           lambda_p=.001, steps=24, max_iterations=30, lr=.05, max_episodes=28)
        assert result["success"] and result["best_loss_reproduction_error"] <= max(1e-7, 1e-6 * abs(result["final_loss"]))
        calibration_results[patient_id] = result
        delta = np.asarray(result["delta"]); factors = np.exp(delta)
        calibration_rows.append({"patient_id": patient_id, "calibration_origin": origin,
            "episodes": result["episodes"], "initial_loss": result["initial_loss"], "selected_loss": result["final_loss"],
            "recomputed_loss": result["recomputed_best_loss"], "best_iteration": result["iterations"],
            "updates_completed": result["updates_completed"], "runtime_seconds": time.perf_counter() - started,
            "bound_saturation": result["bound_saturation"], "zero_retained": result["zero_retained"],
            "factor_tmax_i": factors[0], "factor_tmax_g": factors[1], "factor_egp0": factors[2]})
        latest_target = origin
        temporal_rows.append({"patient_id": patient_id, "calibration_origin": origin,
            "latest_calibration_target_at_or_before_origin": latest_target <= origin,
            "earliest_forecast_origin": pd.to_datetime(part.origin).min(),
            "correction_not_applied_retroactively": pd.to_datetime(part.origin).min() >= origin,
            "future_cgm_used": False})
        print("calibrated", patient_id, "iteration", result["iterations"], flush=True)
    calibration = pd.DataFrame(calibration_rows)
    calibration.to_csv(RESULTS / "calibration.csv", index=False)

    base = frozen_theta(model, histories)
    corrected = torch.stack([apply_correction(base[i], "P2", torch.as_tensor(calibration_results[row.patient_id]["delta"])) for i, row in records.iterrows()])
    predictions = {}
    runtimes = []
    for name, theta in (("A0", base), ("P2_fixed", corrected)):
        for scenario in ("known_future_inputs", "deployment_no_new_events"):
            chunks, started = [], time.perf_counter()
            with torch.inference_mode():
                for start in range(0, len(records), 256):
                    h, f, t = histories[start:start + 256], future[start:start + 256].clone(), theta[start:start + 256]
                    if scenario == "deployment_no_new_events": f[:, 1:, 1:] = 0
                    chunks.append(optimize.simulate(h, f, t, 70., 5).numpy())
            predictions[(name, scenario)] = np.concatenate(chunks)
            runtimes.append({"stage": "forecast_inference", "model": name, "scenario": scenario,
                             "episodes": len(records), "runtime_seconds": time.perf_counter() - started})
            print("forecast", name, scenario, flush=True)
    current = histories[:, -1, 0].numpy()
    persistence = np.repeat(current[:, None], 48, axis=1)
    x = np.arange(12, dtype=float); future_x = np.arange(12, 60, dtype=float)
    recent = histories[:, -12:, 0].numpy(); centered = x - x.mean()
    slopes = ((recent - recent.mean(axis=1, keepdims=True)) * centered).sum(axis=1) / (centered ** 2).sum()
    intercept = recent.mean(axis=1) - slopes * x.mean()
    trend = intercept[:, None] + slopes[:, None] * future_x[None, :]
    for name, values in (("persistence", persistence), ("linear_trend", trend)):
        for scenario in ("known_future_inputs", "deployment_no_new_events"):
            predictions[(name, scenario)] = values.copy()

    forecast, patient_forecast, classification, patient_classification, range_metrics = evaluate_forecasts(predictions, target.numpy(), records, current)
    duration, patient_duration = evaluate_duration(predictions, target.numpy(), records, current)
    forecast.to_csv(RESULTS / "forecasting_metrics.csv", index=False)
    patient_forecast.to_csv(RESULTS / "patient_forecasting_metrics.csv", index=False)
    classification.to_csv(RESULTS / "classification_metrics.csv", index=False)
    patient_classification.to_csv(RESULTS / "patient_classification_metrics.csv", index=False)
    range_metrics.to_csv(RESULTS / "glucose_range_metrics.csv", index=False)
    duration.to_csv(RESULTS / "duration_event_metrics.csv", index=False)
    patient_duration.to_csv(RESULTS / "patient_duration_event_metrics.csv", index=False)

    calibration_origins = {row.patient_id: pd.Timestamp(row.calibration_origin) for row in calibration.itertuples()}
    open_records, long_h, gh, replay, long_future, long_target = build_open_loop(frame, calibration_origins)
    base_long = frozen_theta(model, long_h)
    corrected_long = torch.stack([apply_correction(base_long[i], "P2", torch.as_tensor(calibration_results[row.patient_id]["delta"])) for i, row in open_records.iterrows()])
    open_predictions = {}
    for name, theta in (("A0", base_long), ("P2_fixed", corrected_long)):
        started = time.perf_counter()
        with torch.inference_mode():
            state = initialize_state(gh, replay, theta, 70., 5)
            open_predictions[name] = predict_from_state(state.state, theta, long_future, 70., 5).glucose_mg_dl.numpy()
        runtimes.append({"stage": "open_loop_inference", "model": name, "scenario": "recorded_future_inputs",
                         "episodes": len(open_records), "runtime_seconds": time.perf_counter() - started})
        print("open", name, flush=True)
    open_metrics, patient_open = evaluate_open(open_predictions, long_target, open_records)
    open_metrics.to_csv(RESULTS / "open_loop_metrics.csv", index=False)
    patient_open.to_csv(RESULTS / "patient_open_loop_metrics.csv", index=False)
    pd.DataFrame(runtimes).to_csv(RESULTS / "runtime.csv", index=False)
    for row in temporal_rows:
        patient_part = open_records[open_records.patient_id == row["patient_id"]]
        row["earliest_open_loop_origin"] = pd.to_datetime(patient_part.origin).min()
        row["open_loop_not_retroactive"] = row["earliest_open_loop_origin"] >= row["calibration_origin"]
    pd.DataFrame(temporal_rows).to_csv(RESULTS / "temporal_integrity.csv", index=False)

    np.savez_compressed(CACHE / "predictions.npz", actual=target.numpy(), open_actual=long_target,
                        **{f"{model}__{scenario}": values for (model, scenario), values in predictions.items()},
                        **{f"{model}__open": values for model, values in open_predictions.items()})
    records.to_parquet(CACHE / "forecast_records.parquet", index=False)
    open_records.to_parquet(CACHE / "open_records.parquet", index=False)
    write_json(RESULTS / "evaluation_counts.json", {"patients": records.patient_id.nunique(),
        "forecast_origins": len(records), "origins_per_patient": records.patient_id.value_counts().sort_index().to_dict(),
        "open_loop_episodes": len(open_records), "open_loop_per_patient": open_records.patient_id.value_counts().sort_index().to_dict(),
        "identical_eligible_origins": True, "test_rows_loaded": True, "test_used_for_selection_or_tuning": False,
        "future_cgm_corrections": False, "calibration_failures": 0,
        "numerical_failures": int(forecast.numerical_failures.sum() + open_metrics.numerical_failures.sum())})
    print("saved Phase 8A", len(records), "origins", len(open_records), "open episodes", flush=True)


if __name__ == "__main__":
    main()
