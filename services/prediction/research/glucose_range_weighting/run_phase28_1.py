"""Compare recorded and optimized boluses in each frozen physiological twin.

The actual CGM array belongs exclusively to the post-simulation evaluator.
The original Phase 28 runner supplies the same episode, trigger, grid, score,
model-specific candidate replay and causal history implementation.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from types import SimpleNamespace

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import evaluate_phase21 as e21
import run_phase11 as phase11
import run_phase24 as phase24
import run_phase28 as phase28
from common import DATASET, OUTPUTS, ROOT, EXPECTED_DATASET_SHA, build_model, read_json, sha256, write_json
from phase22_forecasts import verify_sources
from phase28_priors import build_priors

WORK=OUTPUTS/"phase28_1"
RESULTS=ROOT/"phase28_1"
SEEDS=(42,123,2026)
MODELS=("A0","S3",*(f"R6-{seed}" for seed in SEEDS))
ARMS=("recorded","optimized")
NAMES=tuple(f"{model}_{arm}" for model in MODELS for arm in ARMS)
METRICS=(*phase28.METRICS,"glucose_sd_mg_dl","glucose_cv_pct")
COUNTERS=("evaluations","numerical_rejections","hard_min_rejections","no_feasible","upper_boundary",
          "filter_fallbacks","correction_changes_selection","candidate_negative_egp_steps","candidate_valid_steps")


def matched_population():
    final,records,previous,events=phase28.load_episodes()
    archived=pd.read_csv(phase28.RESULTS/"matched_episode_metrics.csv",usecols=["episode_id","model","patient_id","split"])
    matched=archived[archived.model.eq("recorded")].reset_index(drop=True)
    keep=records.episode_id.isin(matched.episode_id).to_numpy()
    records=records.loc[keep].reset_index(drop=True)
    for col in ("episode_id","patient_id","split"):
        np.testing.assert_array_equal(records[col],matched[col])
    if len(records)!=3949 or records.patient_id.nunique()!=23 or set(records.split)!={"development","validation"}:
        raise ValueError("Original Phase 28 population changed")
    return final,records,previous[keep],events[keep]


def actual_outcomes(records):
    """Use original recorded CGM at the simulated t+5…t+1440 boundaries.

    The final 22 patient-days lack an exported t+1440 sample. Preserve the
    episodes and use the observed timestamp mask for all aligned comparisons.
    No CGM is interpolated or passed to the simulator.
    """
    frame=pd.read_parquet(DATASET,filters=[("split","in",["development","validation"])],
                          columns=["dataset","patient_id","timestamp","source_minute_count","cgm_mg_dl","bolus_u"])
    frame=frame.loc[frame.source_minute_count.eq(5)].sort_values(["dataset","patient_id","timestamp"])
    groups={key:value.reset_index(drop=True) for key,value in frame.groupby(["dataset","patient_id"])}
    observed=np.full((len(records),288),np.nan,dtype=np.float64)
    doses=np.empty_like(observed)
    origin=np.empty(len(records))
    for i,row in enumerate(records.itertuples(index=False)):
        group=groups[(row.dataset,row.patient_id)]
        start=row.patient_start_row
        origin[i]=group.cgm_mg_dl.iloc[start]
        targets=group.iloc[start+1:start+289]
        expected=pd.date_range(row.start_timestamp+pd.Timedelta(minutes=5),periods=len(targets),freq="5min")
        np.testing.assert_array_equal(targets.timestamp.to_numpy(),expected.to_numpy())
        observed[i,:len(targets)]=targets.cgm_mg_dl.to_numpy()
        doses[i]=group.bolus_u.iloc[start:start+288].to_numpy()
    available=np.isfinite(observed)
    assert available[:,:-1].all() and int((~available).sum())==22
    assert (observed[available]>0).all() and np.isfinite(doses).all()
    np.savez(WORK/"actual.npz",episode_ids=records.episode_id.to_numpy(str),glucose=observed,
             deliveries=doses,origin=origin)
    return observed,doses,origin


def summaries(records,glucose,doses,valid,mask,name,negative=None,actual=None):
    """One row per complete episode, with explicit observed-target denominators."""
    g=np.where(mask,glucose,np.nan)[valid]
    active=mask[valid]
    counts=active.sum(axis=1)
    if not len(g) or (counts==0).any() or not np.isfinite(g[active]).all():
        raise ValueError(f"Invalid aligned glucose for {name}")
    values=records.loc[valid,["episode_id","patient_id","dataset","split","start_timestamp"]].copy()
    values["arm"]=name
    for col,condition in (("time_in_range_pct",(g>=70.)&(g<=180.)),("below_70_pct",g<70.),
                          ("below_54_pct",g<54.),("above_180_pct",g>180.),("above_250_pct",g>250.)):
        values[col]=condition.sum(axis=1)/counts*100.
    values["mean_glucose_mg_dl"]=np.nanmean(g,axis=1)
    values["total_bolus_u"]=doses[valid].sum(axis=1,dtype=np.float64)
    values["glucose_sd_mg_dl"]=np.nanstd(g,axis=1,ddof=0)
    values["glucose_cv_pct"]=100.*values.glucose_sd_mg_dl/values.mean_glucose_mg_dl
    values["observed_glucose_samples"]=counts
    values["negative_egp_pct"]=np.nan if negative is None else negative[valid].mean(axis=1)*100.
    if actual is not None:
        error=g-np.where(mask,actual,np.nan)[valid]
        values["trajectory_mae_mg_dl"]=np.nanmean(np.abs(error),axis=1)
        values["trajectory_rmse_mg_dl"]=np.sqrt(np.nanmean(error**2,axis=1))
        values["trajectory_bias_mg_dl"]=np.nanmean(error,axis=1)
    return values


def reproduce_a0(records):
    """Full 288-point reproduction independent of missing measured endpoints."""
    archived=pd.read_csv(phase28.ARCHIVE/"per_episode_metrics.csv")
    inputs=pd.read_parquet(phase28.ARCHIVE/"full/applied_interval_inputs",columns=["episode_id","arm","interval_index","delivered_bolus_u"])
    raw=pd.read_parquet(phase28.ARCHIVE/"full/raw_glucose_trajectories",columns=["episode_id","arm","completed_episode_intervals","glucose_mg_dl"])
    audit=[]
    for arm,old in (("recorded","recorded_bolus_baseline"),("optimized","optimized_bolus")):
        name=f"A0_{arm}"
        with np.load(WORK/f"{name}.npz") as store:
            assert (store["fail"]==-1).all()
            np.testing.assert_array_equal(store["episode_ids"],records.episode_id.to_numpy(str))
            refreshed=store["refresh_count"]
            assert (refreshed==11).all()
            x=inputs[inputs.arm.eq(old)&inputs.episode_id.isin(records.episode_id)].sort_values(["episode_id","interval_index"])
            y=raw[raw.arm.eq(old)&raw.episode_id.isin(records.episode_id)&raw.completed_episode_intervals.gt(0)].sort_values(["episode_id","completed_episode_intervals"])
            np.testing.assert_array_equal(x.episode_id.to_numpy().reshape(-1,288)[:,0],records.episode_id)
            np.testing.assert_array_equal(y.episode_id.to_numpy().reshape(-1,288)[:,0],records.episode_id)
            np.testing.assert_array_equal(store["deliveries"].ravel(),x.delivered_bolus_u.to_numpy(np.float32))
            error=np.abs(store["glucose"].ravel()-y.glucose_mg_dl.to_numpy())
            summary=summaries(records,store["glucose"].astype(float),store["deliveries"],store["fail"]==-1,
                              np.ones_like(store["glucose"],bool),name,store["negative"])
        ref=archived[archived.arm.eq(old)].set_index("episode_id").loc[records.episode_id]
        np.testing.assert_allclose(summary[list(phase28.METRICS[:5])],ref[list(phase28.METRICS[:5])],rtol=0.,atol=1.e-8)
        for key in phase28.METRICS:
            before=ref.groupby("patient_id")[key].mean().mean()
            after=summary.groupby("patient_id")[key].mean().mean()
            audit.append({"arm":name,"metric":key,"historical":before,"reproduced_full_288":after,
                          "delta":after-before,"interval_dose_exact_match":True,"trajectory_max_abs_diff_mg_dl":error.max()})
    pd.DataFrame(audit).to_csv(RESULTS/"a0_reproduction.csv",index=False)
    print("Verified A0 interval doses and all five historical threshold percentages on every episode.",flush=True)


def run():
    WORK.mkdir(parents=True,exist_ok=True)
    RESULTS.mkdir(exist_ok=True)
    final,records,previous,events=matched_population()
    policy,doses=phase28.configuration()
    base=build_model(final)
    for arm in ARMS:
        phase28.run_arm(f"A0_{arm}",records,previous,events,base,base,policy,doses,None,None,None,None,
                        model_kind="A0",recorded_arm=arm=="recorded",own_outcome=True,work=WORK)
    reproduce_a0(records)
    frozen,lock,identity=verify_sources()
    phase24.verify_plan()
    r6_commit=phase11.checked_commit(phase24.LOCK)
    r6_lock=read_json(phase24.LOCK)
    assert r6_lock["plan_sha256"]==sha256(phase24.PLAN)
    assert all(sha256(phase24.RESULTS/f"{name}.csv")==digest for name,digest in r6_lock["evidence"].items())
    evidence=build_priors(records,frozen)
    np.savez(WORK/"priors.npz",episode_ids=records.episode_id.to_numpy(str),**evidence)
    _,s3_plan,s3_rule,*_=frozen
    _,_,gateplan,residualplan,*_=frozen[4]
    for model in MODELS[1:]:
        kind="S3" if model=="S3" else "R6"
        encoder=base if kind=="S3" else e21.load_model(SimpleNamespace(data=SimpleNamespace(final=final)),"F5",
                    int(model.rsplit("-",1)[1]),lock["checkpoints"][f"F5/{model.rsplit('-',1)[1]}"])
        for arm in ARMS:
            phase28.run_arm(f"{model}_{arm}",records,previous,events,base,encoder,policy,doses,evidence,
                            s3_plan,s3_rule,r6_lock["rules"]["P24-R6"],gateplan,residualplan,
                            model_kind=kind,recorded_arm=arm=="recorded",own_outcome=True,work=WORK)
    write_json(RESULTS/"provenance.json",{**identity,"dataset_sha256":sha256(DATASET),
        "expected_dataset_sha256":EXPECTED_DATASET_SHA,"a0_checkpoint_sha256":final.checkpoint_sha256,
        "phase28_episode_metrics_sha256":sha256(phase28.RESULTS/"matched_episode_metrics.csv"),
        "r6_lock_commit":r6_commit,"r6_lock_sha256":sha256(phase24.LOCK),"r6_rule":r6_lock["rules"]["P24-R6"],
        "s3_rule":s3_rule,"bolus_policy_sha256":policy.sha256,"original_matched_episodes":len(records),
        "testing_patients_loaded":False,"outcome_generator":"each arm's own continuous physiological state and parameters",
        "postprocessing_scope":"candidate forecasts through 120 minutes only; raw 125–240 minutes and committed outcomes",
        "historical_evidence_cutoff":"recorded episode origin; never updated from simulated outcomes"})
    write_json(RESULTS/"effective_configuration.json",{**{key:asdict(getattr(policy,key)) for key in ("trigger","search","scoring","consumption","refresh")},
        "simulator":policy.source_payload["simulator"],"candidate_doses_u":doses.tolist()})
    evaluate(records)


def evaluate(records):
    if not (WORK/"actual.npz").exists():
        actual_outcomes(records)
    with np.load(WORK/"actual.npz") as store:
        np.testing.assert_array_equal(store["episode_ids"],records.episode_id.to_numpy(str))
        actual,actual_doses,observed_origin=store["glucose"],store["deliveries"],store["origin"]
    mask=np.isfinite(actual)
    original=np.ones(len(records),bool)
    complete=original.copy()
    failures=[];diagnostics=[];initial_checks=[]
    for model in MODELS:
        with np.load(WORK/f"{model}_recorded.npz") as rec,np.load(WORK/f"{model}_optimized.npz") as opt:
            np.testing.assert_array_equal(rec["episode_ids"],records.episode_id.to_numpy(str))
            np.testing.assert_array_equal(opt["episode_ids"],records.episode_id.to_numpy(str))
            np.testing.assert_array_equal(rec["initial_states"],opt["initial_states"])
            np.testing.assert_array_equal(rec["initial_parameters"],opt["initial_parameters"])
            initial_cgm=rec["initial_states"][:,0].astype(float)/(0.16*70.)*18.01559
            np.testing.assert_allclose(initial_cgm,observed_origin,atol=.0001,rtol=0.)
            initial_checks.append({"model":model,"identical_start_state_and_parameters":True,
                                  "observed_origin_q1_max_abs_difference_mg_dl":float(np.abs(initial_cgm-observed_origin).max()),
                                  "scheduled_refreshes_per_complete_episode":11,
                                  "initializations":len(records),"initial_filter_fallbacks":int(rec["initial_filter_fallback"].sum())})
            for arm,store in zip(ARMS,(rec,opt),strict=True):
                name=f"{model}_{arm}"
                fail=store["fail"]
                good=fail==-1
                complete &= good
                assert (store["refresh_count"][good]==11).all()
                if arm=="recorded":
                    np.testing.assert_array_equal(store["deliveries"][good],actual_doses[good].astype(np.float32))
                diagnostics.append({"arm":name,"attempted_episodes":len(fail),"completed_episodes":int(good.sum()),
                    "initialization_fallbacks":int(store["initial_filter_fallback"].sum()),
                    **{key:int(store[key].sum()) for key in COUNTERS}})
                for ix in np.flatnonzero(~good):
                    failures.append({"arm":name,"episode_id":records.episode_id.iloc[ix],"patient_id":records.patient_id.iloc[ix],
                        "interval":int(fail[ix]),"substep":int(store["failing_substep"][ix]),"failure":"initialization" if fail[ix]==-2 else "numerical state validity"})
    pd.DataFrame(initial_checks).to_csv(RESULTS/"initialization_checks.csv",index=False)
    pd.DataFrame(diagnostics).to_csv(RESULTS/"all_attempt_diagnostics.csv",index=False)
    pd.DataFrame(failures,columns=["arm","episode_id","patient_id","interval","substep","failure"]).to_csv(RESULTS/"failures.csv",index=False)
    # Keep original actual CGM summary fixed; separate common-complete subset
    # only if a numerical failure makes exact matching infeasible.
    baseline=summaries(records,actual,actual_doses,original,mask,"Actual")
    baseline.to_csv(WORK/"actual_episode_metrics.csv",index=False)
    available=[baseline.loc[complete].copy()]
    full=[]; all_valid=[baseline]
    for name in NAMES:
        with np.load(WORK/f"{name}.npz") as data:
            good=data["fail"]==-1
            outcomes=data["glucose"].astype(float)
            actual_mask=mask & np.isfinite(outcomes)
            aligned=summaries(records,outcomes,data["deliveries"],good,actual_mask,name,data["negative"],actual)
            all_valid.append(aligned)
            available.append(aligned[aligned.episode_id.isin(records.episode_id[complete])])
            full.append(summaries(records,outcomes,data["deliveries"],good,np.ones_like(mask),name,data["negative"]))
    pd.concat(available,ignore_index=True).to_csv(RESULTS/"matched_episode_metrics.csv",index=False)
    pd.concat(all_valid,ignore_index=True).to_csv(WORK/"all_complete_episode_metrics.csv",index=False)
    pd.concat(full,ignore_index=True).to_csv(WORK/"full_simulation_episode_metrics.csv",index=False)
    records.assign(common_complete=complete,observed_glucose_samples=mask.sum(axis=1)).to_csv(RESULTS/"episode_inventory.csv",index=False)
    print(f"All arms complete on {int(complete.sum())}/{len(records)} original episodes; {len(failures)} arm failures.",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage",choices=("run","evaluate"),default="run")
    args=parser.parse_args()
    torch.set_num_threads(1)
    with threadpool_limits(limits=1):
        if args.stage=="run":
            run()
        else:
            _,records,_,_=matched_population()
            evaluate(records)


if __name__=="__main__":
    main()
