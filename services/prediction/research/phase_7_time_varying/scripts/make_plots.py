#!/usr/bin/env python3
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE=Path(__file__).resolve(); ROOT=HERE.parents[1]; RESULTS=ROOT/"results"; FIGURES=ROOT/"figures"; FIGURES.mkdir(parents=True,exist_ok=True)
COLORS={"A0":"#6b7280","P2_fixed":"#2563eb","V1":"#16a34a","V2":"#d97706","V3":"#7c3aed","V4":"#dc2626"}
def finish(name,ylabel):
    plt.ylabel(ylabel); plt.grid(axis="y",alpha=.2); plt.legend(frameon=False,ncol=2); plt.tight_layout(); plt.savefig(FIGURES/f"{name}.png",dpi=180); plt.close()
def main():
    forecast=pd.read_csv(RESULTS/"forecasting_metrics.csv"); part=forecast[(forecast.aggregation=="patient_macro")&(forecast.scope=="endpoint")&(forecast.scenario=="deployment_no_new_events")]
    plt.figure(figsize=(7,4))
    for model,color in COLORS.items(): row=part[part.model==model].sort_values("horizon_minutes"); plt.plot(row.horizon_minutes,row.mae_mg_dl,marker="o",label=model,color=color)
    plt.xlabel("Forecast horizon (minutes)"); finish("01_deployment_forecast_mae","Endpoint MAE (mg/dL)")
    opened=pd.read_csv(RESULTS/"open_loop_metrics.csv"); part=opened[(opened.aggregation=="patient_macro")&(opened.scope=="trajectory")]
    plt.figure(figsize=(7,4))
    for model,color in COLORS.items(): row=part[part.model==model].sort_values("horizon_hours"); plt.plot(row.horizon_hours,row.mae_mg_dl,marker="o",label=model,color=color)
    plt.xlabel("Open-loop horizon (hours)"); finish("02_open_loop_mae","Trajectory MAE (mg/dL)")
    profiles=pd.read_csv(RESULTS/"learned_profiles.csv"); blocks=["00–06","06–12","12–18","18–24"]
    fig,axes=plt.subplots(2,3,figsize=(11,7),sharex=True)
    for ax,(patient,group) in zip(axes.flat,profiles.groupby("patient_id")):
        v1=group[group.model=="V1"].iloc[0]; v2=group[group.model=="V2"].iloc[0]
        ax.plot(blocks,[v1[f"si_{i}"] for i in range(4)],marker="o",label="V1 SI",color=COLORS["V1"]); ax.plot(blocks,[v2[f"egp_{i}"] for i in range(4)],marker="s",label="V2 EGP0",color=COLORS["V2"]); ax.axhline(1,color="#6b7280",lw=1); ax.set_title(patient); ax.set_ylim(.8,1.2)
    handles,labels=axes[0,0].get_legend_handles_labels(); fig.legend(handles,labels,loc="upper center",ncol=2,frameon=False); fig.tight_layout(rect=[0,.0,1,.95]); fig.savefig(FIGURES/"03_learned_profiles.png",dpi=180); plt.close(fig)
    drift=pd.read_csv(RESULTS/"time_block_drift.csv").groupby(["model","block"],as_index=False).mae_mg_dl.mean(); plt.figure(figsize=(7,4))
    for model in ["P2_fixed","V1","V4"]: row=drift[drift.model==model]; plt.plot(blocks,row.mae_mg_dl,marker="o",label=model,color=COLORS[model])
    plt.xlabel("Simulator-local time block"); finish("04_time_block_drift","Open-loop MAE (mg/dL)")
    patients=pd.read_csv(RESULTS/"per_patient_primary.csv").sort_values("V1_minus_P2_open_48"); plt.figure(figsize=(8,4)); values=patients.V1_minus_P2_open_48; plt.barh(patients.patient_id,values,color=["#16a34a" if x<0 else "#dc2626" for x in values]); plt.axvline(0,color="#6b7280",lw=1); plt.xlabel("V1 minus P2_fixed 48-hour MAE (mg/dL)"); plt.tight_layout(); plt.savefig(FIGURES/"05_patient_open48_changes.png",dpi=180); plt.close()
    print("saved",len(list(FIGURES.glob('*.png'))),"plots")
if __name__=="__main__": main()
