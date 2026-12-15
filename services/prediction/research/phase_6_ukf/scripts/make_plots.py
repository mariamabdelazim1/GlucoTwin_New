#!/usr/bin/env python3
"""Generate Phase 6 scientific plots from committed compact tables."""
from pathlib import Path
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve(); ROOT = HERE.parents[1]; RESULTS = ROOT / "results"; FIGURES = ROOT / "figures"
FIGURES.mkdir(parents=True, exist_ok=True)
COLORS = {"A0": "#6b7280", "P2_fixed": "#2563eb", "U1": "#d97706", "U2": "#dc2626"}


def finish(name, ylabel):
    plt.ylabel(ylabel); plt.grid(axis="y", alpha=.2); plt.legend(frameon=False); plt.tight_layout()
    plt.savefig(FIGURES / f"{name}.png", dpi=180); plt.close()


def main():
    forecast = pd.read_csv(RESULTS / "forecasting_metrics.csv")
    part = forecast[(forecast.aggregation == "patient_macro") & (forecast.scope == "endpoint") & (forecast.scenario == "deployment_no_new_events")]
    plt.figure(figsize=(7, 4))
    for model in COLORS:
        row = part[part.model == model].sort_values("horizon_minutes")
        plt.plot(row.horizon_minutes, row.mae_mg_dl, marker="o", label=model, color=COLORS[model])
    plt.xlabel("Forecast horizon (minutes)"); finish("01_deployment_forecast_mae", "Endpoint MAE (mg/dL)")

    opened = pd.read_csv(RESULTS / "open_loop_metrics.csv")
    part = opened[(opened.aggregation == "patient_macro") & (opened.scope == "trajectory")]
    plt.figure(figsize=(7, 4))
    for model in COLORS:
        row = part[part.model == model].sort_values("horizon_hours")
        plt.plot(row.horizon_hours, row.mae_mg_dl, marker="o", label=model, color=COLORS[model])
    plt.xlabel("Open-loop horizon (hours)"); finish("02_open_loop_mae", "Trajectory MAE (mg/dL)")

    innovation = pd.read_csv(RESULTS / "innovation_by_boundary.csv")
    plt.figure(figsize=(7, 4))
    for model in ["U1", "U2"]:
        row = innovation[innovation.model == model]
        plt.plot(row.minutes_from_replay_start, row.innovation_bias_mg_dl, label=model, color=COLORS[model])
    plt.axhline(0, color="#6b7280", linewidth=1); plt.xlabel("Minutes from replay start")
    finish("03_innovation_bias", "Mean innovation (mg/dL)")

    states = pd.read_csv(RESULTS / "initial_state_differences.csv")
    pivot = states.pivot(index="state", columns="model", values="mean_absolute_difference").loc[["Q1", "Q2", "S1", "S2", "I", "X1", "X2", "X3", "D1", "D2"]]
    scales = np.array([12., 12., 120., 120., 8., .004, .012, .08, 8., 8.])
    x = np.arange(len(pivot)); width = .36; plt.figure(figsize=(8, 4))
    plt.bar(x - width / 2, pivot.U1 / scales, width, label="U1", color=COLORS["U1"])
    plt.bar(x + width / 2, pivot.U2 / scales, width, label="U2", color=COLORS["U2"])
    plt.xticks(x, pivot.index); plt.xlabel("State"); finish("04_state_differences", "Mean absolute difference / state scale")

    patients = pd.read_csv(RESULTS / "per_patient_primary.csv").sort_values("U2_minus_P2_fixed_deployment_120")
    plt.figure(figsize=(8, 4)); colors = ["#16a34a" if x < 0 else "#dc2626" for x in patients.U2_minus_P2_fixed_deployment_120]
    plt.barh(patients.patient_id, patients.U2_minus_P2_fixed_deployment_120, color=colors)
    plt.axvline(0, color="#6b7280", linewidth=1); plt.xlabel("U2 minus P2_fixed deployment 120-minute MAE (mg/dL)")
    plt.tight_layout(); plt.savefig(FIGURES / "05_patient_changes.png", dpi=180); plt.close()
    print("saved", len(list(FIGURES.glob("*.png"))), "plots")


if __name__ == "__main__": main()
