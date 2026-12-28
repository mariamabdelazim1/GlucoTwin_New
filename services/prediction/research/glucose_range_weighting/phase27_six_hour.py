"""Extend frozen Phase 27 held-basal A0 and R6 forecasts to six hours."""
from __future__ import annotations

from datetime import datetime, timezone

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

import phase27_endpoint_mae as short
import run_phase6 as phase6
from common import ROOT, write_json
from phase6_reporting import metric_row
from run_phase3 import SEEDS
from timing_state_diagnostics import forecast_batch, glucose_from_trace

HORIZONS=(5,30,60,90,120,180,240,300,360)
STEPS=72
RESULTS=ROOT/"phase27"
NAMES=("A0",short.R6)
MEASURES=("mae","low_mae","normal_mae","high_mae","threshold_accuracy","low_threshold_accuracy",
          "normal_threshold_accuracy","high_threshold_accuracy","rmse","bias")


def held_controls(proxy, steps=STEPS):
    """Only origin-known therapy; repeat exactly the archived held basal."""
    proxy=np.asarray(proxy)
    if (proxy.ndim!=3 or proxy.shape[1:]!=(24,3) or steps<24 or
            not np.isfinite(proxy).all() or (proxy<0).any() or
            (proxy[:,1:,1:]!=0).any() or not np.all(proxy[:,:,0]==proxy[:,:1,0])):
        raise ValueError("Invalid Phase 27 deployment-proxy controls")
    future=np.zeros((len(proxy),steps,3),dtype=proxy.dtype)
    future[:,:,0]=proxy[:,:1,0]
    future[:,0,1:]=proxy[:,0,1:]
    np.testing.assert_array_equal(future[:,:24],proxy)
    return future


def extended_targets(prepared):
    """Keep exactly the original eligible origins with 72 observed targets."""
    records=prepared.records.copy().reset_index(drop=True)
    records["split"]="testing"
    targets=np.full((len(records),STEPS),np.nan,dtype=np.float32)
    eligible=np.zeros(len(records),bool)
    exclusions=[]
    # The Phase 27 testing adapter already verified all rows (five-minute
    # cadence, complete source bins, CGM availability and patient identity).
    for patient,ix in records.groupby("patient_id").indices.items():
        frame=prepared.data.frame[prepared.data.frame.patient_id.eq(patient)].reset_index(drop=True)
        positions=records.iloc[ix].local_index.to_numpy(int)
        np.testing.assert_array_equal(frame.timestamp.iloc[positions].to_numpy(),records.origin.iloc[ix].to_numpy())
        good=positions+STEPS<len(frame)
        selected=ix[good]
        if len(selected):
            values=frame.cgm_mg_dl.to_numpy(np.float32)
            endpoint=positions[good,None]+np.arange(1,STEPS+1)
            targets[selected]=values[endpoint]
            np.testing.assert_array_equal(targets[selected,:24],prepared.target[selected])
            np.testing.assert_array_equal(frame.timestamp.to_numpy()[endpoint[:,-1]],
                                          (records.origin.iloc[selected]+pd.Timedelta(minutes=360)).to_numpy())
            eligible[selected]=True
        for bad in ix[~good]:
            exclusions.append({"patient_id":patient,"origin":records.origin.iloc[bad],
                              "local_index":records.local_index.iloc[bad],"reason":"insufficient_remaining_360_min_target"})
    if not np.isfinite(targets[eligible]).all():
        raise ValueError("Invalid eligible actual glucose")
    return records,eligible,targets[eligible],pd.DataFrame(exclusions)


def extend_readout(raw, corrected_prefix):
    """Apply the original 120-minute readout only; never alter the raw tail."""
    raw=np.asarray(raw,dtype=np.float64)
    corrected_prefix=np.asarray(corrected_prefix,dtype=np.float64)
    if raw.ndim!=2 or raw.shape[1]!=STEPS or corrected_prefix.shape!=(len(raw),24):
        raise ValueError("Expected matched 72-step raw path and 24-step corrected prefix")
    result=raw.copy()
    result[:,:24]=corrected_prefix
    np.testing.assert_array_equal(result[:,24:],raw[:,24:])
    return result


def verify_original(prepared,a0,r6):
    """Reproduce every archived endpoint on all 12,882 original windows."""
    previous=pd.read_csv(RESULTS/"deployment_endpoint_mae_by_seed_patient.csv")
    rows=[]
    groups={"all":slice(None),**prepared.records.groupby("patient_id").indices}
    for seed,prediction in zip(SEEDS,r6,strict=True):
        for name,path in (("A0",a0),(short.R6,prediction)):
            for patient,ix in groups.items():
                for h,value in zip(short.HORIZONS,short.endpoint_mae(path[ix],prepared.target[ix]),strict=True):
                    rows.append({"experiment":name,"seed":seed,"scenario":short.MODE,"patient_id":patient,
                                 "horizon_min":h,"n":len(prepared.target[ix]),"mae":value})
    observed=pd.DataFrame(rows)
    keys=["experiment","seed","patient_id","horizon_min"]
    a,b=(table.set_index(keys)[["n","mae"]].sort_index() for table in (observed,previous))
    pd.testing.assert_frame_equal(a,b,rtol=1.e-6,atol=1.e-7,check_dtype=False)
    return observed,float((a.mae-b.mae).abs().max())


def physiology(states,trace,prediction,records,name,seed):
    """Report numerical validity independently from endpoint error."""
    groups={"all":np.arange(len(records)),**records.groupby("patient_id").indices}
    rows=[]
    for patient,ix in groups.items():
        initial=states[ix]
        path=trace[ix]
        output=prediction[ix]
        nonfinite=~np.isfinite(output)
        invalid_state=~np.isfinite(path).all(axis=2)|(path<0.).any(axis=2)|(path[:,:,0]<=0.)
        bad_initial=~np.isfinite(initial).all(axis=1)|(initial<0.).any(axis=1)|(initial[:,0]<=0.)
        negative_egp=path[:,:,7]>1.
        for h in HORIZONS:
            k=h//5
            valid_values=output[:,:k][np.isfinite(output[:,:k])]
            rows.append({"experiment":name,"seed":seed,"patient_id":patient,"horizon_min":h,"windows":len(ix),
                "nonfinite_prediction_windows":int(nonfinite[:,:k].any(axis=1).sum()),
                "nonpositive_prediction_windows":int((output[:,:k]<=0.).any(axis=1).sum()),
                "invalid_state_windows":int((bad_initial|invalid_state[:,:k].any(axis=1)).sum()),
                "negative_egp_windows":int(negative_egp[:,:k].any(axis=1).sum()),
                "negative_egp_boundaries":int(negative_egp[:,:k].sum()),
                "negative_egp_boundary_pct":float(negative_egp[:,:k].mean()*100.),
                "min_prediction_mg_dl":float(valid_values.min()) if len(valid_values) else np.nan,
                "max_prediction_mg_dl":float(valid_values.max()) if len(valid_values) else np.nan})
    return rows


def metric_rows(prediction,target,records,name,seed):
    groups={"all":slice(None),**records.groupby("patient_id").indices}
    rows=[]
    for patient,ix in groups.items():
        for h in HORIZONS:
            pos=h//5-1
            rows.append({"experiment":name,"seed":seed,"patient_id":patient,"scope":"endpoint","horizon_min":h,
                         **metric_row(prediction[ix,pos],target[ix,pos])})
        rows.append({"experiment":name,"seed":seed,"patient_id":patient,"scope":"trajectory","horizon_min":360,
                     **metric_row(prediction[ix],target[ix])})
    return rows


def mae_table(step_metrics):
    means=step_metrics.groupby(["experiment","horizon_min"]).mae.mean().unstack(0)
    sd=step_metrics.groupby(["experiment","horizon_min"]).mae.std(ddof=1).unstack(0)
    table=pd.DataFrame({"A0_mae_mg_dl":means["A0"],"R6_mean_mae_mg_dl":means[short.R6],"R6_sd_mg_dl":sd[short.R6]})
    table["mae_reduction_mg_dl"]=table.A0_mae_mg_dl-table.R6_mean_mae_mg_dl
    table["percentage_improvement"]=100.*table.mae_reduction_mg_dl/table.A0_mae_mg_dl
    return table


def plot_horizons(table,n):
    fig,ax=plt.subplots(figsize=(11.8,6.3),facecolor="white")
    fig.subplots_adjust(left=.09,right=.965,top=.83,bottom=.19)
    fig.text(.09,.928,"Glucose forecast error over six hours",weight="bold",fontsize=22,color="#1b2836")
    fig.text(.09,.877,f"Deployment proxy · {n:,} matched Padova testing windows · Frozen A0 and R6",fontsize=12,color="#526578")
    x=table.index.to_numpy()
    ax.axvspan(120,360,color="#eef1f4",zorder=0)
    ax.axvline(120,color="#7c8791",lw=1.15,ls="--",zorder=2)
    ax.plot(x,table.A0_mae_mg_dl,color="#2878a9",lw=2.5,label="A0")
    ax.plot(x,table.R6_mean_mae_mg_dl,color="#de8137",lw=2.5,label="R6 · three-seed mean")
    ax.fill_between(x,table.R6_mean_mae_mg_dl-table.R6_sd_mg_dl,table.R6_mean_mae_mg_dl+table.R6_sd_mg_dl,
                    color="#de8137",alpha=.19,label="R6 ± 1 SD")
    points=table.loc[list(HORIZONS)]
    ax.scatter(points.index,points.A0_mae_mg_dl,color="#2878a9",s=27,zorder=5)
    ax.scatter(points.index,points.R6_mean_mae_mg_dl,color="#de8137",s=27,zorder=5)
    ax.set_xlim(0,360);ax.set_ylim(bottom=0)
    ax.set_xticks([0,30,60,90,120,180,240,300,360]);ax.set_xlabel("Prediction horizon (minutes)",fontsize=12.5)
    ax.set_ylabel("Endpoint MAE (mg/dL)",fontsize=12.5)
    ax.grid(axis="y",color="#dfe5e8",lw=.8);ax.set_axisbelow(True)
    ax.spines[["right","top"]].set_visible(False)
    ax.legend(loc="upper left",frameon=False,fontsize=11.5)
    ax.text(125,.07,"Physiological continuation beyond 120 min",transform=ax.get_xaxis_transform(),fontsize=10,color="#526578")
    fig.text(.09,.048,"No new meals or boluses after the origin. The R6 correction is confined to its original 120-minute horizon.",fontsize=10.5,color="#526578")
    fig.savefig(RESULTS/"six_hour_mae.png",dpi=300,facecolor="white")
    plt.close(fig)


def main():
    prepared,a0_short,r6_short,archive,archive_commit,states=short.replay_proxy(return_states=True)
    original,archive_delta=verify_original(prepared,a0_short,r6_short)
    records,eligible,target,exclusions=extended_targets(prepared)
    exclusions.to_csv(RESULTS/"six_hour_exclusions.csv",index=False)
    records=records.loc[eligible].reset_index(drop=True)
    controls=held_controls(prepared.futures[short.MODE][eligible])
    a0_anchor,a0_theta=(array[eligible] for array in states["A0"])
    # The exact A0 Phase 27 reference path comes from native float32 Torch
    # simulation using already-estimated parameters, with the usual replay.
    a0=phase6.native_forecast(prepared.replay[eligible],controls,a0_theta).astype(np.float64)
    np.testing.assert_array_equal(a0[:,:24],a0_short[eligible])
    a0_trace=forecast_batch(a0_anchor,controls,a0_theta)
    np.testing.assert_allclose(glucose_from_trace(a0_trace),a0,atol=.003,rtol=0.)
    predictions={};stability=[]
    for seed,prefix in zip(SEEDS,r6_short,strict=True):
        filtered,theta=(array[eligible] for array in states[seed])
        rollout=forecast_batch(filtered,controls,theta)
        np.testing.assert_array_equal(rollout[:,:24],forecast_batch(filtered,controls[:,:24],theta))
        raw=glucose_from_trace(rollout)
        # Phase 27's full corrected prediction is pinned for 5–120 minutes.
        # The continuing solver uses one fixed origin state and parameter
        # vector; neither G5 nor R6 readout offsets update those compartments.
        corrected=extend_readout(raw,prefix[eligible])
        predictions[(short.R6,seed)]=corrected
        predictions[("A0",seed)]=a0
        stability.extend(physiology(filtered,rollout,corrected,records,short.R6,seed))
        stability.extend(physiology(a0_anchor,a0_trace,a0,records,"A0",seed))
        print(f"Completed six-hour frozen forecast for seed {seed} ({len(records)} windows)",flush=True)
    stable=pd.DataFrame(stability)
    stable.to_csv(RESULTS/"six_hour_numerical_stability.csv",index=False)
    finite=np.logical_and.reduce([np.isfinite(path).all(axis=1) for path in predictions.values()])
    # Finite nonpositive predictions remain scored as emitted and flagged in
    # the physiological audit; only nonfinite numeric outputs prevent MAE.
    invalid=records.loc[~finite,["patient_id","origin","local_index"]].copy()
    invalid["reason"]="nonfinite_prediction_shared_exclusion"
    pd.concat([exclusions,invalid],ignore_index=True).to_csv(RESULTS/"six_hour_exclusions.csv",index=False)
    valid_records=records.loc[finite].reset_index(drop=True)
    actual=target[finite]
    metrics=[];step_rows=[]
    for (name,seed),path in predictions.items():
        path=path[finite]
        metrics.extend(metric_rows(path,actual,valid_records,name,seed))
        mae=np.abs(path.astype(float)-actual.astype(float)).mean(axis=0)
        step_rows.extend({"experiment":name,"seed":seed,"horizon_min":(i+1)*5,"mae":value} for i,value in enumerate(mae))
    detail=pd.DataFrame(metrics)
    detail.to_csv(RESULTS/"six_hour_metrics_by_seed_patient.csv",index=False)
    grouped=detail.groupby(["experiment","patient_id","scope","horizon_min"])
    agg=grouped[list(MEASURES)].agg(["mean","std"])
    agg.columns=[f"{key}_{stat}" for key,stat in agg.columns]
    agg.reset_index().to_csv(RESULTS/"six_hour_metrics_mean_sd.csv",index=False)
    step_metrics=pd.DataFrame(step_rows)
    all_steps=mae_table(step_metrics)
    all_steps["windows"]=len(actual)
    all_steps.to_csv(RESULTS/"six_hour_mae_by_step.csv")
    table=all_steps.loc[list(HORIZONS)]
    table.to_csv(RESULTS/"six_hour_endpoint_mae.csv",float_format="%.3f")
    full=detail.query("patient_id=='all' and scope=='trajectory'")
    full.to_csv(RESULTS/"six_hour_trajectory_metrics_by_seed.csv",index=False)
    # Compare all original vs eligible-only shorter horizon metrics, with the
    # exact same frozen predictions and denominators as the initial audit.
    prior=original[original.patient_id.eq("all")].groupby(["experiment","horizon_min"]).mae.mean().unstack(0)
    compare=[]
    for h in short.HORIZONS:
        for name,column in (("A0","A0_mae_mg_dl"),(short.R6,"R6_mean_mae_mg_dl")):
            compare.append({"experiment":name,"horizon_min":h,"original_windows":12882,"extended_windows":len(actual),
                            "original_mae":prior.loc[h,name],"extended_cohort_mae":table.loc[h,column],
                            "change_due_to_eligibility":table.loc[h,column]-prior.loc[h,name]})
    compare=pd.DataFrame(compare)
    compare.to_csv(RESULTS/"six_hour_shorter_horizon_reproduction.csv",index=False)
    plot_horizons(all_steps,len(actual))
    counts=records.groupby("patient_id").size().to_dict()
    valid_counts=valid_records.groupby("patient_id").size().to_dict()
    write_json(RESULTS/"six_hour_audit.json",{"scenario":short.MODE,"horizon_minutes":360,"origin_stride_minutes":120,
        "original_cohort_identity":archive["cohort_identity"],"original_testing_metrics_commit":archive_commit,
        "checkpoint_identity":archive["checkpoint_identity"],"r6_lock_commit":archive["r6_lock_commit"],
        "phase27_expected_dataset_sha256":archive["expected_dataset_sha256"],"actual_dataset_sha256":archive["actual_dataset_sha256"],
        "original_windows":12882,"eligible_windows":int(eligible.sum()),"eligible_per_patient":counts,
        "scored_windows":len(actual),"scored_per_patient":valid_counts,"target_length_exclusions":len(exclusions),
        "numerical_exclusions":len(invalid),"original_endpoint_mae_max_difference":archive_delta,
        "seeds":list(SEEDS),"no_retraining_or_tuning":True,"exploratory_retest":True})
    make_report(table,detail,stable,compare,full,archive,counts,len(actual),len(exclusions),len(invalid),archive_delta)
    print(table.to_string(float_format=lambda x:f"{x:.6f}"),flush=True)


def make_report(table,detail,stable,compare,full,archive,counts,n,excluded,invalid,archive_delta):
    lines=["# Frozen A0 and R6 — Six-hour deployment-proxy forecast","",
        f"The original Phase 27 held-basal input protocol was extended from 24 to 72 five-minute steps on the same six previously exposed Padova testing patients. From 12,882 original 120-minute origins, {excluded} lack a complete six-hour CGM target and are excluded before scoring. Eligible counts are {', '.join(f'{p}: {v:,}' for p,v in counts.items())}. {invalid} additional shared exclusions arise from nonfinite forecasts. All reported MAEs and threshold accuracies use the same {n:,} complete windows at every horizon and for every seed. No model was retrained or tuned.","",
        "A single GRU parameter estimate per model and forecast origin is reused for the original-horizon verification and six-hour continuation, using the frozen A0 encoder or the frozen Phase 21 F5 seed-specific encoder plus C4 timing personalization and S3 hidden-state initialization. The seven parameters then remain fixed for all 360 minutes. The proxy retains only events already known at the origin; all subsequent meal and bolus inputs are zero and basal is held at its origin value. There are no observed CGM corrections after initialization. The 5–120 minute R6 prediction readout is exactly the original Phase 27 G5/R6 corrected prefix. Minutes 125–360 are the uncorrected continuous physiological rollout from the same origin state. Postprocessing never alters the solver states, and no learned offsets are extrapolated. The R6 velocity envelope is zero at 120 minutes; a residual G5 correction can remain at the boundary, so the readout may have a small handoff seam. The physiological trajectory remains continuous.","",
        "## Endpoint MAE","","| Horizon | A0 MAE (mg/dL) | R6 MAE ± SD (mg/dL) | MAE reduction (mg/dL) | Improvement |","|---|---:|---:|---:|---:|"]
    for index,row in table.iterrows():
        lines.append(f"| {index} min | {row.A0_mae_mg_dl:.3f} | {row.R6_mean_mae_mg_dl:.3f} ± {row.R6_sd_mg_dl:.3f} | {row.mae_reduction_mg_dl:.3f} | {row.percentage_improvement:.3f}% |")
    lines += ["","All endpoint errors use the individual future boundary. R6 averages the three per-seed metrics (42, 123 and 2026), with sample SD. Reductions and percent improvements use unrounded values.","","## Accuracy by horizon","","The original strict absolute-error thresholds are <22 mg/dL for low (<70) and normal (70–180), and <30 mg/dL for high (>180). Accuracy is computed per range at the specified endpoint, using actual glucose for range membership solely in evaluation. Percentages below are seed means in low / normal / high / overall order.","","| Horizon | A0 low / normal / high / overall | R6 low / normal / high / overall |","|---|---:|---:|"]
    pooled=detail.query("patient_id=='all' and scope=='endpoint'").groupby(["experiment","horizon_min"])[list(MEASURES)].mean()
    acc=("low_threshold_accuracy","normal_threshold_accuracy","high_threshold_accuracy","threshold_accuracy")
    for h in HORIZONS:
        a0_text=" / ".join(f"{100*pooled.loc[('A0',h),k]:.2f}%" for k in acc)
        r6_text=" / ".join(f"{100*pooled.loc[(short.R6,h),k]:.2f}%" for k in acc)
        lines.append(f"| {h} min | {a0_text} | {r6_text} |")
    lines += ["","## Full trajectory metrics","","The full trajectory scores every one of the 72 targets across all selected windows. It is separate from 360-minute endpoint MAE.","","| Model | Trajectory MAE (mg/dL) | Low accuracy | Normal accuracy | High accuracy | Overall accuracy |","|---|---:|---:|---:|---:|---:|"]
    means=full.groupby("experiment")[list(MEASURES)].mean();sd=full.groupby("experiment").mae.std(ddof=1)
    for name in NAMES:
        row=means.loc[name]
        lines.append(f"| {name} | {row.mae:.3f} ± {sd[name]:.3f} | {100*row.low_threshold_accuracy:.2f}% | {100*row.normal_threshold_accuracy:.2f}% | {100*row.high_threshold_accuracy:.2f}% | {100*row.threshold_accuracy:.2f}% |")
    lines += ["","## Per-patient six-hour performance","","| Patient | A0 360-minute MAE | R6 360-minute MAE ± SD | A0 trajectory MAE | R6 trajectory MAE ± SD |","|---|---:|---:|---:|---:|"]
    for patient in counts:
        selected=detail[(detail.patient_id==patient)&(detail.horizon_min==360)]
        def patient_mae(name,scope):
            values=selected[(selected.experiment==name)&(selected.scope==scope)].mae
            return f"{values.mean():.3f}" if name=="A0" else f"{values.mean():.3f} ± {values.std(ddof=1):.3f}"
        lines.append(f"| {patient} | {patient_mae('A0','endpoint')} | {patient_mae(short.R6,'endpoint')} | {patient_mae('A0','trajectory')} | {patient_mae(short.R6,'trajectory')} |")
    lines += ["","## Verification and exclusions","",f"The original five endpoint MAEs were independently replayed on the full archived cohort for both models, all seeds and every patient. The maximum absolute difference from the prior saved endpoint MAE is {archive_delta:.8g} mg/dL. Both six-hour paths retain the corresponding original short-horizon predictions exactly. The following comparison isolates the change due to requiring a six-hour target.","","| Horizon | Original A0 | Extended-cohort A0 | Original R6 | Extended-cohort R6 |","|---|---:|---:|---:|---:|"]
    for h in short.HORIZONS:
        a=compare.query("horizon_min==@h").set_index("experiment")
        lines.append(f"| {h} min | {a.loc['A0','original_mae']:.3f} | {a.loc['A0','extended_cohort_mae']:.3f} | {a.loc[short.R6,'original_mae']:.3f} | {a.loc[short.R6,'extended_cohort_mae']:.3f} |")
    lines += ["","## Numerical stability","","The following counts are per seed over the entire six-hour eligible cohort before any numerical exclusion. Negative endogenous glucose production (EGP; X3 > 1) is reported separately from finite/nonpositive glucose and invalid physical state. Finite nonpositive predictions, if any, are evaluated as emitted and flagged.","","| Model | Seed | Nonfinite windows | Nonpositive glucose windows | Invalid state windows | Negative EGP windows | Negative EGP steps |","|---|---:|---:|---:|---:|---:|---:|"]
    for row in stable.query("patient_id=='all' and horizon_min==360").itertuples(index=False):
        lines.append(f"| {row.experiment} | {row.seed} | {row.nonfinite_prediction_windows} | {row.nonpositive_prediction_windows} | {row.invalid_state_windows} | {row.negative_egp_windows} | {row.negative_egp_boundary_pct:.2f}% |")
    a0_growth=table.loc[360,"A0_mae_mg_dl"]-table.loc[120,"A0_mae_mg_dl"]
    r6_growth=table.loc[360,"R6_mean_mae_mg_dl"]-table.loc[120,"R6_mean_mae_mg_dl"]
    a0_growth_pct=100*a0_growth/table.loc[120,"A0_mae_mg_dl"]
    r6_growth_pct=100*r6_growth/table.loc[120,"R6_mean_mae_mg_dl"]
    lines += ["","## Interpretation","",f"Both models deteriorate substantially beyond the original training horizon. From 120 to 360 minutes, A0 endpoint MAE increases by {a0_growth:.3f} mg/dL ({a0_growth_pct:.1f}%) and R6 by {r6_growth:.3f} mg/dL ({r6_growth_pct:.1f}%). R6 improves short horizons through 90 minutes, but the relative advantage is negligible at six hours. High-range endpoint threshold accuracy falls below 3% for both models. Future meals and insulin events remain unknown over the entire six-hour interval. Forecasting beyond the original two-hour training horizon is extrapolative and the exploratory retest cannot establish clinical forecasting reliability. The difference in error reflects physiology, parameter estimation and unobserved future events together; it does not identify individual causal effects.","",f"The original research-only dataset mismatch remains disclosed (expected `{archive['expected_dataset_sha256']}`, actual `{archive['actual_dataset_sha256']}`). Production model, integrity checks and dose optimizers remain unchanged.","","## Files","","Run `python phase27_six_hour.py` in the existing research environment. [Endpoint MAE](phase27/six_hour_endpoint_mae.csv) · [All 72 MAE steps](phase27/six_hour_mae_by_step.csv) · [MAE graph](phase27/six_hour_mae.png) · [Per-patient/seed metrics](phase27/six_hour_metrics_by_seed_patient.csv) · [Mean/SD](phase27/six_hour_metrics_mean_sd.csv) · [Full trajectory metrics](phase27/six_hour_trajectory_metrics_by_seed.csv) · [Numerical stability](phase27/six_hour_numerical_stability.csv) · [Exclusions](phase27/six_hour_exclusions.csv) · [Short-horizon verification](phase27/six_hour_shorter_horizon_reproduction.csv) · [Audit](phase27/six_hour_audit.json)."]
    (ROOT/"PHASE_27_SIX_HOUR_REPORT.md").write_text("\n".join(lines)+"\n")


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main()
