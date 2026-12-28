"""High-resolution figures for the locked single-checkpoint comparison."""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from phase29_selection import OUT,verify_lock
from run_phase29 import WORK,BOLUS_ARMS

FIGURES=OUT/"figures"
BLUE="#2878a9"
ORANGE="#de8137"
GREEN="#418b69"
INK="#182b3a"
MUTED="#536579"


def frame_title(fig,title,subtitle):
    fig.text(.075,.935,title,fontsize=23,weight="bold",color=INK)
    fig.text(.075,.875,subtitle,fontsize=11.5,color=MUTED)


def clean_axis(ax):
    ax.spines[["top","right"]].set_visible(False)
    ax.grid(axis="y",color="#e0e5e9",lw=.8)
    ax.set_axisbelow(True)


def save(fig,stem):
    for ext in ("png","pdf"):
        fig.savefig(FIGURES/f"{stem}.{ext}",dpi=300,facecolor="white")
    plt.close(fig)


def rolling_graph():
    df=pd.read_csv(WORK/"rolling_adolescent008.csv",parse_dates=["timestamp"])
    from common import read_json
    audit=read_json(OUT/"rolling_audit.json")
    fig,ax=plt.subplots(figsize=(17.5,6.3),facecolor="white")
    fig.subplots_adjust(left=.075,right=.98,top=.81,bottom=.22)
    frame_title(fig,"Adolescent#008 — rolling 60-minute glucose forecasts","January 2–5, 2027 · 853 matched targets · deployment proxy · R6 seed 123")
    ax.axhspan(70,180,color="#e5f1e7",zorder=0)
    ax.plot(df.timestamp,df.actual_cgm_mg_dl,color=BLUE,lw=1.35,label="Actual CGM")
    ax.plot(df.timestamp,df.A0_mg_dl,color="#5e6570",lw=1.25,ls="--",label="A0 prediction")
    ax.plot(df.timestamp,df.R6_seed123_mg_dl,color=ORANGE,lw=1.4,label="R6 seed 123 prediction")
    ax.set_xlim(df.timestamp.iloc[0],df.timestamp.iloc[-1]);ax.set_ylim(bottom=0)
    ax.xaxis.set_major_locator(mdates.HourLocator(byhour=[0,12]));ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d\n%H:%M"))
    ax.set_ylabel("Glucose (mg/dL)",fontsize=12);ax.set_xlabel("Dataset target timestamp",fontsize=12,labelpad=8)
    clean_axis(ax);ax.legend(loc="lower left",ncol=3,framealpha=.96,fontsize=10.5)
    ax.text(.99,.96,f"60-min MAE: A0 {audit['A0_mae']:.3f} · R6 {audit['R6_mae']:.3f} mg/dL",transform=ax.transAxes,ha="right",va="top",fontsize=11,bbox={"boxstyle":"round,pad=.45","fc":"white","ec":"#d5dde3"})
    fig.text(.075,.055,"Every forecast uses the preceding observed 24-hour history. The first valid +60-minute target is January 2 at 01:00.\nFuture events after the origin are unknown; shaded band marks 70–180 mg/dL.",fontsize=10.5,color=MUTED)
    save(fig,"rolling_adolescent008")


def mae_graph():
    table=pd.read_csv(OUT/"forecast_mae_every_step.csv")
    fig,ax=plt.subplots(figsize=(12,6.2),facecolor="white")
    fig.subplots_adjust(left=.085,right=.97,top=.81,bottom=.19)
    frame_title(fig,"Endpoint error versus forecast horizon","12,870 matched Padova testing windows · deployment proxy · frozen seed 123")
    ax.axvspan(120,360,color="#edf1f4");ax.axvline(120,color="#7c8791",ls="--",lw=1.2)
    ax.plot(table.horizon_min,table.A0_mae,color=BLUE,lw=2.5,label="A0")
    ax.plot(table.horizon_min,table.R6_mae,color=ORANGE,lw=2.5,label="R6 seed 123")
    selected=table[table.horizon_min.isin([5,30,60,90,120,180,240,300,360])]
    ax.scatter(selected.horizon_min,selected.A0_mae,color=BLUE,s=28,zorder=5)
    ax.scatter(selected.horizon_min,selected.R6_mae,color=ORANGE,s=28,zorder=5)
    ax.set_xlim(0,360);ax.set_ylim(bottom=0);ax.set_xticks([0,30,60,90,120,180,240,300,360])
    ax.set_xlabel("Prediction horizon (minutes)",fontsize=12);ax.set_ylabel("Endpoint MAE (mg/dL)",fontsize=12)
    clean_axis(ax);ax.legend(loc="upper left",frameon=False)
    ax.text(125,.065,"Raw physiological continuation after 120 min",transform=ax.get_xaxis_transform(),fontsize=10,color=MUTED)
    fig.text(.075,.045,"R6 output corrections remain within their trained 120-minute horizon. No seeds are averaged.",fontsize=10.8,color=MUTED)
    save(fig,"forecast_mae_horizons")


def accuracy_graph():
    table=pd.read_csv(OUT/"forecast_endpoint_comparison.csv")
    fig,axes=plt.subplots(2,2,figsize=(12.4,7.8),sharey=True,sharex=True,facecolor="white")
    fig.subplots_adjust(left=.085,right=.97,top=.79,bottom=.16,hspace=.34,wspace=.14)
    frame_title(fig,"Threshold accuracy by glucose range","12,870 common testing windows · strict absolute-error thresholds · R6 seed 123")
    for ax,key,label in zip(axes.flat,["low_","normal_","high_",""],["Low (<70 mg/dL)","Normal (70–180 mg/dL)","High (>180 mg/dL)","Overall"],strict=True):
        ax.axvspan(120,360,color="#edf1f4");ax.axvline(120,color="#939da6",ls="--",lw=1.)
        ax.plot(table.horizon_min,100*table[f"A0_{key}threshold_accuracy"],color=BLUE,marker="o",ms=4,lw=1.8,label="A0")
        ax.plot(table.horizon_min,100*table[f"R6_{key}threshold_accuracy"],color=ORANGE,marker="o",ms=4,lw=1.8,label="R6 seed 123")
        ax.set_xlim(0,360);ax.set_ylim(0,105);ax.set_title(label,color=INK,weight="bold",fontsize=12)
        ax.set_xticks([0,60,120,180,240,300,360]);clean_axis(ax)
    axes[0,0].set_ylabel("Accuracy (%)");axes[1,0].set_ylabel("Accuracy (%)")
    axes[1,0].set_xlabel("Horizon (minutes)");axes[1,1].set_xlabel("Horizon (minutes)")
    handles,labels=axes[0,0].get_legend_handles_labels();fig.legend(handles,labels,ncol=2,frameon=False,loc="lower center",bbox_to_anchor=(.5,.055))
    fig.text(.075,.025,"Correct when absolute error <22 mg/dL for low/normal or <30 mg/dL for high glucose.",fontsize=10,color=MUTED)
    save(fig,"forecast_accuracy_ranges")


def bolus_trajectory():
    df=pd.read_csv(WORK/"bolus_example_adolescent003.csv",parse_dates=["timestamp"])
    fig,axes=plt.subplots(2,2,figsize=(13.7,7.6),sharex=True,sharey="row",facecolor="white",gridspec_kw={"height_ratios":[2.4,1]})
    fig.subplots_adjust(left=.075,right=.97,top=.81,bottom=.16,hspace=.14,wspace=.12)
    frame_title(fig,"Recorded versus optimized bolus simulation","Adolescent#003 · January 8, 2027 · same recorded initial history · model-specific simulated outcomes")
    max_dose=max(df.Recorded_bolus.max(),df.A0_optimized_bolus.max(),df['R6-123_optimized_bolus'].max())
    for col,model in enumerate(("A0","R6-123")):
        ax,doseax=axes[0,col],axes[1,col]
        ax.axhspan(70,180,color="#e5f1e7");ax.plot(df.timestamp,df.Actual,color=BLUE,lw=1.3,label="Actual CGM")
        ax.plot(df.timestamp,df[f"{model}_recorded"],color=ORANGE,lw=1.45,label="Recorded-dose simulation")
        ax.plot(df.timestamp,df[f"{model}_optimized"],color=GREEN,lw=1.45,label="Optimized-dose simulation")
        ax.set_title("A0" if model=="A0" else "R6 seed 123",weight="bold",color=INK,fontsize=14)
        rec=df.Recorded_bolus;opt=df[f"{model}_optimized_bolus"]
        doseax.vlines(df.timestamp[rec>0],0,rec[rec>0],color=BLUE,lw=2.2,alpha=.85,label="Recorded bolus")
        doseax.vlines(df.timestamp[opt>0],0,opt[opt>0],color=GREEN,lw=1.55,label="Optimized bolus")
        doseax.scatter(df.timestamp[rec>0],rec[rec>0],color=BLUE,s=16)
        doseax.scatter(df.timestamp[opt>0],opt[opt>0],color=GREEN,s=16)
        doseax.set_ylim(0,max(1.,max_dose*1.15));doseax.set_xlim(df.timestamp.iloc[0],df.timestamp.iloc[-1])
        doseax.xaxis.set_major_locator(mdates.HourLocator(byhour=[0,6,12,18]));doseax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        doseax.set_xlabel("Dataset timestamp")
        clean_axis(ax);clean_axis(doseax)
    axes[0,0].set_ylabel("Glucose (mg/dL)");axes[1,0].set_ylabel("Bolus (U)")
    for ix,anchor in ((0,(.075,.045)),(1,(.97,.045))):
        handles,labels=axes[ix,0].get_legend_handles_labels()
        fig.legend(handles,labels,ncol=3 if ix==0 else 2,frameon=False,loc="lower left" if ix==0 else "lower right",bbox_to_anchor=anchor,fontsize=10)
    fig.text(.075,.012,"Offline simulation only. Each model generates its own outcome trajectory; no later actual CGM feedback.",fontsize=10,color=MUTED)
    save(fig,"bolus_patient_day")


def bolus_outcomes():
    data=pd.read_csv(OUT/"bolus_comparison.csv",index_col="arm").loc[list(BOLUS_ARMS)]
    labels=["Actual dataset","A0 recorded","A0 optimized","R6 recorded","R6 optimized"]
    fig,axes=plt.subplots(1,2,figsize=(15.2,6.8),facecolor="white",gridspec_kw={"width_ratios":[1.5,1]})
    fig.subplots_adjust(left=.145,right=.97,top=.8,bottom=.2,wspace=.34)
    frame_title(fig,"Bolus optimizer outcomes","3,949 matched patient-days · 23 patients · equal-patient weighting · R6 seed 123")
    y=np.arange(5);low=data.below_70_pct.to_numpy();tir=data.time_in_range_pct.to_numpy();high=data.above_180_pct.to_numpy()
    ax=axes[0];ax.barh(y,low,color="#cc7373",label="Below 70");ax.barh(y,tir,left=low,color="#6ca98b",label="70–180");ax.barh(y,high,left=low+tir,color="#e6aa63",label="Above 180")
    for i, (l,m,h) in enumerate(zip(low,tir,high)):
        ax.text(l+m/2,i,f"{m:.2f}%",ha="center",va="center",color="white",weight="bold",fontsize=11)
        if l>=3.5:ax.text(l/2,i,f"{l:.1f}",ha="center",va="center",color="white",fontsize=9)
    ax.set_yticks(y,labels);ax.invert_yaxis();ax.set_xlim(0,100);ax.set_xlabel("Glucose time distribution (%)");ax.set_title("Time in and outside range",weight="bold",color=INK)
    ax.legend(loc="lower center",bbox_to_anchor=(.5,-.29),ncol=3,frameon=False,fontsize=10)
    ax.spines[["right","top","left"]].set_visible(False)
    ax=axes[1];bar=ax.barh(y,data.below_54_pct,color=["#a0aebe",BLUE,BLUE,ORANGE,ORANGE]);ax.invert_yaxis();ax.set_yticks(y,labels)
    ax.bar_label(bar,labels=[f"{x:.3f}%" for x in data.below_54_pct],padding=4,fontsize=10);ax.set_xlim(0,data.below_54_pct.max()*1.25)
    ax.set_xlabel("Time below 54 mg/dL (%)");ax.set_title("Severe-low exposure",weight="bold",color=INK);ax.spines[["right","top","left"]].set_visible(False)
    fig.text(.075,.035,"Recorded and optimized outcomes are model-generated, with self-evaluation bias. Actual CGM is measured in the original virtual-patient dataset.",fontsize=10.5,color=MUTED)
    save(fig,"bolus_outcomes")


def main():
    verify_lock();FIGURES.mkdir(exist_ok=True)
    rolling_graph();mae_graph();accuracy_graph();bolus_trajectory();bolus_outcomes()


if __name__=="__main__":
    main()
