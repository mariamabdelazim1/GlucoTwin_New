#!/usr/bin/env python3
"""Development selection and matched Phase 6 UKF validation."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch

HERE = Path(__file__).resolve(); ROOT = HERE.parents[1]; PREDICTION = HERE.parents[3]
PHASE5 = ROOT.parent / "phase_5_calibration"; PHASE51 = ROOT.parent / "phase_5_1_confirmation"
RESULTS = ROOT / "results"; CACHE = ROOT / "cache"
for directory in (RESULTS, CACHE): directory.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(PREDICTION)); sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(PHASE5 / "scripts")); sys.path.insert(0, str(PHASE51 / "scripts"))
from bolus_optimization.physiology import initialize_state, predict_from_state  # noqa: E402
from common import (apply_correction, build_model, build_windows, frozen_theta,
                    load_contract, long_arrays, patient_groups, sha256)  # noqa: E402
from evaluate import matched_validation  # noqa: E402
from run_confirmation import (bootstrap, confusion, duration_aggregate, duration_counts,
                              error_metrics, forecast_tables, open_tables)  # noqa: E402
from ukf import STATE_SCALES, UKFConfig, run_ukf, state_names  # noqa: E402

FORECAST_HORIZONS = [5, 30, 60, 120, 240]; OPEN_HOURS = [2, 4, 6, 12, 24, 48]
MODELS = ["A0", "P2_fixed", "U1", "U2"]


def write_json(path, value): path.write_text(json.dumps(value, indent=2, default=str) + "\n")


def configs():
    raw = json.loads((ROOT / "experiment_config.json").read_text())["configurations"]
    return [UKFConfig(**item) for item in raw]


def p2_theta(base, records):
    table = pd.read_csv(PHASE51 / "results" / "calibration_confirmation.csv").set_index("patient_id")
    values = []
    for i, row in records.iterrows():
        delta = torch.tensor([table.loc[row.patient_id, "delta_tmax_i"],
                              table.loc[row.patient_id, "delta_tmax_g"],
                              table.loc[row.patient_id, "delta_egp0"]], dtype=base.dtype)
        values.append(apply_correction(base[i:i + 1], "P2", delta)[0])
    return torch.stack(values)


def forecast_replay(histories):
    recent = histories[:, -73:]
    return recent[:, :, 0], recent[:, :-1, 1:]


def deterministic_forecast(states, theta, future):
    with torch.inference_mode():
        result = predict_from_state(states, theta, future, 70., 5)
    if not result.validity.all_valid: raise RuntimeError(result.validity.failures)
    return result.glucose_mg_dl.numpy()


def patient_macro_120(prediction, actual, records):
    return float(np.mean([np.abs(prediction[np.asarray(list(indexes)), 23] - actual[np.asarray(list(indexes)), 23]).mean()
                          for indexes in records.groupby("patient_id").groups.values()]))


def development_screen(model, frame):
    dataset, records = build_windows(frame, "development", 48, 8, 606, stride=24)
    histories, future, target = dataset.tensors; theta = frozen_theta(model, histories)
    glucose, replay = forecast_replay(histories); rows = []
    for config in configs():
        result = run_ukf(glucose, replay, theta, config)
        known = deterministic_forecast(result.state, theta, future)
        deployment_inputs = future.clone(); deployment_inputs[:, 1:, 1:] = 0
        deployment = deterministic_forecast(result.state, theta, deployment_inputs)
        innovation = result.innovations_mg_dl.reshape(-1); nis = result.nis.reshape(-1)
        row = {"configuration": config.name, "patients": records.patient_id.nunique(),
            "origins": len(records), "known_120_patient_macro_mae": patient_macro_120(known, target.numpy(), records),
            "deployment_120_patient_macro_mae": patient_macro_120(deployment, target.numpy(), records),
            "innovation_bias_mg_dl": float(np.nanmean(innovation)), "innovation_sd_mg_dl": float(np.nanstd(innovation)),
            "mean_nis": float(np.nanmean(nis)), "median_nis": float(np.nanmedian(nis)),
            "runtime_seconds": result.runtime_seconds, "psd_repairs": result.psd_repairs,
            "cholesky_repairs": result.cholesky_repairs, "state_projections": result.state_projections,
            "transition_failures": result.transition_failures, "fallback_count": result.fallback_count,
            "finite_forecasts": bool(np.isfinite(known).all() and np.isfinite(deployment).all())}
        row["eligible"] = bool(row["finite_forecasts"] and row["transition_failures"] == 0 and
                               row["fallback_count"] == 0 and .25 <= row["mean_nis"] <= 4 and
                               abs(row["innovation_bias_mg_dl"]) < 10)
        rows.append(row); print("screen", config.name, row["deployment_120_patient_macro_mae"], flush=True)
    table = pd.DataFrame(rows); table.to_csv(RESULTS / "development_configuration_screen.csv", index=False)
    eligible = table[table.eligible].sort_values(["deployment_120_patient_macro_mae", "known_120_patient_macro_mae",
                                                  "psd_repairs", "runtime_seconds"])
    if eligible.empty: raise RuntimeError("No numerically eligible UKF configuration")
    name = eligible.iloc[0].configuration
    selected = next(config for config in configs() if config.name == name)
    write_json(RESULTS / "locked_configuration.json", {"selected": selected.__dict__,
        "selection_source": "17 development patients only", "validation_seen": False,
        "selection_rule": "lowest eligible development patient-macro deployment 120-minute MAE"})
    return selected


def add_model_forecast(model_name, prediction, actual, records):
    tables = list(forecast_tables(prediction, actual, records))
    for table in tables: table.loc[:, "model"] = model_name
    return tables


def add_model_open(model_name, prediction, actual, records):
    aggregate, patient = open_tables(prediction, actual, records)
    aggregate.loc[:, "model"] = model_name; patient.loc[:, "model"] = model_name
    return aggregate, patient


def duration_tables(predictions, target, histories, records):
    patient_rows, aggregate_rows = [], []
    origin_glucose = histories[:, -1, 0].numpy()
    for model_name, scenarios in predictions.items():
        for scenario, prediction in scenarios.items():
            all_rows, details = [], []
            for patient_id, indexes in records.groupby("patient_id").groups.items():
                idx = np.asarray(list(indexes)); raw = [duration_counts(target[i, :24], prediction[i, :24], origin_glucose[i] < 70) for i in idx]
                result = duration_aggregate(raw, len(idx) * 2 / 24)
                row = {"model": model_name, "scenario": scenario, "patient_id": patient_id,
                       "evaluated_patient_days": len(idx) * 2 / 24, **result}
                patient_rows.append(row); details.append(row); all_rows += raw
            pooled = duration_aggregate(all_rows, len(records) * 2 / 24)
            aggregate_rows.append({"model": model_name, "scenario": scenario, "aggregation": "pooled",
                "eligible_patients": sum(x["events"] > 0 for x in details), "evaluated_patient_days": len(records) * 2 / 24, **pooled})
            aggregate_rows.append({"model": model_name, "scenario": scenario, "aggregation": "patient_macro",
                "eligible_patients": sum(x["events"] > 0 for x in details), "evaluated_patient_days": len(records) * 2 / 24,
                **pooled, "event_recall": float(np.nanmean([x["event_recall"] for x in details])),
                "false_alerts_per_patient_day": float(np.mean([x["false_alerts_per_patient_day"] for x in details]))})
    return pd.DataFrame(aggregate_rows), pd.DataFrame(patient_rows)


def range_metrics(predictions, target):
    rows = []; definitions = [("<54", -np.inf, 54), ("54-<70", 54, 70), ("70-180", 70, 180.000001),
                              (">180-250", 180.000001, 250.000001), (">250", 250.000001, np.inf)]
    for model_name, scenarios in predictions.items():
        for scenario, prediction in scenarios.items():
            for minutes in FORECAST_HORIZONS:
                step = minutes // 5; actual = target[:, step - 1]; predicted = prediction[:, step - 1]
                for label, lower, upper in definitions:
                    mask = (actual >= lower) & (actual < upper)
                    if mask.any(): rows.append({"model": model_name, "scenario": scenario,
                        "horizon_minutes": minutes, "glucose_range_mg_dl": label, "observations": int(mask.sum()),
                        **error_metrics(predicted[mask] - actual[mask])})
    return pd.DataFrame(rows)


def comparisons(patient_forecast, patient_open, patient_classification, patient_duration):
    rows = []; outcomes = []
    for scenario in ["known_future_inputs", "deployment_no_new_events"]:
        for minutes in FORECAST_HORIZONS:
            outcomes.append((f"{scenario}_mae_{minutes}m", patient_forecast[(patient_forecast.scenario == scenario) & (patient_forecast.scope == "endpoint") & (patient_forecast.horizon_minutes == minutes)], "mae_mg_dl", True))
    for hours in OPEN_HOURS:
        outcomes.append((f"open_loop_trajectory_mae_{hours}h", patient_open[(patient_open.scope == "trajectory") & (patient_open.horizon_hours == hours)], "mae_mg_dl", True))
    for metric in ["precision", "recall", "f1"]:
        outcomes.append((f"deployment_hypoglycemia_{metric}_120m", patient_classification[(patient_classification.scenario == "deployment_no_new_events") & (patient_classification.horizon_minutes == 120) & (patient_classification.event == "hypoglycemia")], metric, False))
    for metric, lower in [("event_recall", False), ("false_alerts_per_patient_day", True)]:
        outcomes.append((f"duration_{metric}", patient_duration[patient_duration.scenario == "deployment"], metric, lower))
    for candidate, reference in [("U1", "A0"), ("U2", "P2_fixed")]:
        for outcome, table, value, lower in outcomes:
            left = table[table.model == candidate].set_index("patient_id")[value]
            right = table[table.model == reference].set_index("patient_id")[value]
            delta = (left - right).dropna()
            if len(delta):
                ci = bootstrap(delta); tolerance = .001
                rows.append({"outcome": outcome, "candidate": candidate, "reference": reference,
                    "difference_candidate_minus_reference": delta.mean(),
                    "patients_improved": int((delta < -tolerance).sum() if lower else (delta > tolerance).sum()),
                    "patients_unchanged": int((delta.abs() <= tolerance).sum()),
                    "patients_worsened": int((delta > tolerance).sum() if lower else (delta < -tolerance).sum()),
                    "patients": len(delta), "bootstrap_95_ci_low": ci[0], "bootstrap_95_ci_high": ci[1]})
    return pd.DataFrame(rows)


def main():
    loaded, frame, compatibility = load_contract(); groups = patient_groups(frame)
    model = build_model(loaded).eval(); [parameter.requires_grad_(False) for parameter in model.parameters()]
    selected_config = development_screen(model, frame)

    dataset, records, _ = matched_validation(frame); histories, future, target_tensor = dataset.tensors
    target = target_tensor.numpy(); base = frozen_theta(model, histories); corrected = p2_theta(base, records)
    glucose, replay = forecast_replay(histories)
    u1 = run_ukf(glucose, replay, base, selected_config); u2 = run_ukf(glucose, replay, corrected, selected_config)
    deployment_inputs = future.clone(); deployment_inputs[:, 1:, 1:] = 0
    forecast_predictions = {}
    with torch.inference_mode():
        forecast_predictions["A0"] = {"known": __import__("optimize").simulate(histories, future, base).numpy(),
                                      "deployment": __import__("optimize").simulate(histories, deployment_inputs, base).numpy()}
        forecast_predictions["P2_fixed"] = {"known": __import__("optimize").simulate(histories, future, corrected).numpy(),
                                            "deployment": __import__("optimize").simulate(histories, deployment_inputs, corrected).numpy()}
    forecast_predictions["U1"] = {"known": deterministic_forecast(u1.state, base, future),
                                  "deployment": deterministic_forecast(u1.state, base, deployment_inputs)}
    forecast_predictions["U2"] = {"known": deterministic_forecast(u2.state, corrected, future),
                                  "deployment": deterministic_forecast(u2.state, corrected, deployment_inputs)}

    forecast_parts = [[], [], [], []]
    for model_name, prediction in forecast_predictions.items():
        for destination, table in zip(forecast_parts, add_model_forecast(model_name, prediction, target, records)): destination.append(table)
    forecasting, patient_forecasting, classification, patient_classification = [pd.concat(parts, ignore_index=True) for parts in forecast_parts]

    selected, long_h, long_gh, long_replay, long_future, long_target = long_arrays(frame); keep = []
    for i, row in selected.iterrows():
        start = pd.Timestamp(groups[(row.dataset, row.patient_id)].timestamp.iloc[0])
        if pd.Timestamp(row.origin) >= start + pd.Timedelta(days=8, hours=2): keep.append(i)
    selected = selected.iloc[keep].reset_index(drop=True); long_h = long_h[keep]; long_gh = long_gh[keep]
    long_replay = long_replay[keep]; long_future = long_future[keep]; long_target = long_target[keep]
    base_long = frozen_theta(model, long_h); corrected_long = p2_theta(base_long, selected)
    with torch.inference_mode():
        q1_a0 = initialize_state(long_gh, long_replay, base_long).state
        q1_p2 = initialize_state(long_gh, long_replay, corrected_long).state
    long_u1 = run_ukf(long_gh, long_replay, base_long, selected_config)
    long_u2 = run_ukf(long_gh, long_replay, corrected_long, selected_config)
    open_predictions = {"A0": deterministic_forecast(q1_a0, base_long, long_future),
                        "P2_fixed": deterministic_forecast(q1_p2, corrected_long, long_future),
                        "U1": deterministic_forecast(long_u1.state, base_long, long_future),
                        "U2": deterministic_forecast(long_u2.state, corrected_long, long_future)}
    open_parts, patient_open_parts = [], []
    for model_name, prediction in open_predictions.items():
        aggregate, patient = add_model_open(model_name, prediction, long_target, selected)
        open_parts.append(aggregate); patient_open_parts.append(patient)
    open_metrics = pd.concat(open_parts, ignore_index=True); patient_open = pd.concat(patient_open_parts, ignore_index=True)

    duration, patient_duration = duration_tables(forecast_predictions, target, histories, records)
    ranges = range_metrics(forecast_predictions, target)
    statistics = comparisons(patient_forecasting, patient_open, patient_classification, patient_duration)

    forecasting.to_csv(RESULTS / "forecasting_metrics.csv", index=False)
    patient_forecasting.to_csv(RESULTS / "patient_forecasting_metrics.csv", index=False)
    classification.to_csv(RESULTS / "classification_metrics.csv", index=False)
    patient_classification.to_csv(RESULTS / "patient_classification_metrics.csv", index=False)
    open_metrics.to_csv(RESULTS / "open_loop_metrics.csv", index=False)
    patient_open.to_csv(RESULTS / "patient_open_loop_metrics.csv", index=False)
    duration.to_csv(RESULTS / "duration_event_metrics.csv", index=False)
    patient_duration.to_csv(RESULTS / "patient_duration_event_metrics.csv", index=False)
    ranges.to_csv(RESULTS / "glucose_range_metrics.csv", index=False)
    statistics.to_csv(RESULTS / "statistical_comparison.csv", index=False)

    numerical = []
    for name, benchmark, result in [("U1", "forecast", u1), ("U2", "forecast", u2),
                                    ("U1", "open_loop", long_u1), ("U2", "open_loop", long_u2)]:
        numerical.append({"model": name, "benchmark": benchmark, "episodes": len(result.state),
            "runtime_seconds": result.runtime_seconds, "runtime_seconds_per_episode": result.runtime_seconds / len(result.state),
            "failure_rate": result.transition_failures / (len(result.state) * 72 * 21),
            "transition_failures": result.transition_failures, "fallback_count": result.fallback_count,
            "psd_repairs": result.psd_repairs, "cholesky_repairs": result.cholesky_repairs,
            "state_projections": result.state_projections, "missing_updates": result.missing_updates,
            "innovation_bias_mg_dl": float(np.nanmean(result.innovations_mg_dl)),
            "innovation_sd_mg_dl": float(np.nanstd(result.innovations_mg_dl)), "mean_nis": float(np.nanmean(result.nis))})
    pd.DataFrame(numerical).to_csv(RESULTS / "ukf_numerical_stability.csv", index=False)

    state_rows = []
    for model_name, benchmark, ukf_state, q1_state in [("U1", "open_loop", long_u1.state, q1_a0),
                                                       ("U2", "open_loop", long_u2.state, q1_p2)]:
        difference = ukf_state.numpy() - q1_state.numpy()
        for j, state_name in enumerate(state_names()):
            state_rows.append({"model": model_name, "benchmark": benchmark, "state": state_name,
                "units": json.loads((ROOT / "experiment_config.json").read_text())["state_units"][j],
                "mean_difference": difference[:, j].mean(), "mean_absolute_difference": np.abs(difference[:, j]).mean(),
                "median_absolute_difference": np.median(np.abs(difference[:, j])),
                "maximum_absolute_difference": np.abs(difference[:, j]).max()})
    pd.DataFrame(state_rows).to_csv(RESULTS / "initial_state_differences.csv", index=False)
    innovation_rows = []
    for name, result in [("U1", u1), ("U2", u2)]:
        for boundary in range(72): innovation_rows.append({"model": name, "boundary": boundary + 1,
            "minutes_from_replay_start": (boundary + 1) * 5, "innovation_bias_mg_dl": np.nanmean(result.innovations_mg_dl[:, boundary]),
            "innovation_sd_mg_dl": np.nanstd(result.innovations_mg_dl[:, boundary]), "mean_nis": np.nanmean(result.nis[:, boundary])})
    pd.DataFrame(innovation_rows).to_csv(RESULTS / "innovation_by_boundary.csv", index=False)

    primary = []
    for patient_id in sorted(records.patient_id.unique()):
        row = {"patient_id": patient_id}
        for model_name in MODELS:
            row[f"{model_name}_deployment_120_mae"] = patient_forecasting[(patient_forecasting.model == model_name) & (patient_forecasting.patient_id == patient_id) & (patient_forecasting.scenario == "deployment_no_new_events") & (patient_forecasting.scope == "endpoint") & (patient_forecasting.horizon_minutes == 120)].mae_mg_dl.iloc[0]
            row[f"{model_name}_open_24h_mae"] = patient_open[(patient_open.model == model_name) & (patient_open.patient_id == patient_id) & (patient_open.scope == "trajectory") & (patient_open.horizon_hours == 24)].mae_mg_dl.iloc[0]
            row[f"{model_name}_open_48h_mae"] = patient_open[(patient_open.model == model_name) & (patient_open.patient_id == patient_id) & (patient_open.scope == "trajectory") & (patient_open.horizon_hours == 48)].mae_mg_dl.iloc[0]
        row["U1_minus_A0_deployment_120"] = row["U1_deployment_120_mae"] - row["A0_deployment_120_mae"]
        row["U2_minus_P2_fixed_deployment_120"] = row["U2_deployment_120_mae"] - row["P2_fixed_deployment_120_mae"]
        row["U2_minus_P2_fixed_open_24h"] = row["U2_open_24h_mae"] - row["P2_fixed_open_24h_mae"]
        row["U2_minus_P2_fixed_open_48h"] = row["U2_open_48h_mae"] - row["P2_fixed_open_48h_mae"]
        primary.append(row)
    pd.DataFrame(primary).to_csv(RESULTS / "per_patient_primary.csv", index=False)

    def macro(table, model_name, **filters):
        part = table[table.model == model_name]
        for key, value in filters.items(): part = part[part[key] == value]
        return float(part[part.aggregation == "patient_macro"].iloc[0].mae_mg_dl)
    references = {"known_120_A0": macro(forecasting, "A0", scenario="known_future_inputs", scope="endpoint", horizon_minutes=120),
        "known_120_P2_fixed": macro(forecasting, "P2_fixed", scenario="known_future_inputs", scope="endpoint", horizon_minutes=120),
        "deployment_120_A0": macro(forecasting, "A0", scenario="deployment_no_new_events", scope="endpoint", horizon_minutes=120),
        "deployment_120_P2_fixed": macro(forecasting, "P2_fixed", scenario="deployment_no_new_events", scope="endpoint", horizon_minutes=120),
        "open_24_A0": macro(open_metrics, "A0", scope="trajectory", horizon_hours=24),
        "open_24_P2_fixed": macro(open_metrics, "P2_fixed", scope="trajectory", horizon_hours=24),
        "open_48_A0": macro(open_metrics, "A0", scope="trajectory", horizon_hours=48),
        "open_48_P2_fixed": macro(open_metrics, "P2_fixed", scope="trajectory", horizon_hours=48)}
    expected = {"known_120_A0": 28.085, "known_120_P2_fixed": 23.945, "deployment_120_A0": 33.297,
        "deployment_120_P2_fixed": 31.009, "open_24_A0": 44.550, "open_24_P2_fixed": 39.954,
        "open_48_A0": 47.771, "open_48_P2_fixed": 43.309}
    write_json(RESULTS / "reference_reproduction.json", {key: {"observed": references[key], "expected_rounded": expected[key],
        "absolute_difference": abs(references[key] - expected[key])} for key in expected})

    def fvalue(model_name, minutes): return macro(forecasting, model_name, scenario="deployment_no_new_events", scope="endpoint", horizon_minutes=minutes)
    def ovalue(model_name, hours): return macro(open_metrics, model_name, scope="trajectory", horizon_hours=hours)
    u2_short_ok = all(fvalue("U2", m) - fvalue("P2_fixed", m) < .5 for m in [30, 60])
    c = classification
    def event(model_name, metric): return float(c[(c.model == model_name) & (c.scenario == "deployment_no_new_events") & (c.horizon_minutes == 120) & (c.event == "hypoglycemia") & (c.aggregation == "pooled")][metric].iloc[0])
    d = duration
    def alerts(model_name): return float(d[(d.model == model_name) & (d.scenario == "deployment") & (d.aggregation == "pooled")].false_alerts_per_patient_day.iloc[0])
    acceptance = {"u2_deployment_120_improvement_at_least_0_5": fvalue("P2_fixed", 120) - fvalue("U2", 120) >= .5,
        "u2_open_24h_improvement_at_least_1": ovalue("P2_fixed", 24) - ovalue("U2", 24) >= 1,
        "u2_open_48h_improvement_at_least_1": ovalue("P2_fixed", 48) - ovalue("U2", 48) >= 1,
        "u2_short_horizon_deterioration_below_0_5": u2_short_ok,
        "u2_hypoglycemia_precision_deterioration_below_0_05": event("U2", "precision") - event("P2_fixed", "precision") > -.05,
        "u2_hypoglycemia_f1_deterioration_below_0_05": event("U2", "f1") - event("P2_fixed", "f1") > -.05,
        "u2_false_alert_increase_below_0_25": alerts("U2") - alerts("P2_fixed") < .25,
        "zero_filter_failures": all(row["transition_failures"] == 0 for row in numerical),
        "zero_cholesky_repairs": all(row["cholesky_repairs"] == 0 for row in numerical)}
    acceptance = {key: bool(value) for key, value in acceptance.items()}; acceptance["all_acceptance_criteria_pass"] = all(acceptance.values())
    write_json(RESULTS / "acceptance_criteria.json", acceptance)
    write_json(RESULTS / "evaluation_counts.json", {"development_patients": 17, "development_origins": 136,
        "validation_patients": 6, "forecast_origins": len(records), "open_loop_episodes": len(selected),
        "test_rows_loaded": False, "future_cgm_updates": False, "compatibility": compatibility,
        "checkpoint_sha256": sha256(PREDICTION / "baseline/model.pt")})
    np.savez_compressed(CACHE / "predictions.npz", actual=target, long_actual=long_target,
        **{f"{model_name}__{scenario}": prediction for model_name, scenarios in forecast_predictions.items() for scenario, prediction in scenarios.items()},
        **{f"{model_name}__open": prediction for model_name, prediction in open_predictions.items()})
    print("phase6 complete", selected_config.name, acceptance, flush=True)


if __name__ == "__main__": main()
