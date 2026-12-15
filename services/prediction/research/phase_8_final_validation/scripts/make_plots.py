#!/usr/bin/env python3
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve(); ROOT = HERE.parents[1]; RESULTS = ROOT / "results"; FIGURES = ROOT / "figures"
FIGURES.mkdir(parents=True, exist_ok=True)
COLORS = {"A0": "#4c78a8", "P2_fixed": "#f58518", "persistence": "#8c8c8c", "linear_trend": "#b9b9b9"}


def main():
    forecast = pd.read_csv(RESULTS / "forecasting_metrics.csv")
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2), sharey=True)
    for ax, scenario, title in zip(axes, ["known_future_inputs", "deployment_no_new_events"], ["Known recorded inputs", "Deployment: no new events"]):
        part = forecast[(forecast.aggregation == "patient_macro") & (forecast.scope == "endpoint") & (forecast.scenario == scenario)]
        for model in ["A0", "P2_fixed", "persistence", "linear_trend"]:
            row = part[part.model == model]; ax.plot(row.horizon_minutes, row.mae_mg_dl, marker="o", label=model, color=COLORS[model], linewidth=2 if model in ["A0", "P2_fixed"] else 1.2)
        ax.set(title=title, xlabel="Forecast horizon (minutes)"); ax.grid(alpha=.25)
    axes[0].set_ylabel("Patient-macro endpoint MAE (mg/dL)")
    axes[0].legend(frameon=False, fontsize=8); fig.tight_layout(); fig.savefig(FIGURES / "01_forecast_mae.png", dpi=180); plt.close(fig)

    opened = pd.read_csv(RESULTS / "open_loop_metrics.csv")
    part = opened[(opened.aggregation == "patient_macro") & (opened.scope == "trajectory")]
    fig, ax = plt.subplots(figsize=(6.8, 4.2))
    for model in ["A0", "P2_fixed"]:
        row = part[part.model == model]; ax.plot(row.horizon_hours, row.mae_mg_dl, marker="o", label=model, color=COLORS[model], linewidth=2)
    ax.set(title="Recorded-input open-loop drift", xlabel="Open-loop horizon (hours)", ylabel="Patient-macro trajectory MAE (mg/dL)"); ax.grid(alpha=.25); ax.legend(frameon=False)
    fig.tight_layout(); fig.savefig(FIGURES / "02_open_loop_drift.png", dpi=180); plt.close(fig)

    cf = pd.read_csv(RESULTS / "counterfactual_response_metrics.csv")
    summary = cf.groupby(["model", "scenario"]).response_mae_mg_dl.mean().reset_index()
    scenarios = [x for x in summary.scenario.unique() if x != "factual"]
    x = np.arange(len(scenarios)); width = .38
    fig, ax = plt.subplots(figsize=(10.5, 4.8))
    for offset, model in [(-width/2, "A0"), (width/2, "P2_fixed")]:
        values = summary[summary.model == model].set_index("scenario").loc[scenarios].response_mae_mg_dl
        ax.bar(x + offset, values, width, label=model, color=COLORS[model])
    ax.set(title="Independent simulator treatment-response error", ylabel="Response-change MAE (mg/dL)", xticks=x, xticklabels=[s.replace("_", "\n") for s in scenarios]); ax.legend(frameon=False); ax.grid(axis="y", alpha=.25)
    fig.tight_layout(); fig.savefig(FIGURES / "03_counterfactual_response.png", dpi=180); plt.close(fig)


if __name__ == "__main__": main()
