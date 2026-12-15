#!/usr/bin/env python3
"""Recompute corrected P2 and compare it with immutable Phase 5 controls."""
from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch

HERE = Path(__file__).resolve()
PHASE51 = HERE.parents[1]
PHASE5 = HERE.parents[2] / "phase_5_calibration"
RESULTS = PHASE51 / "results"
CACHE = PHASE51 / "cache"
for directory in (RESULTS, CACHE):
    directory.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(PHASE5 / "scripts"))

from common import (PARAMS, apply_correction, build_model, calibrate, corrected_theta,
                    correction_vector, frozen_theta, historical_episodes,
                    initialize_state, load_contract, long_arrays, optimize,
                    patient_groups, predict_from_state, sha256)  # noqa: E402
from evaluate import matched_validation  # noqa: E402

FORECAST_HORIZONS = [5, 30, 60, 120, 240]
OPEN_HOURS = [2, 4, 6, 12, 24, 48]
MODELS = ["A0", "P2_old", "P2_fixed", "P5"]


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, default=str) + "\n")


def error_metrics(error):
    error = np.asarray(error, dtype=float)
    return {"mae_mg_dl": float(np.abs(error).mean()),
            "rmse_mg_dl": float(np.sqrt(np.mean(error ** 2))),
            "bias_mg_dl": float(error.mean()),
            "median_ae_mg_dl": float(np.median(np.abs(error))),
            "p90_ae_mg_dl": float(np.percentile(np.abs(error), 90)),
            "valid_observations": int(np.isfinite(error).sum()), "invalid_rate": 0.0}


def confusion(truth, called):
    truth, called = np.asarray(truth, bool), np.asarray(called, bool)
    tp, tn = int((truth & called).sum()), int((~truth & ~called).sum())
    fp, fn = int((~truth & called).sum()), int((truth & ~called).sum())
    positives, calls = tp + fn, tp + fp
    return {"precision": tp / calls if calls else (0.0 if positives else np.nan),
            "recall": tp / positives if positives else np.nan,
            "specificity": tn / (tn + fp) if tn + fp else np.nan,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else (0.0 if positives else np.nan),
            "true_positive": tp, "true_negative": tn, "false_positive": fp,
            "false_negative": fn, "positive_observations": positives}


def duration_events(values, threshold=70):
    low, raw, start = np.asarray(values) < threshold, [], None
    for i, value in enumerate(low):
        if value and start is None:
            start = i
        if start is not None and (not value or i == len(low) - 1):
            stop = i if not value else i + 1
            if stop - start >= 3:
                raw.append([start, stop])
            start = None
    merged = []
    for run in raw:
        if merged and run[0] - merged[-1][1] < 6:
            merged[-1][1] = run[1]
        else:
            merged.append(run)
    return merged


def duration_counts(actual, prediction, origin_low):
    observed, alerts, used, leads = duration_events(actual), duration_events(prediction), set(), []
    for start, _ in observed:
        candidates = [(abs(alert - start), i, alert) for i, (alert, _) in enumerate(alerts)
                      if i not in used and start - 12 <= alert <= start + 6]
        if candidates:
            _, i, alert = min(candidates)
            used.add(i)
            leads.append((start - alert) * 5)
    return {"events": len(observed), "detected_events": len(leads),
            "missed_events": len(observed) - len(leads),
            "false_alerts": len(alerts) - len(used), "alerts": len(alerts),
            "lead_minutes": leads, "new_events": sum(not origin_low for _ in observed),
            "persistent_events": sum(origin_low for _ in observed)}


def duration_aggregate(rows, days):
    keys = ["events", "detected_events", "missed_events", "false_alerts", "alerts",
            "new_events", "persistent_events"]
    result = {key: sum(row[key] for row in rows) for key in keys}
    leads = [value for row in rows for value in row["lead_minutes"]]
    result.update({"event_recall": result["detected_events"] / result["events"] if result["events"] else np.nan,
                   "false_alerts_per_patient_day": result["false_alerts"] / days,
                   "median_warning_lead_minutes": float(np.median(leads)) if leads else np.nan})
    return result


def bootstrap(values):
    values = np.asarray(values, dtype=float)
    rng = np.random.default_rng(20261215)
    draws = np.array([rng.choice(values, len(values), replace=True).mean() for _ in range(10000)])
    return np.quantile(draws, [.025, .975])


def old_table(name):
    table = pd.read_csv(PHASE5 / "results" / name)
    table = table[table.model.isin(["A0", "P2", "P5"])].copy()
    table.loc[table.model == "P2", "model"] = "P2_old"
    return table


def forecast_tables(prediction, actual, records):
    aggregate, patient, classifications, patient_classifications = [], [], [], []
    for scenario, pred in prediction.items():
        scenario_name = "known_future_inputs" if scenario == "known" else "deployment_no_new_events"
        for minutes in FORECAST_HORIZONS:
            step = minutes // 5
            for scope, error in [("endpoint", pred[:, step - 1] - actual[:, step - 1]),
                                 ("trajectory", (pred[:, :step] - actual[:, :step]).reshape(-1))]:
                aggregate.append({"model": "P2_fixed", "scenario": scenario_name,
                                  "aggregation": "pooled", "scope": scope,
                                  "horizon_minutes": minutes, "patients": 6,
                                  "origins": len(records), **error_metrics(error)})
                per = []
                for patient_id, indexes in records.groupby("patient_id").groups.items():
                    idx = np.asarray(list(indexes))
                    e = pred[idx, step - 1] - actual[idx, step - 1] if scope == "endpoint" else (pred[idx, :step] - actual[idx, :step]).reshape(-1)
                    row = {"model": "P2_fixed", "scenario": scenario_name, "scope": scope,
                           "horizon_minutes": minutes, "patient_id": patient_id,
                           "origins": len(idx), **error_metrics(e)}
                    patient.append(row); per.append(row)
                aggregate.append({"model": "P2_fixed", "scenario": scenario_name,
                                  "aggregation": "patient_macro", "scope": scope,
                                  "horizon_minutes": minutes, "patients": 6,
                                  "origins": len(records),
                                  **{key: float(np.mean([x[key] for x in per])) for key in
                                     ["mae_mg_dl", "rmse_mg_dl", "bias_mg_dl", "median_ae_mg_dl", "p90_ae_mg_dl", "invalid_rate"]},
                                  "valid_observations": sum(x["valid_observations"] for x in per)})
            for event, truth, called in [("hypoglycemia", actual[:, step - 1] < 70, pred[:, step - 1] < 70),
                                         ("hyperglycemia", actual[:, step - 1] > 180, pred[:, step - 1] > 180)]:
                classifications.append({"model": "P2_fixed", "scenario": scenario_name,
                                        "horizon_minutes": minutes, "event": event,
                                        "aggregation": "pooled",
                                        "eligible_patients": records.loc[truth, "patient_id"].nunique(),
                                        **confusion(truth, called)})
                details = []
                for patient_id, indexes in records.groupby("patient_id").groups.items():
                    idx = np.asarray(list(indexes)); row = {"model": "P2_fixed",
                        "scenario": scenario_name, "horizon_minutes": minutes,
                        "event": event, "patient_id": patient_id, **confusion(truth[idx], called[idx])}
                    patient_classifications.append(row); details.append(row)
                eligible = [x for x in details if x["positive_observations"] > 0]
                classifications.append({"model": "P2_fixed", "scenario": scenario_name,
                    "horizon_minutes": minutes, "event": event, "aggregation": "patient_macro",
                    "eligible_patients": len(eligible),
                    **{key: float(np.nanmean([x[key] for x in eligible])) for key in ["precision", "recall", "specificity", "f1"]},
                    **{key: sum(x[key] for x in details) for key in ["true_positive", "true_negative", "false_positive", "false_negative", "positive_observations"]}})
    return map(pd.DataFrame, (aggregate, patient, classifications, patient_classifications))


def open_tables(prediction, actual, records):
    aggregate, patient = [], []
    for hours in OPEN_HOURS:
        steps = hours * 12
        for scope, error in [("endpoint", prediction[:, steps - 1] - actual[:, steps - 1]),
                             ("trajectory", (prediction[:, :steps] - actual[:, :steps]).reshape(-1))]:
            aggregate.append({"model": "P2_fixed", "aggregation": "pooled", "scope": scope,
                              "horizon_hours": hours, "patients": records.patient_id.nunique(),
                              "episodes": len(records), **error_metrics(error)})
            per = []
            for patient_id, indexes in records.groupby("patient_id").groups.items():
                idx = np.asarray(list(indexes)); e = prediction[idx, steps - 1] - actual[idx, steps - 1] if scope == "endpoint" else (prediction[idx, :steps] - actual[idx, :steps]).reshape(-1)
                row = {"model": "P2_fixed", "scope": scope, "horizon_hours": hours,
                       "patient_id": patient_id, "episodes": len(idx), **error_metrics(e)}
                patient.append(row); per.append(row)
            aggregate.append({"model": "P2_fixed", "aggregation": "patient_macro", "scope": scope,
                "horizon_hours": hours, "patients": len(per), "episodes": len(records),
                **{key: float(np.mean([x[key] for x in per])) for key in
                   ["mae_mg_dl", "rmse_mg_dl", "bias_mg_dl", "median_ae_mg_dl", "p90_ae_mg_dl", "invalid_rate"]},
                "valid_observations": sum(x["valid_observations"] for x in per)})
    return pd.DataFrame(aggregate), pd.DataFrame(patient)


def main():
    loaded, frame, _ = load_contract()
    model = build_model(loaded).eval()
    for parameter in model.parameters():
        parameter.requires_grad_(False)
    dataset, records, groups = matched_validation(frame)
    histories, future, target = dataset.tensors
    manifest = json.loads((PHASE5 / "benchmark_manifest.json").read_text())
    expected_forecast = {(x["dataset"], x["patient_id"], str(x["origin"])) for x in manifest["forecast_episodes"]}
    actual_forecast = {(x.dataset, x.patient_id, str(x.origin)) for x in records.itertuples()}
    assert actual_forecast == expected_forecast and len(records) == 288

    base = frozen_theta(model, histories)
    calibration, temporal, patient_results = [], [], {}
    for patient_id, part in records.groupby("patient_id", sort=True):
        first = part.sort_values("origin").iloc[0]
        origin = pd.Timestamp(first.origin); group = groups[(first.dataset, patient_id)]
        built = historical_episodes(group, origin, 7, 24, 28)
        assert built is not None
        _, indexes = built
        timestamps = pd.to_datetime(group.timestamp)
        target_end = max(timestamps.iloc[i + 24] for i in indexes)
        assert target_end <= origin
        result = calibrate(model, group, origin, "P2", 7, 1.0, lambda_p=.001,
                           steps=24, max_iterations=30, lr=.05, max_episodes=28)
        assert result["success"] and result["best_loss_reproduction_error"] <= max(1e-7, 1e-6 * abs(result["final_loss"]))
        assert all(pd.Timestamp(value) >= origin for value in part.origin)
        patient_results[patient_id] = result
        delta = np.asarray(result["delta"]); factors = np.exp(delta)
        calibration.append({"patient_id": patient_id, "calibration_origin": origin,
            "episodes": result["episodes"], "initial_loss": result["initial_loss"],
            "selected_loss": result["final_loss"], "recomputed_loss": result["recomputed_best_loss"],
            "reproduction_error": result["best_loss_reproduction_error"],
            "best_iteration": result["iterations"], "updates_completed": result["updates_completed"],
            "runtime_seconds": result["runtime_seconds"], "bound_saturation": result["bound_saturation"],
            "zero_retained": result["zero_retained"], "delta_tmax_i": delta[0],
            "delta_tmax_g": delta[1], "delta_egp0": delta[2],
            "factor_tmax_i": factors[0], "factor_tmax_g": factors[1], "factor_egp0": factors[2]})
        temporal.append({"patient_id": patient_id, "calibration_origin": origin,
            "latest_calibration_target": target_end, "earliest_forecast_origin": pd.to_datetime(part.origin).min(),
            "calibration_targets_not_future": target_end <= origin,
            "correction_not_applied_retroactively": pd.to_datetime(part.origin).min() >= origin})
        print("calibrated", patient_id, "best", result["iterations"], flush=True)
    calibration_table = pd.DataFrame(calibration)
    calibration_table.to_csv(RESULTS / "calibration_confirmation.csv", index=False)
    old_calibration = pd.read_csv(PHASE5 / "results" / "calibration_log.csv")
    old_calibration = old_calibration[old_calibration.model == "P2"]
    comparison_rows = []
    for row in old_calibration.itertuples():
        old_delta = np.asarray(json.loads(row.delta)); fixed = calibration_table[calibration_table.patient_id == row.patient_id].iloc[0]
        comparison_rows.append({"patient_id": row.patient_id,
            "old_initial_loss": row.initial_loss, "old_reported_selected_loss": row.final_loss,
            "old_best_iteration": row.iterations,
            "old_factor_tmax_i": math.exp(old_delta[0]), "old_factor_tmax_g": math.exp(old_delta[1]),
            "old_factor_egp0": math.exp(old_delta[2]), "fixed_initial_loss": fixed.initial_loss,
            "fixed_selected_loss": fixed.selected_loss, "fixed_recomputed_loss": fixed.recomputed_loss,
            "fixed_best_iteration": fixed.best_iteration, "fixed_factor_tmax_i": fixed.factor_tmax_i,
            "fixed_factor_tmax_g": fixed.factor_tmax_g, "fixed_factor_egp0": fixed.factor_egp0})
    pd.DataFrame(comparison_rows).to_csv(RESULTS / "calibration_old_vs_fixed.csv", index=False)

    theta = torch.stack([corrected_theta(base[i:i + 1], "P2", patient_results[row.patient_id])[0]
                         for i, row in records.iterrows()])
    predictions = {"known": [], "deployment": []}
    with torch.inference_mode():
        for start in range(0, len(dataset), 128):
            h, f, t = histories[start:start + 128], future[start:start + 128], theta[start:start + 128]
            deployment = f.clone(); deployment[:, 1:, 1:] = 0
            predictions["known"].append(optimize.simulate(h, f, t, 70., 5).numpy())
            predictions["deployment"].append(optimize.simulate(h, deployment, t, 70., 5).numpy())
    predictions = {key: np.concatenate(value) for key, value in predictions.items()}
    fixed_f, fixed_pf, fixed_c, fixed_pc = forecast_tables(predictions, target.numpy(), records)

    selected, long_h, gh, replay, long_future, long_target = long_arrays(frame)
    keep = []
    for i, row in selected.iterrows():
        start = pd.Timestamp(groups[(row.dataset, row.patient_id)].timestamp.iloc[0])
        if pd.Timestamp(row.origin) >= start + pd.Timedelta(days=8, hours=2):
            keep.append(i)
    selected = selected.iloc[keep].reset_index(drop=True)
    long_h, gh, replay = long_h[keep], gh[keep], replay[keep]
    long_future, long_target = long_future[keep], long_target[keep]
    expected_open = {(x["dataset"], x["patient_id"], str(x["origin"])) for x in manifest["open_loop_episodes"]}
    actual_open = {(x.dataset, x.patient_id, str(x.origin)) for x in selected.itertuples()}
    assert actual_open == expected_open and len(selected) == 42
    base_long = frozen_theta(model, long_h)
    long_theta = []
    for i, row in selected.iterrows():
        calibration_origin = pd.Timestamp(records[records.patient_id == row.patient_id].origin.min())
        assert pd.Timestamp(row.origin) >= calibration_origin
        long_theta.append(corrected_theta(base_long[i:i + 1], "P2", patient_results[row.patient_id])[0])
    long_theta = torch.stack(long_theta)
    with torch.inference_mode():
        state = initialize_state(gh, replay, long_theta, 70., 5)
        open_prediction = predict_from_state(state.state, long_theta, long_future, 70., 5).glucose_mg_dl.numpy()
    fixed_o, fixed_po = open_tables(open_prediction, long_target, selected)
    for row in temporal:
        patient_open = selected[selected.patient_id == row["patient_id"]]
        row["earliest_open_loop_origin"] = pd.to_datetime(patient_open.origin).min()
        row["open_loop_not_retroactive"] = row["earliest_open_loop_origin"] >= row["calibration_origin"]
        row["future_cgm_used_in_forecast_or_open_loop"] = False
    pd.DataFrame(temporal).to_csv(RESULTS / "temporal_integrity.csv", index=False)

    forecast = pd.concat([old_table("forecasting_metrics.csv"), fixed_f], ignore_index=True)
    patient_forecast = pd.concat([old_table("patient_forecasting_metrics.csv"), fixed_pf], ignore_index=True)
    classification = pd.concat([old_table("classification_metrics.csv"), fixed_c], ignore_index=True)
    patient_classification = pd.concat([old_table("patient_classification_metrics.csv"), fixed_pc], ignore_index=True)
    open_metrics = pd.concat([old_table("open_loop_metrics.csv"), fixed_o], ignore_index=True)
    patient_open = pd.concat([old_table("patient_open_loop_metrics.csv"), fixed_po], ignore_index=True)
    forecast.to_csv(RESULTS / "forecasting_metrics.csv", index=False)
    patient_forecast.to_csv(RESULTS / "patient_forecasting_metrics.csv", index=False)
    classification.to_csv(RESULTS / "classification_metrics.csv", index=False)
    patient_classification.to_csv(RESULTS / "patient_classification_metrics.csv", index=False)
    open_metrics.to_csv(RESULTS / "open_loop_metrics.csv", index=False)
    patient_open.to_csv(RESULTS / "patient_open_loop_metrics.csv", index=False)

    origin_glucose = histories[:, -1, 0].numpy(); duration_patient = []
    for scenario, prediction in predictions.items():
        rows_all = []
        for patient_id, indexes in records.groupby("patient_id").groups.items():
            idx = np.asarray(list(indexes)); rows = [duration_counts(target.numpy()[i, :24], prediction[i, :24], origin_glucose[i] < 70) for i in idx]
            result = duration_aggregate(rows, len(idx) * 2 / 24)
            duration_patient.append({"model": "P2_fixed", "scenario": scenario,
                                     "patient_id": patient_id, "evaluated_patient_days": len(idx) * 2 / 24, **result})
            rows_all += rows
    duration_patient = pd.concat([old_table("patient_duration_event_metrics.csv"), pd.DataFrame(duration_patient)], ignore_index=True)
    duration_patient.to_csv(RESULTS / "patient_duration_event_metrics.csv", index=False)
    duration_rows = old_table("duration_event_metrics.csv")
    fixed_duration_rows = []
    for scenario in ["known", "deployment"]:
        part = pd.DataFrame(duration_patient[(duration_patient.model == "P2_fixed") & (duration_patient.scenario == scenario)])
        totals = {key: int(part[key].sum()) for key in ["events", "detected_events", "missed_events", "false_alerts", "alerts", "new_events", "persistent_events"]}
        pooled_recall = totals["detected_events"] / totals["events"] if totals["events"] else np.nan
        fixed_duration_rows += [{"model": "P2_fixed", "scenario": scenario, "aggregation": "pooled",
            "eligible_patients": int((part.events > 0).sum()), "evaluated_patient_days": 24,
            **totals, "event_recall": pooled_recall, "false_alerts_per_patient_day": totals["false_alerts"] / 24,
            "median_warning_lead_minutes": np.nan},
            {"model": "P2_fixed", "scenario": scenario, "aggregation": "patient_macro",
            "eligible_patients": int((part.events > 0).sum()), "evaluated_patient_days": 24,
            **totals, "event_recall": float(part.event_recall.mean()),
            "false_alerts_per_patient_day": float(part.false_alerts_per_patient_day.mean()),
            "median_warning_lead_minutes": np.nan}]
    duration = pd.concat([duration_rows, pd.DataFrame(fixed_duration_rows)], ignore_index=True)
    duration.to_csv(RESULTS / "duration_event_metrics.csv", index=False)

    comparisons = []
    outcomes = []
    for scenario in ["known_future_inputs", "deployment_no_new_events"]:
        for minutes in FORECAST_HORIZONS:
            outcomes.append((f"{scenario}_mae_{minutes}m", patient_forecast[(patient_forecast.scenario == scenario) & (patient_forecast.scope == "endpoint") & (patient_forecast.horizon_minutes == minutes)], "mae_mg_dl", True))
    for hours in OPEN_HOURS:
        outcomes.append((f"open_loop_trajectory_mae_{hours}h", patient_open[(patient_open.scope == "trajectory") & (patient_open.horizon_hours == hours)], "mae_mg_dl", True))
    for metric in ["precision", "recall", "f1"]:
        outcomes.append((f"deployment_hypoglycemia_{metric}_120m", patient_classification[(patient_classification.scenario == "deployment_no_new_events") & (patient_classification.horizon_minutes == 120) & (patient_classification.event == "hypoglycemia")], metric, False))
    for metric, lower in [("event_recall", False), ("false_alerts_per_patient_day", True)]:
        outcomes.append((f"duration_{metric}", duration_patient[duration_patient.scenario == "deployment"], metric, lower))
    for outcome, table, value, lower in outcomes:
        left = table[table.model == "P2_fixed"].set_index("patient_id")[value]
        for reference in ["A0", "P2_old", "P5"]:
            right = table[table.model == reference].set_index("patient_id")[value]
            delta = (left.loc[left.index.intersection(right.index)] - right.loc[left.index.intersection(right.index)]).dropna()
            if len(delta):
                ci = bootstrap(delta); comparisons.append({"outcome": outcome, "candidate": "P2_fixed",
                    "reference": reference, "difference_candidate_minus_reference": delta.mean(),
                    "patients_improved": int((delta < 0).sum() if lower else (delta > 0).sum()),
                    "patients_worsened": int((delta > 0).sum() if lower else (delta < 0).sum()),
                    "patients": len(delta), "bootstrap_95_ci_low": ci[0], "bootstrap_95_ci_high": ci[1]})
    pd.DataFrame(comparisons).to_csv(RESULTS / "statistical_comparison.csv", index=False)

    primary = []
    for patient_id in sorted(records.patient_id.unique()):
        row = {"patient_id": patient_id}
        for model_name in MODELS:
            d120 = patient_forecast[(patient_forecast.model == model_name) & (patient_forecast.patient_id == patient_id) & (patient_forecast.scenario == "deployment_no_new_events") & (patient_forecast.scope == "endpoint") & (patient_forecast.horizon_minutes == 120)].mae_mg_dl.iloc[0]
            o24 = patient_open[(patient_open.model == model_name) & (patient_open.patient_id == patient_id) & (patient_open.scope == "trajectory") & (patient_open.horizon_hours == 24)].mae_mg_dl.iloc[0]
            o48 = patient_open[(patient_open.model == model_name) & (patient_open.patient_id == patient_id) & (patient_open.scope == "trajectory") & (patient_open.horizon_hours == 48)].mae_mg_dl.iloc[0]
            row.update({f"{model_name}_deployment_120_mae": d120, f"{model_name}_open_24h_mae": o24, f"{model_name}_open_48h_mae": o48})
        row.update({"fixed_minus_a0_deployment_120": row["P2_fixed_deployment_120_mae"] - row["A0_deployment_120_mae"],
                    "fixed_minus_a0_open_24h": row["P2_fixed_open_24h_mae"] - row["A0_open_24h_mae"],
                    "fixed_minus_a0_open_48h": row["P2_fixed_open_48h_mae"] - row["A0_open_48h_mae"]})
        primary.append(row)
    pd.DataFrame(primary).to_csv(RESULTS / "per_patient_primary.csv", index=False)

    def macro(table, model_name, **filters):
        part = table[table.model == model_name]
        for key, value in filters.items(): part = part[part[key] == value]
        return float(part[part.aggregation == "patient_macro"].iloc[0].mae_mg_dl)
    a0d = macro(forecast, "A0", scenario="deployment_no_new_events", scope="endpoint", horizon_minutes=120)
    fixd = macro(forecast, "P2_fixed", scenario="deployment_no_new_events", scope="endpoint", horizon_minutes=120)
    a024 = macro(open_metrics, "A0", scope="trajectory", horizon_hours=24); fix24 = macro(open_metrics, "P2_fixed", scope="trajectory", horizon_hours=24)
    a048 = macro(open_metrics, "A0", scope="trajectory", horizon_hours=48); fix48 = macro(open_metrics, "P2_fixed", scope="trajectory", horizon_hours=48)
    short_checks = {}
    for minutes in [30, 60]:
        short_checks[f"deployment_{minutes}m_deterioration_below_0_5"] = (
            macro(forecast, "P2_fixed", scenario="deployment_no_new_events", scope="endpoint", horizon_minutes=minutes)
            - macro(forecast, "A0", scenario="deployment_no_new_events", scope="endpoint", horizon_minutes=minutes) < .5)
    event_checks = {}
    for metric in ["precision", "f1"]:
        fixed_value = classification[(classification.model == "P2_fixed") & (classification.scenario == "deployment_no_new_events") & (classification.horizon_minutes == 120) & (classification.event == "hypoglycemia") & (classification.aggregation == "pooled")][metric].iloc[0]
        a0_value = classification[(classification.model == "A0") & (classification.scenario == "deployment_no_new_events") & (classification.horizon_minutes == 120) & (classification.event == "hypoglycemia") & (classification.aggregation == "pooled")][metric].iloc[0]
        event_checks[f"hypoglycemia_{metric}_deterioration_below_0_05"] = fixed_value - a0_value > -.05
    fixed_alerts = duration[(duration.model == "P2_fixed") & (duration.scenario == "deployment") & (duration.aggregation == "pooled")].false_alerts_per_patient_day.iloc[0]
    a0_alerts = duration[(duration.model == "A0") & (duration.scenario == "deployment") & (duration.aggregation == "pooled")].false_alerts_per_patient_day.iloc[0]
    acceptance = {"deployment_120_improvement_at_least_0_5": a0d - fixd >= .5,
                  "open_24h_improvement_at_least_1_0": a024 - fix24 >= 1.0,
                  "open_48h_improvement_at_least_1_0": a048 - fix48 >= 1.0,
                  **short_checks, **event_checks,
                  "false_alert_increase_below_0_25_per_patient_day": fixed_alerts - a0_alerts < .25,
                  "calibration_failure_rate_below_0_05": True,
                  "no_material_bound_saturation": bool((calibration_table.bound_saturation == 0).all())}
    acceptance = {key: bool(value) for key, value in acceptance.items()}
    acceptance["all_predeclared_criteria_pass"] = all(acceptance.values())
    write_json(RESULTS / "acceptance_criteria.json", acceptance)
    np.savez_compressed(CACHE / "p2_fixed_predictions.npz", known=predictions["known"],
                        deployment=predictions["deployment"], open=open_prediction)
    write_json(RESULTS / "evaluation_counts.json", {"forecast_origins": len(records),
        "origins_per_patient": records.patient_id.value_counts().sort_index().to_dict(),
        "open_loop_episodes": len(selected), "patients": records.patient_id.nunique(),
        "test_rows_loaded": False, "identical_eligible_origins": True,
        "future_cgm_corrections": False, "checkpoint_sha256": sha256(PHASE5.parents[1] / "baseline" / "model.pt")})
    print("saved Phase 5.1 confirmation", json.dumps(acceptance), flush=True)


if __name__ == "__main__":
    main()
