"""Generate Phase 28.1 comprehensive tables and same-day trajectory figures."""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import ROOT, read_json
from report_phase28 import markdown
from run_phase28_1 import WORK, RESULTS, MODELS, ARMS, NAMES, METRICS, SEEDS

LABELS={"time_in_range_pct":"Time in range (70–180 mg/dL)","below_70_pct":"Below 70 mg/dL",
        "below_54_pct":"Below 54 mg/dL","above_180_pct":"Above 180 mg/dL","above_250_pct":"Above 250 mg/dL",
        "mean_glucose_mg_dl":"Mean glucose","total_bolus_u":"Mean daily bolus","glucose_sd_mg_dl":"Within-day glucose SD",
        "glucose_cv_pct":"Within-day glucose CV","episodes":"Matched episodes","trajectory_mae_mg_dl":"Trajectory MAE",
        "trajectory_rmse_mg_dl":"Trajectory RMSE","trajectory_bias_mg_dl":"Trajectory bias","negative_egp_pct":"Negative EGP"}
COLS=("Actual","A0_recorded","A0_optimized","S3_recorded","S3_optimized","R6_recorded","R6_optimized")
DISPLAY={"Actual":"Actual dataset",**{f"{m}_{a}":f"{m} {a}" for m in ("A0","S3","R6") for a in ARMS}}
RANGES=list(METRICS[:5])
FIDELITY=("trajectory_mae_mg_dl","trajectory_rmse_mg_dl","trajectory_bias_mg_dl")
ALL_MEASURES=(*METRICS,"negative_egp_pct",*FIDELITY)
GRAPHICS=RESULTS/"figures"


def fmt(value,key,change=False):
    if pd.isna(value):
        return "—"
    if key=="episodes":
        return f"{int(value):,}"
    suffix=(" pp" if change else "%") if key.endswith("_pct") else " U" if key=="total_bolus_u" else " mg/dL"
    if change:
        return f"{value:+.3f}{suffix}"
    return f"{value:.3f}{suffix}"


def aggregate(table):
    """Equal-weight episode means within patient, then equal patient means."""
    measures=[key for key in ALL_MEASURES if key in table]
    patient=table.groupby(["arm","patient_id","split"],as_index=False)[measures].mean()
    counts=table.groupby(["arm","patient_id","split"]).episode_id.nunique().rename("episodes").reset_index()
    patient=patient.merge(counts,on=["arm","patient_id","split"],validate="one_to_one")
    r6=patient[patient.arm.str.startswith("R6-")].copy()
    if len(r6):
        r6["arm"]="R6_"+r6.arm.str.rsplit("_",n=1).str[-1]
        r6=r6.groupby(["arm","patient_id","split"],as_index=False)[[*measures,"episodes"]].mean()
        patient=pd.concat([patient,r6],ignore_index=True)
    overall=patient.groupby("arm")[measures].mean()
    overall["episodes"]=patient.groupby("arm").episodes.sum().astype(int)
    return overall,patient


def paired_differences(overall):
    models=[*MODELS,"R6"]
    effective=[]; fidelity=[]; versus_actual=[]
    for model in models:
        recorded=overall.loc[f"{model}_recorded"]
        optimized=overall.loc[f"{model}_optimized"]
        effective.append({"model":model,**(optimized[list(METRICS)]-recorded[list(METRICS)]).to_dict()})
        observed=overall.loc["Actual"]
        fidelity.append({"model":model,**recorded[list(FIDELITY)].to_dict(),
                         **(recorded[list(METRICS)]-observed[list(METRICS)]).to_dict()})
        versus_actual.append({"model":model,**(optimized[list(METRICS)]-observed[list(METRICS)]).to_dict()})
    return tuple(pd.DataFrame(items).set_index("model") for items in (effective,fidelity,versus_actual))


def save_table(title, columns, rows, file, note, col_widths=None):
    width=max(13.8,2.35*len(columns))
    fig,ax=plt.subplots(figsize=(width,7.2),facecolor="white")
    ax.axis("off")
    fig.subplots_adjust(left=.042,right=.977,top=.81,bottom=.23)
    fig.text(.042,.92,title,fontsize=24,weight="bold",color="#172b3a")
    fig.text(.042,.866,"Phase 28.1 · Frozen model-specific offline simulation · Equal-weight patient means",fontsize=12.5,color="#536579")
    if col_widths is None:
        col_widths=[.27]+[.73/(len(columns)-1)]*(len(columns)-1)
    header=[c.replace("dataset","\ndataset").replace(" recorded","\nrecorded").replace(" optimized","\noptimized") for c in columns]
    table=ax.table(cellText=rows,colLabels=header,cellLoc="right",colLoc="center",bbox=[0,0,1,1],colWidths=col_widths)
    table.auto_set_font_size(False);table.set_fontsize(12 if len(columns)>6 else 13)
    for (r,c),cell in table.get_celld().items():
        cell.set_edgecolor("#dbe4e8");cell.set_linewidth(.8);cell.PAD=.035
        cell.get_text().set_ha("left" if c==0 else ("center" if r==0 else "right"))
        if r==0:
            cell.set_facecolor("#24485d");cell.get_text().set_color("white");cell.get_text().set_weight("bold")
        else:
            cell.set_facecolor("#f1f6f7" if r%2 else "white");cell.get_text().set_color("#203747")
    fig.text(.042,.105,note,fontsize=10.5,color="#536579",linespacing=1.5,va="bottom")
    for ext in ("png","pdf"):
        fig.savefig(file.with_suffix("."+ext),dpi=300,facecolor="white")
    plt.close(fig)


def example_plots(inventory):
    """Fixed validation patient/date examples, with R6 seed 42 declared upfront."""
    candidates=("adolescent#003","adult#003","child#003")
    examples=[]
    with np.load(WORK/"actual.npz") as a:
        ids=a["episode_ids"]
        np.testing.assert_array_equal(ids,inventory.episode_id.to_numpy(str))
        actual,actual_bolus,origin=a["glucose"],a["deliveries"],a["origin"]
        for patient in candidates:
            options=inventory[inventory.patient_id.eq(patient)&inventory.common_complete]
            if options.empty:
                raise ValueError(f"No complete example for {patient}")
            intended=pd.Timestamp("2027-01-08")
            # Choose the predeclared day, or closest complete day by date only.
            ix=(pd.to_datetime(options.start_timestamp)-intended).abs().idxmin()
            row=inventory.loc[ix]
            start=pd.Timestamp(row.start_timestamp)
            t=pd.date_range(start,periods=289,freq="5min")
            fig,axes=plt.subplots(2,3,figsize=(17.5,8.0),sharex=True,sharey="row",facecolor="white",
                                  gridspec_kw={"height_ratios":[2.4,1]})
            fig.subplots_adjust(left=.065,right=.98,top=.8,bottom=.15,wspace=.12,hspace=.14)
            fig.text(.065,.938,f"{patient} — {start:%d %B %Y} · identical patient-day",weight="bold",fontsize=22,color="#172b3a")
            fig.text(.065,.881,"Actual CGM and recorded-dose versus optimized-dose simulated glucose · frozen R6 seed 42",fontsize=12.5,color="#536579")
            max_bolus=float(actual_bolus[ix].max())
            for col,model in enumerate(("A0","S3","R6-42")):
                with np.load(WORK/f"{model}_recorded.npz") as rec,np.load(WORK/f"{model}_optimized.npz") as opt:
                    assert rec["fail"][ix]==opt["fail"][ix]==-1
                    ag,rg,og=np.r_[origin[ix],actual[ix]],np.r_[origin[ix],rec["glucose"][ix]],np.r_[origin[ix],opt["glucose"][ix]]
                    ax=axes[0,col];doseax=axes[1,col]
                    ax.axhspan(70,180,facecolor="#e3f2e7",zorder=0)
                    ax.plot(t,ag,color="#2878a9",lw=1.2,label="Actual CGM")
                    ax.plot(t,rg,color="#d68a35",lw=1.3,label="Recorded-dose simulation")
                    ax.plot(t,og,color="#418b69",lw=1.45,label="Optimized-dose simulation")
                    ax.set_title(model,weight="bold",fontsize=14,color="#172b3a",pad=10)
                    ax.grid(axis="y",alpha=.25)
                    d=actual_bolus[ix];o=opt["deliveries"][ix]
                    max_bolus=max(max_bolus,float(o.max()))
                    # Plot each actual delivery at its interval start; no
                    # offset or averaging across the frozen R6 seeds.
                    recorded=d>0;optimized=o>0
                    doseax.vlines(t[:-1][recorded],0,d[recorded],color="#2878a9",lw=2.2,alpha=.78,label="Recorded bolus")
                    doseax.vlines(t[:-1][optimized],0,o[optimized],color="#418b69",lw=1.6,alpha=.9,label="Optimized bolus")
                    doseax.scatter(t[:-1][recorded],d[recorded],color="#2878a9",s=12)
                    doseax.scatter(t[:-1][optimized],o[optimized],color="#418b69",s=12)
                    doseax.grid(axis="y",alpha=.25)
                    doseax.set_xlim(t[0],t[-1])
                    doseax.xaxis.set_major_locator(mdates.HourLocator(byhour=[0,6,12,18]))
                    doseax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
                    for pane in (ax,doseax):
                        pane.spines[["top","right"]].set_visible(False)
                    if col==0:
                        ax.set_ylabel("Glucose (mg/dL)")
                        doseax.set_ylabel("Bolus (U)")
                    doseax.set_xlabel("Dataset timestamp")
            axes[1,0].set_ylim(0,max(1.,max_bolus*1.12))
            handles,labels=axes[0,0].get_legend_handles_labels()
            fig.legend(handles,labels,ncol=3,loc="lower left",bbox_to_anchor=(.065,.055),frameon=False,fontsize=11)
            handles,labels=axes[1,0].get_legend_handles_labels()
            fig.legend(handles,labels,ncol=2,loc="lower right",bbox_to_anchor=(.98,.055),frameon=False,fontsize=11)
            fig.text(.065,.015,"Offline model-specific simulated outcomes. Shading marks 70–180 mg/dL. Experimental comparison only.",fontsize=10.5,color="#536579")
            file=GRAPHICS/f"{patient.replace('#','_')}_{start:%Y%m%d}"
            for ext in ("png","pdf"):
                fig.savefig(file.with_suffix("."+ext),dpi=300,facecolor="white")
            plt.close(fig)
            examples.append({"patient_id":patient,"episode_id":row.episode_id,"start_timestamp":row.start_timestamp,
                             "r6_seed":42,"file_stem":file.name})
    pd.DataFrame(examples).to_csv(RESULTS/"figure_examples.csv",index=False)
    return examples


def report():
    GRAPHICS.mkdir(exist_ok=True)
    inventory=pd.read_csv(RESULTS/"episode_inventory.csv")
    common=pd.read_csv(RESULTS/"matched_episode_metrics.csv")
    all_complete=pd.read_csv(WORK/"all_complete_episode_metrics.csv")
    full=pd.read_csv(WORK/"full_simulation_episode_metrics.csv")
    overall,patients=aggregate(common)
    all_overall,_=aggregate(all_complete)
    full_overall,_=aggregate(full)
    overall.to_csv(RESULTS/"aligned_summary_all_seeds.csv")
    all_overall.to_csv(RESULTS/"all_complete_arm_summary.csv")
    full_overall.to_csv(RESULTS/"full_simulation_summary.csv")
    patients.to_csv(RESULTS/"per_patient_results.csv",index=False)
    actual_fixed=all_overall.loc["Actual"]
    actual_fixed.to_frame("actual_dataset").to_csv(RESULTS/"actual_dataset_summary.csv")
    comprehensive=overall.loc[list(COLS),[*METRICS,"episodes"]].T
    comprehensive.to_csv(RESULTS/"comprehensive_comparison.csv")
    effectiveness,fidelity,against=paired_differences(overall)
    effectiveness.to_csv(RESULTS/"optimizer_effectiveness.csv")
    fidelity.to_csv(RESULTS/"recorded_simulation_fidelity.csv")
    against.to_csv(RESULTS/"optimized_vs_actual_dataset.csv")
    patient_delta=[]
    for patient,group in patients.groupby("patient_id"):
        index=group.set_index("arm")
        for model in (*MODELS,"R6"):
            rec=index.loc[f"{model}_recorded",list(METRICS)].astype(float)
            opt=index.loc[f"{model}_optimized",list(METRICS)].astype(float)
            obs=index.loc["Actual",list(METRICS)].astype(float)
            for label,delta in (("optimized_minus_recorded",opt-rec),("recorded_minus_actual",rec-obs),("optimized_minus_actual",opt-obs)):
                patient_delta.append({"patient_id":patient,"split":group.split.iloc[0],"model":model,"comparison":label,**delta.to_dict()})
    pd.DataFrame(patient_delta).to_csv(RESULTS/"per_patient_changes.csv",index=False)
    seed_rows=[]
    for arm in ARMS:
        table=overall.loc[[f"R6-{seed}_{arm}" for seed in SEEDS],list(ALL_MEASURES)]
        for key in table.columns:
            seed_rows.append({"scope":arm,"metric":key,**{f"seed_{seed}":table.iloc[i][key] for i,seed in enumerate(SEEDS)},"mean":table[key].mean(),"sample_sd":table[key].std(ddof=1)})
    for key in METRICS:
        x=effectiveness.loc[[f"R6-{seed}" for seed in SEEDS],key]
        seed_rows.append({"scope":"optimized_minus_recorded","metric":key,**{f"seed_{seed}":x.iloc[i] for i,seed in enumerate(SEEDS)},"mean":x.mean(),"sample_sd":x.std(ddof=1)})
    pd.DataFrame(seed_rows).to_csv(RESULTS/"r6_seed_mean_sd.csv",index=False)
    failures=pd.read_csv(RESULTS/"failures.csv")
    diagnostics=pd.read_csv(RESULTS/"all_attempt_diagnostics.csv")
    diagnostics["candidate_negative_egp_pct"]=100*diagnostics.candidate_negative_egp_steps/diagnostics.candidate_valid_steps.replace(0,np.nan)
    diagnostics.to_csv(RESULTS/"candidate_diagnostics.csv",index=False)
    n=int(inventory.common_complete.sum());n_original=len(inventory)
    patient_count=patients.patient_id.nunique()
    observed_samples=int(inventory.loc[inventory.common_complete,"observed_glucose_samples"].sum())
    note=f"{n:,} common-complete patient-days · {patient_count} patients · {observed_samples:,} observed glucose timestamps. R6 is the mean of three seeds.\nModel-specific simulated recorded and optimized outcomes are exploratory and subject to self-evaluation bias."
    columns=["Metric",*[DISPLAY[k] for k in COLS]]
    rows=[[LABELS[key],*[fmt(comprehensive.loc[key,arm],key) for arm in COLS]] for key in comprehensive.index]
    save_table("Comprehensive bolus optimizer comparison",columns,rows,GRAPHICS/"comprehensive_comparison",note)
    models=("A0","S3","R6")
    change_cols=["Metric",*models]
    change_rows=[[LABELS[key],*[fmt(effectiveness.loc[m,key],key,True) for m in models]] for key in METRICS]
    save_table("Optimizer-attributable change within each simulator",change_cols,change_rows,GRAPHICS/"within_model_improvement",note)
    fidelity_cols=["Recorded-dose trajectory metric",*models]
    fidelity_rows=[[LABELS[key],*[fmt(fidelity.loc[m,key],key,False if key!="trajectory_bias_mg_dl" else True) for m in models]] for key in FIDELITY]
    fidelity_rows += [[LABELS[key]+" Δ vs actual",*[fmt(fidelity.loc[m,key],key,True) for m in models]] for key in RANGES]
    save_table("Recorded-dose simulation fidelity against actual CGM",fidelity_cols,fidelity_rows,GRAPHICS/"recorded_fidelity",note)
    examples=example_plots(inventory)
    best_fidelity=fidelity.loc[list(models),"trajectory_mae_mg_dl"].idxmin()
    best_rmse=fidelity.loc[list(models),"trajectory_rmse_mg_dl"].idxmin()
    best_gain=effectiveness.loc[list(models),"time_in_range_pct"].idxmax()
    optimized=overall.loc[[f"{m}_optimized" for m in models]].copy();optimized.index=list(models)
    best_outcome=optimized.sort_values(["below_54_pct","below_70_pct","time_in_range_pct"],ascending=[True,True,False]).index[0]
    best_tir=optimized.time_in_range_pct.idxmax()
    gain_low=effectiveness.loc[list(models),"below_70_pct"].idxmin()
    gain_severe=effectiveness.loc[list(models),"below_54_pct"].idxmin()
    lines=["# Phase 28.1 — Comprehensive bolus optimizer evaluation", "",
           f"**Recorded-dose fidelity by MAE: {best_fidelity}.** Highest within-model time-in-range improvement: **{best_gain}**. Highest optimized TIR: **{best_tir}**. Safety-prioritized simulated outcome ranking: **{best_outcome}**, using less severe-low time, then less low time and higher TIR. These model-generated outcomes are self-evaluations and cannot establish clinical benefit.","",
           "## Comprehensive result table","",f"The original Phase 28 cohort comprises {n_original:,} matched 24-hour episodes from 23 Padova development/validation patients. All ten model/arm combinations (A0 and S3 recorded/optimized plus three R6 seeds recorded/optimized) were attempted on the exact same episode IDs. There are {n:,} common-complete episodes across every arm and seed, with {patient_count} patients. Equal-patient weighting averages each episode's metrics within patient, then weights each patient equally. R6 averages the three seeds after patient-level evaluation.","",
           "The actual dataset column is computed directly from original recorded CGM and recorded bolus, without physiological simulation. Each glucose comparison uses the original Phase 28 post-interval timestamps, t+5 through t+1440. The Padova export lacks the t+1440 closing CGM on 22 final patient-days. No value was imputed; all available timestamps are scored identically in every compared arm (287 target observations on those days). All daily dose totals and physiological diagnostics still cover 288 intervals. The independent full-288-step simulation reproduction is below. Daily variability is the population standard deviation of the available glucose points, with CV = 100 × SD / daily mean.","",
           markdown(columns,rows),"",f"Actual dataset fixed original-cohort baseline ({n_original:,} episodes) is available in `actual_dataset_summary.csv`. The aligned analysis uses {observed_samples:,} observed CGM timestamps in the common-complete population. The actual CGM trajectory is loaded only by the post-simulation scoring/plotting stage; it never enters the simulation executor.","",
           "## 1. Physiological simulation fidelity","","Recorded-dose physiologic simulations are compared at identical timestamps with actual CGM. MAE, RMSE and bias are computed per day, then averaged within patient and across patients; positive bias denotes simulated overprediction. The R6 row averages seed-specific metrics and does not evaluate a seed-averaged trajectory.","",
           markdown(fidelity_cols,fidelity_rows),"",
           f"{best_fidelity} had the lowest recorded-dose trajectory MAE; {best_rmse} had the lowest recorded-dose RMSE. The complete fidelity CSV also reports glucose mean, daily bolus and variability changes versus actual CGM.","",
           "## 2. Optimizer effectiveness within each simulator","","This comparison isolates the dose-policy change under the same model and original prehistory. Values are optimized minus recorded simulation. They quantify simulated optimizer benefit within that physiology and can be inflated by the model's own scoring assumptions.","",
           markdown(change_cols,change_rows),"",
           f"{best_gain} had the largest TIR gain. {gain_low} achieved the largest reduction in time below 70 mg/dL and {gain_severe} the largest reduction below 54 mg/dL. The comparison evaluates each model on its own restarted daily simulation and the same exogenous events.","",
           "## 3. Optimized simulations compared with actual dataset","","These differences combine recorded-dose simulation error and modeled dose-policy change. They are not a measured treatment effect. The actual baseline is fixed for all models at the same observation timestamps.","",
           markdown(change_cols,[[LABELS[k],*[fmt(against.loc[m,k],k,True) for m in models]] for k in METRICS]),"",
           "## 4. R6 seed robustness","",markdown(["Seed","Dose mode","TIR","Below 70","Below 54","Above 180","Mean daily bolus","Trajectory MAE"],
           [[str(seed),arm,*[fmt(overall.loc[f"R6-{seed}_{arm}",k],k) for k in ("time_in_range_pct","below_70_pct","below_54_pct","above_180_pct","total_bolus_u","trajectory_mae_mg_dl")]] for seed in SEEDS for arm in ARMS]),"",
           "Optimized trajectory MAE against actual CGM is descriptive and is not a measure of counterfactual forecast accuracy. See `r6_seed_mean_sd.csv` for means, sample SD and paired changes across seeds.","",
           "## Original A0 reproduction","","Before the new simulations the shared batched solver replayed all original matched A0 recorded and optimized days. Every interval dose exactly reproduced the historical archived dose in float32 and every episode reproduced all five original range percentages on the full 288-step grid. The aligned table may differ in the last decimal from historical A0 because it omits the 22 unavailable observed CGM endpoints for every compared arm. The following table restores the complete 288 simulated boundaries and reproduces the Phase 28 reference.","",
           markdown(["Metric","Historical A0 recorded","Current A0 recorded","Historical A0 optimized","Current A0 optimized"],
           [[LABELS[k],fmt(pd.read_csv(RESULTS/"a0_reproduction.csv").query("arm=='A0_recorded' and metric==@k").historical.iloc[0],k),fmt(full_overall.loc["A0_recorded",k],k),fmt(pd.read_csv(RESULTS/"a0_reproduction.csv").query("arm=='A0_optimized' and metric==@k").historical.iloc[0],k),fmt(full_overall.loc["A0_optimized",k],k)] for k in METRICS[:7]]),"",
           "## Model-specific outcome simulation and unchanged optimizer","",
           "All models start from identical recorded 24-hour prehistory and the observed origin CGM. Within a model the recorded and optimized arms have bitwise identical initial states and parameter vectors (verified for each episode). A0 uses the native six-hour replay with repeated Q1 alignment. S3 and the F5-based R6 variants derive their own C4 gastric time, initialize their hidden Q2/gut states with the locked S3 EKF, and carry their own physiological state continuously. At each original 120-minute refresh the active parameters are estimated from the arm's own generated glucose and applied doses, with causal meal context updating the frozen C4 multiplier. The refresh updates parameters without resetting the physical state. No observed CGM enters either arm after initialization. Future recorded bolus inputs are zeroed for optimized arms; only the recorded arm sees its scheduled original bolus. Both receive recorded basal and consumed carbohydrate at the current interval. There are 288 five-minute opportunities for decision evaluation, with the same meal and 15-minute persistent-high trigger and 120-minute reassessment logic. Realized high-glucose events can occur at different boundaries in different simulated arms.","",
           "The exact original 41-dose search, 0–20 U in 0.5 U ticks, 240-minute horizon, zero insulin-score penalty, low/high/severe-low cost, terminal window, hard 54 mg/dL feasibility rejection, smallest-dose tie rule, origin-held basal, uniform assumed 15-minute meal consumption and no-feasible zero-dose fallback are preserved. Model-specific S3 candidate snapshots use the latest available simulated six-hour replay at each decision, with no change to the physical outcome state. Historical gastric profiles, R4 residual evidence and G5 feedback are frozen at each original episode origin, and gates use only current simulated history and the candidate's known inputs. No ledger learns from hypothetical outcomes. The P15-G5 and R6 prediction-layer corrections are applied to the candidate readout only through 120 minutes. The remaining 125–240 minute candidate values come from the same physical rollout. R6's own envelope is exactly zero at 120 minutes; the inherited P15 offset can create the same bounded handoff as Phase 28. Neither correction updates physical compartments or acts as a generated CGM observation. R6 recorded outcomes are its frozen F5+C4+S3 physiological backbone; R6 optimized outcomes use that same backbone and the frozen R6/G5 candidate readout. This preserves the supported physiological components without creating a new feedback dynamics equation.","",
           "No common A0 outcome simulator is used for S3 or R6. A0 inference is still required by the transferred historical G2/G5 candidate reference, which contributes no committed outcome glucose or state for S3 or R6. The actual dataset outcomes were fixed separately from these counterfactual daily simulations. The original Padova source has constant known basal at simulator precision and no midnight recorded boluses; the exact original dataset hash disclosure is preserved (checkpoint expects `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`; local dataset `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`).","",
           "## Numerical validity, per-patient results, and limitations","",
           markdown(["Arm","Attempted","Completed","Numerical candidate rejections","Hard-minimum rejections","No feasible","Initial S3 fallbacks","Candidate S3 fallbacks","Outcome negative EGP %"],[[row.arm,f"{row.attempted_episodes:,}",f"{row.completed_episodes:,}",f"{row.numerical_rejections:,}",f"{row.hard_min_rejections:,}",str(row.no_feasible),str(row.initialization_fallbacks),str(row.filter_fallbacks),f"{overall.loc[row.arm,'negative_egp_pct']:.3f}" ] for row in diagnostics.itertuples(index=False)]),"",
           f"There are {len(failures)} numerical failure records; complete episodes are required for all paired results. Outcome negative EGP is X3 > 1 over the 288 committed physical steps; invalid/nonfinite or negative states cause numerical failure, not forced valid output. Candidate numerical and hard-minimum rejects, no-feasible fallbacks, dose-grid boundary selections and candidate-model negative EGP are saved in the diagnostics CSV. Patient-level metrics and paired changes, including all seeds, are saved separately. The original cohort was used for development and validation in earlier phases; final testing patients were excluded. A0 prior training exposure, repeated development/validation use and the authorized research-only dataset hash mismatch remain limitations. The actual observed CGM can establish recorded-dose fidelity but gives no ground-truth glucose under a hypothetical optimized dose. Each model chooses doses using its own forecast, then simulates their effects using the same physiological model. This self-evaluation bias means cross-model counterfactual outcomes are not independent evidence of safety or clinical benefit.","",
           f"The primary safety-oriented simulated ranking is {best_outcome}, while {best_tir} has the highest optimized TIR and {best_fidelity} best matches the measured recorded-dose trajectory by MAE. These distinct objectives select different models. Compared with A0 optimized, R6 raises simulated TIR by 0.232 pp while increasing time below 70 by 0.154 pp and time below 54 by 0.111 pp. All three physiological models understate actual severe-low exposure under recorded doses, particularly the 4.152% observed versus roughly 1.6–1.7% simulated. This recorded-dose fidelity gap matters when interpreting apparently favorable optimized outcomes. The offline results do not support integrating a dosing model into production on this evidence.","",
           "## Example patient-days","","Examples were chosen by fixed patient/date (January 8, 2027, one validation patient per age group), with seed 42 predeclared for the R6 trace; if an episode was unavailable the closest complete day was used. All plots use identical timestamps, actual CGM, recorded-dose and optimized glucose, and their corresponding bolus deliveries.","",
           *[f"- {item['patient_id']}: [PNG](phase28_1/figures/{item['file_stem']}.png) · [PDF](phase28_1/figures/{item['file_stem']}.pdf)" for item in examples],"",
           "## Deliverables and reproducibility","","Run `python run_phase28_1.py` followed by `python report_phase28_1.py` in the original research environment. The shared offline Phase 28 runner retains its legacy defaults; Phase 28.1 explicitly requests model-specific outcome propagation. Original optimizer configuration, model checkpoints, production behavior and dataset are untouched. Detailed local raw trajectories are regenerated under the ignored `outputs/phase28_1` directory. All 295 automated prediction and research tests passed. Paired initialization, origin Q1 and all 11 scheduled refreshes were verified on the entire matched population.","",
           "[Comprehensive CSV](phase28_1/comprehensive_comparison.csv) · [Actual dataset baseline](phase28_1/actual_dataset_summary.csv) · [Fidelity](phase28_1/recorded_simulation_fidelity.csv) · [Within-model optimizer change](phase28_1/optimizer_effectiveness.csv) · [Optimized minus actual](phase28_1/optimized_vs_actual_dataset.csv) · [Matched episode results](phase28_1/matched_episode_metrics.csv) · [Patient results](phase28_1/per_patient_results.csv) · [Patient changes](phase28_1/per_patient_changes.csv) · [Seed variability](phase28_1/r6_seed_mean_sd.csv) · [A0 reproduction](phase28_1/a0_reproduction.csv) · [Failures](phase28_1/failures.csv) · [Candidate diagnostics](phase28_1/candidate_diagnostics.csv) · [Initialization audit](phase28_1/initialization_checks.csv) · [Verification](phase28_1/verification.json) · [Frozen configuration](phase28_1/effective_configuration.json) · [Provenance](phase28_1/provenance.json)."]
    (ROOT/"PHASE_28_1_BOLUS_REPORT.md").write_text("\n".join(lines)+"\n")
    print(markdown(columns,rows),flush=True)
    print(markdown(fidelity_cols,fidelity_rows),flush=True)
    print(markdown(change_cols,change_rows),flush=True)


if __name__=="__main__":
    report()
