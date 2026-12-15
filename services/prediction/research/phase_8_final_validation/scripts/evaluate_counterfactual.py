#!/usr/bin/env python3
"""Evaluate A0 and P2_fixed against independent simulator counterfactuals."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch

HERE = Path(__file__).resolve(); ROOT = HERE.parents[1]
RESULTS = ROOT / "results"; CACHE = ROOT / "cache"; PREDICTION = HERE.parents[3]
PHASE5 = PREDICTION / "research" / "phase_5_calibration"
sys.path.insert(0, str(PHASE5 / "scripts"))
from common import apply_correction, build_model, frozen_theta, optimize  # noqa: E402
sys.path.insert(0, str(PREDICTION / "research" / "phase_0_5_baseline" / "scripts"))
import evaluate_baseline as phase05  # noqa: E402


def metrics(error):
    values = np.asarray(error, dtype=float)
    return {"mae_mg_dl": float(np.abs(values).mean()), "rmse_mg_dl": float(np.sqrt(np.mean(values ** 2))),
            "bias_mg_dl": float(values.mean())}


def announced_from_consumed(values):
    values = np.asarray(values, float); announced = np.zeros_like(values); start = None
    for i, value in enumerate(values):
        if value > 0 and start is None: start = i
        if start is not None and (value <= 0 or i == len(values) - 1):
            stop = i if value <= 0 else i + 1; announced[start] = values[start:stop].sum(); start = None
    return announced


def main():
    torch.set_num_threads(1)
    loaded, _ = phase05.authorized_load(); model = build_model(loaded).eval()
    for parameter in model.parameters(): parameter.requires_grad_(False)
    frame = pd.read_parquet(PREDICTION / "model_ready_5min.parquet", filters=[("split", "==", "testing")])
    frame["timestamp"] = pd.to_datetime(frame.timestamp)
    groups = {(d, p): g.sort_values("timestamp").reset_index(drop=True) for (d, p), g in frame.groupby(["dataset", "patient_id"])}
    minute = pd.read_csv(CACHE / "counterfactual_source" / "reference_minute.csv", parse_dates=["origin", "interval_end"])
    calibration = pd.read_csv(RESULTS / "calibration.csv").set_index("patient_id")
    scenario_manifest = pd.read_csv(RESULTS / "counterfactual_scenarios.csv")
    records, histories, futures, targets = [], [], [], []
    for (patient_id, scenario), part in minute.groupby(["patient_id", "scenario"], sort=True):
        part = part.sort_values("minute").reset_index(drop=True); assert len(part) == 240
        origin = pd.Timestamp(part.origin.iloc[0]); group = groups[("PadovaBaseline", patient_id)]
        index = int(np.flatnonzero(group.timestamp.to_numpy() == origin.to_datetime64())[0]); assert index >= 288
        history = group.loc[index - 288:index, list(optimize.FEATURES)].to_numpy(np.float32)
        carbs = announced_from_consumed(part.carbs_g.to_numpy())
        future = np.stack([part.basal_rate_u_per_hour.to_numpy().reshape(48, 5).mean(1),
                           part.bolus_u.to_numpy().reshape(48, 5).sum(1),
                           carbs.reshape(48, 5).sum(1)], axis=1).astype(np.float32)
        target = part.reference_glucose_mg_dl.to_numpy().reshape(48, 5)[:, -1].astype(np.float32)
        records.append({"patient_id": patient_id, "scenario": scenario, "origin": origin})
        histories.append(history); futures.append(future); targets.append(target)
    records = pd.DataFrame(records); histories = torch.from_numpy(np.stack(histories)); futures = torch.from_numpy(np.stack(futures)); targets = np.stack(targets)
    base = frozen_theta(model, histories); corrected = []
    for i, row in records.iterrows():
        factors = calibration.loc[row.patient_id, ["factor_tmax_i", "factor_tmax_g", "factor_egp0"]].to_numpy(float)
        corrected.append(apply_correction(base[i], "P2", torch.as_tensor(np.log(factors), dtype=base.dtype)))
    corrected = torch.stack(corrected)
    predictions = {}
    with torch.inference_mode():
        predictions["A0"] = optimize.simulate(histories, futures, base, 70., 5).numpy()
        predictions["P2_fixed"] = optimize.simulate(histories, futures, corrected, 70., 5).numpy()
    summary, detail, response_rows = [], [], []
    factual_index = {row.patient_id: i for i, row in records[records.scenario == "factual"].iterrows()}
    for model_name, prediction in predictions.items():
        for i, row in records.iterrows():
            error = prediction[i] - targets[i]
            peak_pred, peak_ref = int(np.argmax(prediction[i])), int(np.argmax(targets[i]))
            nadir_pred, nadir_ref = int(np.argmin(prediction[i])), int(np.argmin(targets[i]))
            detail.append({"model": model_name, "patient_id": row.patient_id, "scenario": row.scenario, **metrics(error),
                "peak_glucose_error_mg_dl": float(prediction[i, peak_pred] - targets[i, peak_ref]),
                "peak_timing_error_minutes": (peak_pred - peak_ref) * 5,
                "nadir_glucose_error_mg_dl": float(prediction[i, nadir_pred] - targets[i, nadir_ref]),
                "nadir_timing_error_minutes": (nadir_pred - nadir_ref) * 5,
                "reference_hypoglycemia": bool((targets[i] < 70).any()), "predicted_hypoglycemia": bool((prediction[i] < 70).any()),
                "reference_hyperglycemia": bool((targets[i] > 180).any()), "predicted_hyperglycemia": bool((prediction[i] > 180).any())})
            if row.scenario != "factual":
                fi = factual_index[row.patient_id]
                reference_change = targets[i] - targets[fi]; predicted_change = prediction[i] - prediction[fi]
                endpoint_ref, endpoint_pred = reference_change[-1], predicted_change[-1]
                response_rows.append({"model": model_name, "patient_id": row.patient_id, "scenario": row.scenario,
                    **{f"response_{key}": value for key, value in metrics(predicted_change - reference_change).items()},
                    "reference_endpoint_change_mg_dl": endpoint_ref, "predicted_endpoint_change_mg_dl": endpoint_pred,
                    "endpoint_direction_correct": bool(np.sign(endpoint_ref) == np.sign(endpoint_pred)),
                    "reference_peak_change_mg_dl": float(np.max(np.abs(reference_change))),
                    "predicted_peak_change_mg_dl": float(np.max(np.abs(predicted_change)))})
    detail = pd.DataFrame(detail); response = pd.DataFrame(response_rows)
    for model_name in predictions:
        part = detail[detail.model == model_name]; resp = response[response.model == model_name]
        summary.append({"model": model_name, "patients": part.patient_id.nunique(), "scenarios": len(part),
            "trajectory_mae_mg_dl": part.mae_mg_dl.mean(), "trajectory_rmse_mg_dl": part.rmse_mg_dl.mean(),
            "trajectory_bias_mg_dl": part.bias_mg_dl.mean(), "response_mae_mg_dl": resp.response_mae_mg_dl.mean(),
            "response_rmse_mg_dl": resp.response_rmse_mg_dl.mean(), "response_bias_mg_dl": resp.response_bias_mg_dl.mean(),
            "endpoint_direction_accuracy": resp.endpoint_direction_correct.mean(),
            "hypoglycemia_scenario_accuracy": (part.reference_hypoglycemia == part.predicted_hypoglycemia).mean(),
            "hyperglycemia_scenario_accuracy": (part.reference_hyperglycemia == part.predicted_hyperglycemia).mean(),
            "numerical_failures": int((~np.isfinite(predictions[model_name])).sum())})
    pd.DataFrame(summary).to_csv(RESULTS / "counterfactual_summary.csv", index=False)
    detail.to_csv(RESULTS / "counterfactual_metrics.csv", index=False)
    response.to_csv(RESULTS / "counterfactual_response_metrics.csv", index=False)
    paired = []
    rng = np.random.default_rng(20261215)
    for label, table, column in [("absolute_trajectory_mae", detail, "mae_mg_dl"),
                                 ("response_change_mae", response, "response_mae_mg_dl")]:
        patient = table.groupby(["model", "patient_id"])[column].mean().unstack(0)
        delta = patient["P2_fixed"] - patient["A0"]
        draws = np.array([rng.choice(delta.to_numpy(), len(delta), replace=True).mean() for _ in range(10000)])
        positive = (-delta).clip(lower=0)
        paired.append({"outcome": label, "difference_p2_minus_a0": delta.mean(),
            "percentage_change": 100 * delta.mean() / patient["A0"].mean(),
            "bootstrap_95_ci_low": np.quantile(draws, .025), "bootstrap_95_ci_high": np.quantile(draws, .975),
            "patients_improved": int((delta < 0).sum()), "patients_worsened": int((delta > 0).sum()),
            "minimum_loo_difference": min(delta.drop(index=p).mean() for p in delta.index),
            "maximum_loo_difference": max(delta.drop(index=p).mean() for p in delta.index),
            "maximum_positive_gain_fraction": positive.max() / positive.sum() if positive.sum() else np.nan})
    pd.DataFrame(paired).to_csv(RESULTS / "counterfactual_statistical_comparison.csv", index=False)
    scenario_manifest.to_csv(RESULTS / "counterfactual_scenarios.csv", index=False)
    np.savez_compressed(CACHE / "counterfactual_predictions.npz", targets=targets, **predictions)
    print(pd.DataFrame(summary).to_string(index=False))


if __name__ == "__main__": main()
