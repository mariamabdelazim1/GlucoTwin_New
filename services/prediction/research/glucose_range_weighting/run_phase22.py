"""Fit development-only conditional selectors, lock them, then validate."""
from __future__ import annotations

import argparse
from time import perf_counter

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

import adaptive_selection as selection
import phase7_reporting as phase7_report
import run_phase8 as phase8
import run_phase11 as phase11
import run_phase19_2 as phase192
from common import ROOT, REPO, HORIZON_INDEX, read_json, sha256, write_json
from phase2_reporting import aggregate_across_seeds
from phase6_reporting import curve_metric_rows, metric_row
from phase22_forecasts import load_or_compute
from run_phase3 import SEEDS, SCENARIOS
from timing_metric_rows import trajectory_rows
from adaptive_selection import MODELS, HORIZONS, POSITIONS, GROUPS

PLAN=ROOT/"phase22_plan.json"
RESULTS=ROOT/"phase22"
LOCK=RESULTS/"validation_lock.json"
VARIANTS=tuple(GROUPS)
REFERENCES=("A0","S3","H2","F5+S3")
MEASURES=(*phase192.MEASURES,"balanced_mae","balanced_threshold_accuracy","bias")


def verify_plan():
    commit=phase11.checked_commit(PLAN)
    plan=read_json(PLAN)
    for name,digest in plan["files"].items():
        if sha256(REPO/name)!=digest:
            raise ValueError(f"Changed Phase 22 protocol dependency: {name}")
    return plan,commit


def fold_masks(records):
    assignments=pd.read_csv(phase8.RESULTS/"fold_assignments.csv")
    if set(records.split)!={"development"}:
        raise ValueError("Selector folds must come only from development")
    computed=phase8.patient_folds(records,read_json(phase8.CONFIG))
    pd.testing.assert_frame_equal(computed,assignments,check_dtype=False)
    return {int(fold):phase8.select_fold_rows(records,assignments,int(fold)) for fold in sorted(assignments.fold.unique())}


def fit_variant(name,config,features,costs,mask,plan):
    x=features[:,mask].reshape(-1,features.shape[-1])
    y=costs[:,mask].reshape(-1,len(MODELS),3)
    return selection.fit_policy(name,config,x,y,plan["horizon_weights"])


def fold_objective(prediction,target,reference,plan):
    endpoints,changes={},{}
    for h,i in HORIZON_INDEX.items():
        endpoints[h]=metric_row(prediction[:,i],target[:,i])
        changes[h]=phase192.deltas(endpoints[h],metric_row(reference[:,i],target[:,i]))
    failures=sum(changes[h][key]<limit if direction=="min" else changes[h][key]>limit
                 for h,key,direction,limit in plan["selection_margins"])
    strict=phase192.strict_objective(changes[60],changes[120])
    strict["low60_improved"]=changes[60]["delta_low_threshold_accuracy"]>0.
    return {"margin_misses":failures,"strict_misses":sum(not value for value in strict.values()),
            "mean_low_high_gain":.5*(changes[60]["delta_low_threshold_accuracy"]+changes[60]["delta_high_threshold_accuracy"]),
            "trajectory_mae":np.abs(prediction-target).mean(),
            **{f"{key}_{h}":value for h,d in changes.items() for key,value in d.items()}}


def diagnostic_groups(features):
    """Development descriptive strata, based entirely on causal indicators."""
    return {
        "origin_range":features[:,0].astype(int),
        "trend":np.digitize(features[:,2],[-1.,1.]),
        "acceleration":np.digitize(features[:,4],[-.03,.03]),
        "recent_meal":(features[:,5]>0.).astype(int),
        "bolus_iob":np.digitize(features[:,8],np.quantile(features[:,8],[1/3,2/3])),
        "cob":np.digitize(features[:,10],np.quantile(features[:,10],[1/3,2/3])),
        "disagreement60":np.digitize(features[:,13],np.quantile(features[:,13],[1/3,2/3])),
    }


def diagnostics(arrays):
    paths,target,features=(arrays[name] for name in ("paths","target","features"))
    rows,oracle=[],[]
    for s,seed in enumerate(SEEDS):
        groups=diagnostic_groups(features[s])
        groups["all"]=np.zeros(len(target),dtype=int)
        for m,mode in enumerate(SCENARIOS):
            data=paths[s,m]
            for label,group in groups.items():
                for value in np.unique(group):
                    take=group==value
                    for k,name in enumerate(MODELS):
                        for h,i in HORIZON_INDEX.items():
                            rows.append({"seed":seed,"scenario":mode,"model":name,"indicator":label,
                                         "group":int(value),"horizon_min":h,
                                         **metric_row(data[take,k,i],target[take,i])})
            # Retrospective oracle outcomes are aggregated here and never returned as predictors or labels.
            error=np.abs(data-target[:,None,:])
            for h,i in HORIZON_INDEX.items():
                best=error[:,:,i].argmin(axis=1)
                value=data[np.arange(len(data)),best,i]
                oracle.append({"seed":seed,"scenario":mode,"scope":"endpoint","horizon_min":h,
                               "diagnostic":"retrospective_min_absolute_error",**metric_row(value,target[:,i])})
            best=error.mean(axis=2).argmin(axis=1)
            value=data[np.arange(len(data)),best]
            oracle.append({"seed":seed,"scenario":mode,"scope":"trajectory","horizon_min":120,
                           "diagnostic":"retrospective_min_trajectory_mae",**metric_row(value,target)})
    return pd.DataFrame(rows),pd.DataFrame(oracle)


def develop(plan,commit):
    if LOCK.exists():
        raise ValueError("Development selection is already locked")
    records,arrays,cache,_=load_or_compute("development",sha256(PLAN))
    masks=fold_masks(records)
    paths,target,features=(arrays[name] for name in ("paths","target","features"))
    # Diagnostic outcomes are never provided to model fitting.
    conditions,oracle=diagnostics(arrays)
    costs=selection.model_cost(paths,target,plan["cost"])
    rows=[]
    for name in VARIANTS:
        for number,config in enumerate(plan["grids"][name]):
            for fold,hold in masks.items():
                fit=~hold
                if set(records.loc[fit,"patient_id"]) & set(records.loc[hold,"patient_id"]):
                    raise AssertionError("Selector patient leakage")
                policy=fit_variant(name,config,features,costs,fit,plan)
                for s,seed in enumerate(SEEDS):
                    weight=selection.forecast_weights(policy,features[s,hold])
                    for m,mode in enumerate(SCENARIOS):
                        data=paths[s,m,hold]
                        prediction=selection.blend(data,weight)
                        rows.append({"variant":name,"config":number,"fold":fold,"seed":seed,"scenario":mode,
                                     "fit_patients":int(records.loc[fit,"patient_id"].nunique()),
                                     "held_patients":int(records.loc[hold,"patient_id"].nunique()),
                                     "held_windows":int(hold.sum()),**fold_objective(prediction,target[hold],
                                         data[:,MODELS.index("S3")],plan)})
        print(f"Completed patient-disjoint selector screening for {name}.",flush=True)
    screen=pd.DataFrame(rows)
    score_columns=["margin_misses","strict_misses","mean_low_high_gain","delta_mae_60","trajectory_mae"]
    ranked=(screen.groupby(["variant","config"],as_index=False)[score_columns].mean()
            .sort_values(["margin_misses","strict_misses","mean_low_high_gain","delta_mae_60","trajectory_mae","config"],
                         ascending=[True,True,False,True,True,True]))
    best=ranked.groupby("variant",sort=False).head(1)
    policies={}
    for row in best.itertuples():
        config=plan["grids"][row.variant][row.config]
        policies[row.variant]=fit_variant(row.variant,config,features,costs,np.ones(len(records),dtype=bool),plan)
    increments=np.abs(np.diff(np.column_stack((arrays["origin"],target)),axis=1))
    jump_limit=float(np.quantile(increments,.999))
    tables={"development_condition_metrics":conditions,"development_oracle":oracle,
            "development_screen":screen,"development_ranking":ranked,
            "development_folds":pd.read_csv(phase8.RESULTS/"fold_assignments.csv")}
    for name,table in tables.items():
        table.to_csv(RESULTS/f"{name}.csv",index=False)
    write_json(RESULTS/"development_cache_audit.json",cache)
    write_json(LOCK,{"plan_sha256":sha256(PLAN),"plan_commit":commit,"rules":policies,
                     "selected_configs":{r.variant:int(r.config) for r in best.itertuples()},
                     "development_recommendation":best.iloc[0].variant,"large_step_mg_dl":jump_limit,
                     "development_windows":len(records),"checkpoints":cache["identity"]["checkpoints"],
                     "evidence":{name:sha256(RESULTS/f"{name}.csv") for name in tables},
                     "cache_audit_sha256":sha256(RESULTS/"development_cache_audit.json")})
    print(f"Locked {len(policies)} adaptive variants. Development recommendation {best.iloc[0].variant}.",flush=True)


def verify_references(metrics):
    archive=pd.read_csv(ROOT/"phase21/validation_metrics.csv")
    keys=["experiment","seed","scenario","patient_id","scope","horizon_min"]
    fields=["n",*phase192.MEASURES]
    archived=archive[archive.experiment.isin(MODELS)]
    new=metrics[metrics.experiment.isin(MODELS)]
    # The first four frozen reference curves are deterministic.
    new=new[(new.seed.eq(42)) | new.experiment.isin(MODELS[4:])]
    pd.testing.assert_frame_equal(new.set_index(keys)[fields].sort_index(),
                                  archived.set_index(keys)[fields].sort_index(),
                                  rtol=1e-6,atol=1e-7,check_dtype=False)


def paired_changes(metrics,physiology):
    keys=["seed","scenario","patient_id","scope","horizon_min"]
    rows=[]
    for name in VARIANTS:
        model=metrics[metrics.experiment.eq(name)].set_index(keys)
        for ref in REFERENCES:
            base=metrics[metrics.experiment.eq(ref)].set_index(keys)
            for idx,row in model.iterrows():
                rows.append({"experiment":name,"reference":ref,**dict(zip(keys,idx,strict=True)),
                             **phase192.deltas(row,base.loc[idx])})
    changes=pd.DataFrame(rows)
    checks=[]
    validity=physiology.set_index(["experiment","seed","scenario"])
    for (name,ref,seed,mode),table in changes.query("patient_id=='all' and scope=='endpoint'").groupby(
            ["experiment","reference","seed","scenario"]):
        h=table.set_index("horizon_min")
        strict=phase192.strict_objective(h.loc[60],h.loc[120])
        strict["low60_improved"]=h.at[60,"delta_low_threshold_accuracy"]>0.
        strict["positive_finite"]=validity.loc[(name,seed,mode),"invalid_windows"]==0
        checks.append({"experiment":name,"reference":ref,"seed":seed,"scenario":mode,
                       **strict,"objective_met":all(strict.values())})
    return changes,pd.DataFrame(checks)


def weight_rows(name,seed,weights,origin_range):
    for h,i in HORIZON_INDEX.items():
        for label,mask in [("all",np.ones(len(weights),dtype=bool)),
                           *[(label,origin_range==k) for k,label in enumerate(("low","normal","high"))]]:
            if not mask.any():
                continue
            w=weights[mask,:,i]
            dominant=w.argmax(axis=1)
            for j,source in enumerate(MODELS):
                yield {"experiment":name,"seed":seed,"horizon_min":h,"origin_range":label,"source":source,
                       "windows":len(w),"dominant_count":int((dominant==j).sum()),
                       "dominant_fraction":(dominant==j).mean(),"mean_weight":w[:,j].mean(),
                       "nonzero_fraction":(w[:,j]>0.).mean()}


def validate(plan,commit):
    lock_commit=phase11.checked_commit(LOCK)
    lock=read_json(LOCK)
    if lock["plan_sha256"]!=sha256(PLAN) or lock["cache_audit_sha256"]!=sha256(RESULTS/"development_cache_audit.json") or any(
            sha256(RESULTS/f"{name}.csv")!=digest for name,digest in lock["evidence"].items()):
        raise ValueError("Committed development lock or outcomes changed")
    records,arrays,cache,a1=load_or_compute("validation",sha256(PLAN))
    if cache["identity"]["checkpoints"]!=lock["checkpoints"]:
        raise ValueError("Validation source checkpoints differ from development")
    paths,target,features=(arrays[name] for name in ("paths","target","features"))
    metrics,cohorts,smooth,weights_table,physiology,runtimes=[],[],[],[],[],[]
    evaluation=read_json(ROOT/"phase3_config.json")["evaluation"]
    for s,seed in enumerate(SEEDS):
        weights={}
        for name,policy in lock["rules"].items():
            start=perf_counter()
            w=selection.forecast_weights(policy,features[s])
            elapsed=perf_counter()-start
            weights[name]=w
            weights_table.extend(weight_rows(name,seed,w,features[s,:,0]))
            runtimes.append({"experiment":name,"seed":seed,"component":"selector_only",
                             "scenario":"shared","ms_per_window":elapsed*1000/len(target)})
        for m,mode in enumerate(SCENARIOS):
            data=paths[s,m]
            flags=arrays["egp"][s,m]
            for name in (*MODELS,*VARIANTS):
                if name in MODELS:
                    index=MODELS.index(name)
                    path=data[:,index]
                    affected=flags[:,index]
                else:
                    start=perf_counter()
                    path=selection.blend(data,weights[name])
                    elapsed=perf_counter()-start
                    affected=(flags & (weights[name]>0.)).any(axis=1)
                    runtimes.append({"experiment":name,"seed":seed,"component":"cached_path_combination",
                                     "scenario":mode,"ms_per_window":elapsed*1000/len(target)})
                metrics.extend(curve_metric_rows(name,seed,mode,path,target,records))
                cohorts.extend({"seed":seed,**row} for row in trajectory_rows(name,mode,path,target,arrays["known"],records,evaluation))
                diagnostic=selection.smoothness(arrays["origin"],path,target,data,lock["large_step_mg_dl"])
                smooth.append({"experiment":name,"seed":seed,"scenario":mode,**diagnostic})
                physiology.append({"experiment":name,"seed":seed,"scenario":mode,"windows":len(target),
                    "negative_egp_window_rate":affected.any(axis=1).mean(),"negative_egp_boundary_rate":affected.mean(),
                    "invalid_windows":diagnostic["invalid_windows"],"scope":"active frozen source simulations"})
    metrics=pd.DataFrame(metrics)
    verify_references(metrics)
    physiology=pd.DataFrame(physiology)
    changes,strict=paired_changes(metrics,physiology)
    pooled=metrics[metrics.patient_id.eq("all")]
    pooled=pooled[~(pooled.experiment.eq("A0") & pooled.seed.ne(42))]
    guards=phase7_report.acceptance(pooled,candidates=[*MODELS[1:],*VARIANTS],a1_reference=a1)
    groups=["experiment","scenario","patient_id","scope","horizon_min"]
    aggregate=aggregate_across_seeds(metrics,groups,MEASURES)
    equal=(metrics[metrics.patient_id.ne("all")].groupby(["experiment","scenario","seed","scope","horizon_min"])[list(MEASURES)]
           .mean().reset_index())
    delta_aggregate=aggregate_across_seeds(changes,["experiment","reference","scenario","patient_id","scope","horizon_min"],
                                           [name for name in changes if name.startswith("delta_")])
    tables={"validation_metrics":metrics,"validation_mean_sd":aggregate,"validation_equal_patient":equal,
            "validation_changes":changes,"validation_change_mean_sd":delta_aggregate,
            "validation_cohorts":pd.DataFrame(cohorts),"validation_smoothness":pd.DataFrame(smooth),
            "validation_physiology":physiology,"validation_weights":pd.DataFrame(weights_table),
            "validation_runtime":pd.DataFrame(runtimes),"validation_source_runtime":pd.DataFrame(cache["timings"]),
            "validation_guardrails":guards,"validation_strict":strict}
    for name,table in tables.items():
        table.to_csv(RESULTS/f"{name}.csv",index=False)
    write_json(RESULTS/"validation_audit.json",{"plan_commit":commit,"validation_lock_commit":lock_commit,
        "frozen_references_reproduced":True,"testing_rows_loaded":False,**cache})
    print("Completed locked validation across all six frozen references and seven selectors.",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("develop","validate"))
    args=parser.parse_args()
    plan,commit=verify_plan()
    RESULTS.mkdir(exist_ok=True)
    with threadpool_limits(limits=1):
        if args.stage=="develop":
            develop(plan,commit)
        else:
            validate(plan,commit)


if __name__=="__main__":
    main()
