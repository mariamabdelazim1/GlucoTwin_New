"""Final locked A0 versus R6 seed-123 research evaluation and figure inputs."""
from __future__ import annotations

import argparse
from types import SimpleNamespace

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import evaluate_phase21 as e21
import phase27_endpoint_mae as short
import phase27_six_hour as long
import plot_r6_three_day as three_day
import run_phase6 as phase6
import run_phase11 as phase11
import run_phase24 as phase24
import run_phase28 as phase28
import run_phase28_1 as phase281
from common import DATASET, OUTPUTS, ROOT, build_model, read_json, sha256, write_json
from phase6_reporting import metric_row
from phase22_forecasts import verify_sources
from phase28_priors import build_priors
from phase29_selection import SEED,R6,OUT,verify_lock
from timing_state_diagnostics import forecast_batch,glucose_from_trace

WORK=OUTPUTS/"phase29"
BOLUS_ARMS=("Actual","A0_recorded","A0_optimized","R6-123_recorded","R6-123_optimized")
MODELS=("A0",R6)
METRIC_FIELDS=("n","mae","rmse","bias","low_threshold_accuracy","normal_threshold_accuracy","high_threshold_accuracy",
               "threshold_accuracy","low_recall","high_recall","false_low_count","false_high_count","missed_low_count",
               "missed_high_count","low_false_positive_rate","high_false_positive_rate")


def assert_archived(current,archive,keys,fields):
    a,b=(x.set_index(keys)[list(fields)].sort_index() for x in (current,archive))
    pd.testing.assert_frame_equal(a,b,atol=1.e-7,rtol=1.e-6,check_dtype=False)
    return float(np.nanmax(np.abs(a.to_numpy(float)-b.to_numpy(float))))


def comparisons(table):
    """Single-checkpoint paired endpoint/trajectory metrics and changes."""
    if set(table.seed)!={SEED} or set(table.experiment)!=set(MODELS):
        raise ValueError("Phase 29 comparison requires A0 and R6 seed 123 only")
    keys=["patient_id","scope","horizon_min"]
    if table.duplicated(["experiment",*keys]).any():
        raise ValueError("Duplicate Phase 29 metric rows")
    a=table[table.experiment.eq("A0")].set_index(keys)
    r=table[table.experiment.eq(R6)].set_index(keys)
    np.testing.assert_array_equal(a.index,r.index)
    np.testing.assert_array_equal(a.n,r.n)
    result=pd.DataFrame(index=a.index)
    result["windows_or_points"]=a.n
    for field in METRIC_FIELDS[1:]:
        result[f"A0_{field}"]=a[field]
        result[f"R6_{field}"]=r[field]
        if "accuracy" in field or "recall" in field or "rate" in field:
            result[f"{field}_change_pp"]=100.*(r[field]-a[field])
        elif field in ("mae","rmse"):
            result[f"{field}_reduction"]=a[field]-r[field]
            result[f"{field}_improvement_pct"]=100.*(a[field]-r[field])/a[field]
        else:
            result[f"{field}_change"]=r[field]-a[field]
    return result.reset_index()


def forecast():
    lock,commit=verify_lock()
    prepared,a0,r6,archive,archive_commit,states=short.replay_proxy(return_states=True,seeds=(SEED,))
    assert len(r6)==1
    r6=r6[0]
    # All original 12,882 windows on the two-hour grid. Recalculate only
    # seed 123 because full-cohort 5/90-minute accuracy and all-step paths
    # were not saved by Phase 27.
    short_rows=[]
    groups={"all":slice(None),**prepared.records.groupby("patient_id").indices}
    for name,path in (("A0",a0),(R6,r6)):
        for patient,ix in groups.items():
            for h in short.HORIZONS:
                pos=h//5-1
                short_rows.append({"experiment":name,"seed":SEED,"patient_id":patient,"scope":"endpoint","horizon_min":h,
                                   **metric_row(path[ix,pos],prepared.target[ix,pos])})
            short_rows.append({"experiment":name,"seed":SEED,"patient_id":patient,"scope":"trajectory","horizon_min":120,
                               **metric_row(path[ix],prepared.target[ix])})
    short_table=pd.DataFrame(short_rows)
    previous=pd.read_csv(ROOT/"phase27/deployment_endpoint_mae_by_seed_patient.csv").query("seed==@SEED")
    keys=["experiment","seed","patient_id","horizon_min"]
    short_error=assert_archived(short_table.query("scope=='endpoint'"),previous,keys,["n","mae"])
    historical=pd.read_csv(ROOT/"phase27/testing_metrics.csv").query("seed==@SEED and scenario==@short.MODE and experiment in ['A0',@R6]")
    short_original=short_table[(short_table.scope.eq("trajectory"))|short_table.horizon_min.isin([30,60,120])]
    short_fields=[k for k in short_original.columns if k in historical.columns and k not in [*keys,"scope"]]
    archive_short_error=assert_archived(short_original,historical,[*keys,"scope"],short_fields)
    short_table.to_csv(OUT/"original_12882_short_metrics.csv",index=False)
    comparisons(short_table).to_csv(OUT/"original_12882_short_comparison.csv",index=False)
    # Reuse the once-estimated origin parameters for both models. Only the
    # exact Phase 27 120-minute output is corrected; the tail is raw.
    records,eligible,target,exclusions=long.extended_targets(prepared)
    records=records.loc[eligible].reset_index(drop=True)
    controls=long.held_controls(prepared.futures[short.MODE][eligible])
    anchor,theta=(x[eligible] for x in states["A0"])
    a0_72=phase6.native_forecast(prepared.replay[eligible],controls,theta).astype(float)
    np.testing.assert_array_equal(a0_72[:,:24],a0[eligible])
    a0_trace=forecast_batch(anchor,controls,theta)
    np.testing.assert_allclose(glucose_from_trace(a0_trace),a0_72,atol=.003,rtol=0.)
    filtered,f5_theta=(x[eligible] for x in states[SEED])
    r6_trace=forecast_batch(filtered,controls,f5_theta)
    np.testing.assert_array_equal(r6_trace[:,:24],forecast_batch(filtered,controls[:,:24],f5_theta))
    r6_72=long.extend_readout(glucose_from_trace(r6_trace),r6[eligible])
    assert len(records)==12870 and len(exclusions)==12
    if not (np.isfinite(a0_72).all() and np.isfinite(r6_72).all()):
        raise ValueError("Phase 29 forecasts failed the original six-hour numerical validity")
    stability=pd.DataFrame([*long.physiology(anchor,a0_trace,a0_72,records,"A0",SEED),
                             *long.physiology(filtered,r6_trace,r6_72,records,R6,SEED)])
    assert not stability[["nonfinite_prediction_windows","nonpositive_prediction_windows","invalid_state_windows"]].to_numpy().any()
    stability.to_csv(OUT/"forecast_numerical_stability.csv",index=False)
    detail=pd.DataFrame([*long.metric_rows(a0_72,target,records,"A0",SEED),*long.metric_rows(r6_72,target,records,R6,SEED)])
    saved=pd.read_csv(ROOT/"phase27/six_hour_metrics_by_seed_patient.csv").query("seed==@SEED")
    keys=["experiment","seed","patient_id","scope","horizon_min"]
    six_error=assert_archived(detail,saved,keys,[c for c in detail.columns if c not in keys])
    detail.to_csv(OUT/"forecast_metrics_by_patient.csv",index=False)
    comparison=comparisons(detail)
    comparison.to_csv(OUT/"forecast_comparison_by_patient.csv",index=False)
    comparison.query("patient_id=='all' and scope=='endpoint'").to_csv(OUT/"forecast_endpoint_comparison.csv",index=False)
    comparison.query("patient_id=='all' and scope=='trajectory'").to_csv(OUT/"forecast_trajectory_comparison.csv",index=False)
    steps=np.arange(1,73)*5
    raw_mae=pd.DataFrame({"horizon_min":steps,"A0_mae":np.abs(a0_72-target).mean(axis=0),"R6_mae":np.abs(r6_72-target).mean(axis=0)})
    raw_mae["mae_reduction"]=raw_mae.A0_mae-raw_mae.R6_mae
    raw_mae["improvement_pct"]=100.*raw_mae.mae_reduction/raw_mae.A0_mae
    raw_mae.to_csv(OUT/"forecast_mae_every_step.csv",index=False)
    exclusions.to_csv(OUT/"forecast_exclusions.csv",index=False)
    write_json(OUT/"forecast_audit.json",{"selection_commit":commit,"seed":SEED,"original_windows":12882,"six_hour_windows":12870,
        "target_length_exclusions":12,"six_hour_per_patient":records.groupby("patient_id").size().to_dict(),
        "original_endpoint_reproduction_max_abs_delta":short_error,"phase27_full_metric_reproduction_max_abs_delta":archive_short_error,
        "six_hour_archived_metric_reproduction_max_abs_delta":six_error,"cohort_identity":archive["cohort_identity"],
        "testing_archive_commit":archive_commit,"dataset_sha256":archive["actual_dataset_sha256"],
        "f5_checkpoint_sha256":lock["f5_checkpoint_sha256"],"r6_rule_commit":archive["r6_lock_commit"],
        "zero_numerical_exclusions":True,"future_control":"Phase 27 held basal; no new events after origin","exploratory_retest":True})
    print("Forecasts reproduce the archived individual seed-123 metrics.",flush=True)


def rolling():
    lock,_=verify_lock()
    frame,values,model,final,frozen,audit=three_day.verify_and_load(seed=SEED)
    assert audit["checkpoints"][f"F5/{SEED}"]==lock["f5_checkpoint_sha256"]
    prepared,_,prediction,fallback=three_day.rolling_forecasts(frame,model,final,frozen,audit["r6_rule"],mode=short.MODE)
    a0=prepared.refs["A0"][short.MODE][:,11]
    r6=prediction[:,11]
    times=prepared.records.origin+pd.Timedelta(minutes=60)
    expected=pd.date_range(three_day.START+pd.Timedelta(hours=1),three_day.END,freq="5min")
    np.testing.assert_array_equal(times.to_numpy(),expected.to_numpy())
    positions=((times-three_day.START)/pd.Timedelta(minutes=5)).to_numpy(int)
    actual=values[288:288+three_day.STEPS+1,0]
    np.testing.assert_array_equal(prepared.target[:,11],actual[positions])
    rows=pd.DataFrame({"timestamp":pd.date_range(three_day.START,three_day.END,freq="5min"),"actual_cgm_mg_dl":actual,
                       "A0_mg_dl":np.nan,"R6_seed123_mg_dl":np.nan})
    rows.loc[positions,"A0_mg_dl"]=a0
    rows.loc[positions,"R6_seed123_mg_dl"]=r6
    # Only derived graph data remains local; save the aggregate audit to Git.
    rows.to_csv(WORK/"rolling_adolescent008.csv",index=False)
    write_json(OUT/"rolling_audit.json",{"seed":SEED,"patient_id":three_day.PATIENT,"scenario":short.MODE,
        "start":three_day.START,"end":three_day.END,"first_valid_target":times.iloc[0],"last_valid_target":times.iloc[-1],
        "predictions":len(times),"origin_stride_minutes":5,"horizon_minutes":60,"A0_mae":float(np.abs(a0-actual[positions]).mean()),
        "R6_mae":float(np.abs(r6-actual[positions]).mean()),"s3_fallbacks":fallback,
        "note":"Initial 24-hour history starts Jan 1; first +60 target Jan 2 01:00. Five-minute completed ledger cadence for visualization versus 120-minute archive."})
    print("853 rolling deployment-proxy endpoints calculated for adolescent#008.",flush=True)


def ensure_bolus_paths(records,final,previous,events,policy,doses):
    """Use verified local Phase 28.1 path caches; regenerate only missing selected arms."""
    legacy=phase281.WORK
    paths={name:(legacy/f"{name if name!='Actual' else 'actual'}.npz") for name in BOLUS_ARMS}
    if not paths["Actual"].exists():
        legacy.mkdir(parents=True,exist_ok=True)
        phase281.actual_outcomes(records)
    for name in BOLUS_ARMS[1:]:
        regenerated=WORK/f"{name}.npz"
        if not paths[name].exists() and regenerated.exists():
            paths[name]=regenerated
    if all(path.exists() for path in paths.values()):
        return paths
    frozen,lock,_=verify_sources()
    base=build_model(final)
    model=e21.load_model(SimpleNamespace(data=SimpleNamespace(final=final)),"F5",SEED,lock["checkpoints"][f"F5/{SEED}"])
    _,s3_plan,s3_rule,*_=frozen
    _,_,gateplan,residualplan,*_=frozen[4]
    evidence=build_priors(records,frozen)
    rule=read_json(phase24.LOCK)["rules"][R6]
    for name in BOLUS_ARMS[1:]:
        if not paths[name].exists():
            kind="A0" if name.startswith("A0") else "R6"
            phase28.run_arm(name,records,previous,events,base,base if kind=="A0" else model,policy,doses,
                            evidence,s3_plan,s3_rule,rule,gateplan,residualplan,model_kind=kind,
                            recorded_arm=name.endswith("_recorded"),own_outcome=True,work=WORK)
            paths[name]=WORK/f"{name}.npz"
    return paths


def bolus():
    lock,commit=verify_lock()
    matched_file=ROOT/"phase28_1/matched_episode_metrics.csv"
    source_commit=phase11.checked_commit(matched_file)
    previous_metrics=pd.read_csv(matched_file)
    selected=previous_metrics[previous_metrics.arm.isin(BOLUS_ARMS)].copy()
    final,records,previous,events=phase281.matched_population()
    provenance_path=ROOT/"phase28_1/provenance.json"
    phase11.checked_commit(provenance_path)
    provenance=read_json(provenance_path)
    policy,grid=phase28.configuration()
    assert policy.sha256==provenance["bolus_policy_sha256"]
    assert provenance["checkpoints"][f"F5/{SEED}"]==lock["f5_checkpoint_sha256"]
    assert provenance["dataset_sha256"]==sha256(DATASET)
    assert len(records)==3949 and records.patient_id.nunique()==23
    paths=ensure_bolus_paths(records,final,previous,events,policy,grid)
    for model in ("A0","R6-123"):
        with np.load(paths[f"{model}_recorded"]) as rec, np.load(paths[f"{model}_optimized"]) as opt:
            np.testing.assert_array_equal(rec["initial_states"],opt["initial_states"])
            np.testing.assert_array_equal(rec["initial_parameters"],opt["initial_parameters"])
    with np.load(paths["Actual"]) as saved:
        np.testing.assert_array_equal(saved["episode_ids"],records.episode_id.to_numpy(str))
        actual,doses,origin=saved["glucose"],saved["deliveries"],saved["origin"]
    mask=np.isfinite(actual)
    assert mask.sum()==1137290
    good=np.ones(len(records),bool)
    current=[phase281.summaries(records,actual,doses,good,mask,"Actual")]
    diagnostics=[]
    for name in BOLUS_ARMS[1:]:
        with np.load(paths[name]) as saved:
            np.testing.assert_array_equal(saved["episode_ids"],records.episode_id.to_numpy(str))
            assert (saved["fail"]==-1).all() and (saved["refresh_count"]==11).all()
            np.testing.assert_allclose(saved["initial_states"][:,0].astype(float)/(0.16*70.)*18.01559,origin,rtol=0.,atol=.0001)
            if name.endswith("_recorded"):
                np.testing.assert_array_equal(saved["deliveries"],doses.astype(np.float32))
            current.append(phase281.summaries(records,saved["glucose"].astype(float),saved["deliveries"],good,mask,name,saved["negative"],actual))
            diagnostics.append({"arm":name,"attempted_episodes":len(records),"complete_episodes":len(records),"numeric_failures":int((saved["fail"]!=-1).sum()),
                                "initial_filter_fallbacks":int(saved["initial_filter_fallback"].sum()),
                                **{key:int(saved[key].sum()) for key in phase281.COUNTERS}})
    detail=pd.concat(current,ignore_index=True)
    keys=["arm","episode_id"]
    fields=[*phase281.METRICS,"observed_glucose_samples","negative_egp_pct","trajectory_mae_mg_dl","trajectory_rmse_mg_dl","trajectory_bias_mg_dl"]
    max_diff=assert_archived(detail,selected,keys,fields)
    detail.to_csv(OUT/"bolus_metrics_by_episode.csv",index=False)
    measures=[*phase281.METRICS,"negative_egp_pct","trajectory_mae_mg_dl","trajectory_rmse_mg_dl","trajectory_bias_mg_dl"]
    per_patient=detail.groupby(["arm","patient_id","split"])[measures].mean().reset_index()
    counts=detail.groupby(["arm","patient_id","split"]).episode_id.nunique().rename("episodes").reset_index()
    per_patient=per_patient.merge(counts,on=["arm","patient_id","split"],validate="one_to_one")
    per_patient.to_csv(OUT/"bolus_metrics_by_patient.csv",index=False)
    summary=per_patient.groupby("arm")[measures].mean().loc[list(BOLUS_ARMS)]
    summary["episodes"]=per_patient.groupby("arm").episodes.sum()
    previous_summary=pd.read_csv(ROOT/"phase28_1/aligned_summary_all_seeds.csv").set_index("arm").loc[list(BOLUS_ARMS)]
    np.testing.assert_allclose(summary.to_numpy(float),previous_summary[summary.columns].to_numpy(float),rtol=1e-6,atol=1e-7,equal_nan=True)
    summary.to_csv(OUT/"bolus_comparison.csv")
    changes=[]
    for model in ("A0","R6-123"):
        recorded=summary.loc[f"{model}_recorded"]
        optimized=summary.loc[f"{model}_optimized"]
        for label,delta in (("optimized_minus_recorded",optimized-recorded),("recorded_minus_actual",recorded-summary.loc["Actual"]),("optimized_minus_actual",optimized-summary.loc["Actual"])):
            changes.append({"model":model,"comparison":label,**delta.drop("episodes").to_dict()})
    pd.DataFrame(changes).to_csv(OUT/"bolus_changes.csv",index=False)
    pd.DataFrame(diagnostics).to_csv(OUT/"bolus_numerical_diagnostics.csv",index=False)
    # Store one fixed validation patient-day from the prior Phase 28.1
    # visualization with the selected seed, for reproducible graph rendering.
    ix=records.index[records.patient_id.eq("adolescent#003")&records.start_timestamp.eq(pd.Timestamp("2027-01-08"))][0]
    t=pd.date_range(records.start_timestamp.iloc[ix],periods=289,freq="5min")
    plot=pd.DataFrame({"timestamp":t,"Actual":np.r_[origin[ix],actual[ix]],"Recorded_bolus":np.r_[doses[ix],np.nan]})
    for name in BOLUS_ARMS[1:]:
        with np.load(paths[name]) as saved:
            plot[name]=np.r_[origin[ix],saved["glucose"][ix]]
            plot[f"{name}_bolus"]=np.r_[saved["deliveries"][ix],np.nan]
    plot.to_csv(WORK/"bolus_example_adolescent003.csv",index=False)
    write_json(OUT/"bolus_audit.json",{"selection_commit":commit,"seed":SEED,"episodes":3949,"patients":23,
        "source_commit":source_commit,"source":"Phase 28.1 selected individual cached physiological arms; per-episode metrics recalculated",
        "max_abs_episode_metric_difference":max_diff,"f5_checkpoint_sha256":lock["f5_checkpoint_sha256"],
        "original_optimizer_policy_hash":provenance["bolus_policy_sha256"],"observation_targets":int(mask.sum()),
        "missing_terminal_CGM":int((~mask).sum()),"numeric_outcome_failures":0,
        "example_patient":"adolescent#003","example_date":"2027-01-08","example_seed":SEED,
        "self_evaluation":True})
    print("All 3,949 bolus episode metrics verified against Phase 28.1 individual arms.",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage",choices=("all","forecast","rolling","bolus"),default="all")
    args=parser.parse_args()
    verify_lock()
    WORK.mkdir(parents=True,exist_ok=True)
    OUT.mkdir(exist_ok=True)
    torch.set_num_threads(1)
    if args.stage in ("all","forecast"):
        forecast()
    if args.stage in ("all","rolling"):
        rolling()
    if args.stage in ("all","bolus"):
        bolus()


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main()
