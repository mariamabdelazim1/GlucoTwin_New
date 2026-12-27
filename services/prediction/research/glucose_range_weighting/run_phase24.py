"""Development-only rapid-change correction calibration and frozen validation."""
from __future__ import annotations

import argparse
from itertools import combinations
from time import perf_counter

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

import phase7_reporting as phase7_report
import rapid_trend_correction as correction
import run_phase11 as phase11
import run_phase14 as phase14
import run_phase19_2 as phase192
import run_phase22 as phase22
from adaptive_selection import MODELS
from common import ROOT, REPO, HORIZON_INDEX, read_json, sha256, verify_research_assets, write_json
from event_uncertainty import cohorts, timing_summary
from phase2_reporting import aggregate_across_seeds
from phase6_reporting import curve_metric_rows, metric_row
from phase22_forecasts import load_or_compute
from run_phase3 import SEEDS, SCENARIOS
from timing_metric_rows import peaks, trajectory_rows

PLAN=ROOT/"phase24_plan.json"
RESULTS=ROOT/"phase24"
LOCK=RESULTS/"validation_lock.json"
BASE=correction.BASE
VARIANTS=correction.FAMILIES
REFERENCES=("A0","S3","H2",BASE)
MEASURES=phase22.MEASURES
AUDIT_COHORTS=("all","rapid_recent_rise","rapid_recent_fall","rapid_future_rise","rapid_future_fall",
               "normal_to_high","normal_to_low","no_future_events","post_meal_at_origin")


def verify_plan():
    commit=phase11.checked_commit(PLAN)
    plan=read_json(PLAN)
    for name,digest in plan["files"].items():
        if sha256(REPO/name)!=digest:
            raise ValueError(f"Frozen Phase 24 dependency changed: {name}")
    return plan,commit


def load_source(split):
    if split not in ("development","validation"):
        raise ValueError("Phase 24 excludes testing patients")
    records,arrays,cache,a1=load_or_compute(split,sha256(phase22.PLAN))
    archived=read_json(phase22.RESULTS/("development_cache_audit.json" if split=="development" else "validation_audit.json"))
    if cache["identity"]!=archived["identity"] or cache["files"]!=archived["files"]:
        raise ValueError("Phase 22 matched cache provenance differs")
    n=36499 if split=="development" else 10881
    if len(records)!=n or set(records.split)!={split}:
        raise ValueError("Unexpected matched population")
    return records,arrays,cache,a1


def basis_arrays(arrays):
    base=arrays["paths"][:,:,:,MODELS.index(BASE),:]
    by_seed=[correction.signals(arrays["features"][s,:,:12],arrays["origin"],base[s,1]) for s in range(len(SEEDS))]
    return base,{name:np.stack([row[name] for row in by_seed]) for name in VARIANTS[:-1]}


def exact_meal_cohort(records,known):
    """Reconstruct only historical event availability from the original split.

    This matches the earlier meal_windows cohort even when an origin meal
    obscures the immediately preceding meal in the cached last-event column.
    Known future events are used solely to define a retrospective peak metric.
    """
    split=records.split.iloc[0]
    if split not in ("development","validation") or set(records.split)!={split}:
        raise ValueError("Unexpected meal diagnostic split")
    final,_=verify_research_assets()
    data=phase14.load_split(final,split)
    prior=np.zeros(len(records),dtype=bool)
    for patient,ix in records.groupby("patient_id").indices.items():
        group=data.frame.loc[data.frame.patient_id.eq(patient)].reset_index(drop=True)
        positions=records.iloc[ix].local_index.to_numpy(dtype=int)
        np.testing.assert_array_equal(group.timestamp.to_numpy()[positions],records.iloc[ix].origin.to_numpy())
        np.testing.assert_array_equal(group.cgm_mg_dl.to_numpy(dtype=np.float32)[positions],
                                      records.iloc[ix].origin_glucose_mg_dl.to_numpy(dtype=np.float32))
        events=np.concatenate(([0],np.cumsum(group.carbs_g.to_numpy()>0.)))
        prior[ix]=(events[positions]-events[positions-18])>0
    logged=known[:,:,2]>0.
    start=logged.argmax(axis=1)
    selected=(logged.sum(axis=1)==1)&(start<=6)&~prior
    return start,selected


def peak_summary(name,seed,mode,path,target,known,start,selected,reference=None):
    rows=[]
    ix=np.flatnonzero(selected)
    if not len(ix):
        return []
    begin=start[ix]
    actual_index,actual_height,actual_censor=peaks(target[ix],begin)
    pred_index,pred_height,pred_censor=peaks(path[ix],begin)
    interior=~(actual_censor|pred_censor)
    delay=5.*(pred_index[interior]-actual_index[interior])
    row={"experiment":name,"seed":seed,"scenario":mode,"n":len(ix),"matched_interior_peaks":int(interior.sum()),
         "actual_boundary_peaks":int(actual_censor.sum()),"predicted_boundary_peaks":int(pred_censor.sum()),
         "median_delay_minutes":np.median(delay) if len(delay) else np.nan,
         "median_absolute_delay_minutes":np.median(np.abs(delay)) if len(delay) else np.nan,
         "late_fraction_among_interior":(delay>0).mean() if len(delay) else np.nan,
         "peak_bias_mg_dl":(pred_height-actual_height).mean(),"peak_mae_mg_dl":np.abs(pred_height-actual_height).mean(),
         "observed_peak_mean_mg_dl":actual_height.mean(),"predicted_peak_mean_mg_dl":pred_height.mean(),
         "new_bolus_windows":int((known[ix,:,1]>0.).any(axis=1).sum())}
    if reference is not None:
        ref_index,ref_height,ref_censor=peaks(reference[ix],begin)
        common=~(actual_censor|pred_censor|ref_censor)
        new_delay=5.*(pred_index[common]-actual_index[common])
        ref_delay=5.*(ref_index[common]-actual_index[common])
        row.update(common_interior_peaks=int(common.sum()),
                   reference_median_delay_minutes=np.median(ref_delay) if common.any() else np.nan,
                   common_median_delay_minutes=np.median(new_delay) if common.any() else np.nan,
                   delta_absolute_delay_minutes=(np.abs(new_delay)-np.abs(ref_delay)).mean() if common.any() else np.nan,
                   delta_peak_mae_common=(np.abs(pred_height[common]-actual_height[common])-
                                         np.abs(ref_height[common]-actual_height[common])).mean() if common.any() else np.nan)
    rows.append(row)
    return rows


def baseline_audit(records,arrays,base,start,selected,settings):
    rows,peak_rows=[],[]
    for s,seed in enumerate(SEEDS):
        gap=arrays["features"][s,:,2]-(base[s,1,:,2]-arrays["origin"])/15.
        for m,mode in enumerate(SCENARIOS):
            for h,i in HORIZON_INDEX.items():
                masks=cohorts(records,arrays["target"],arrays["known"],h,i,settings)
                requested={name:masks[name] for name in AUDIT_COHORTS}
                requested.update({"positive_velocity_gap":gap>.5,"negative_velocity_gap":gap<-.5,
                                  "small_velocity_gap":np.abs(gap)<=.5})
                for name,take in requested.items():
                    if take.any():
                        rows.append({"experiment":BASE,"seed":seed,"scenario":mode,"horizon_min":h,"cohort":name,
                                     **metric_row(base[s,m,take,i],arrays["target"][take,i])})
            peak_rows.extend(peak_summary(BASE,seed,mode,base[s,m],arrays["target"],arrays["known"],start,selected))
    return pd.DataFrame(rows),pd.DataFrame(peak_rows)


def score(path,base,target,origin,baseline_metrics,plan,settings):
    changes={h:phase192.deltas(metric_row(path[:,i],target[:,i]),baseline_metrics[h])
             for h,i in HORIZON_INDEX.items()}
    failed=sum(changes[h][key]<limit if direction=="min" else changes[h][key]>limit
               for h,key,direction,limit in plan["selection_margins"])
    strict=phase192.strict_objective(changes[60],changes[120])
    strict["low60_improved"]=changes[60]["delta_low_threshold_accuracy"]>0.
    actual_slope=(target[:,11]-origin)/60.
    speed=settings["rapid_slope_mg_dl_min"]
    gap=np.abs(path[:,11]-target[:,11])-np.abs(base[:,11]-target[:,11])
    rise=actual_slope>speed
    fall=actual_slope<=-speed
    return {"margin_misses":failed,"strict_misses":sum(not value for value in strict.values()),
            "mean_low_high_gain":.5*(changes[60]["delta_low_threshold_accuracy"]+changes[60]["delta_high_threshold_accuracy"]),
            "rapid_rise_delta_mae":gap[rise].mean() if rise.any() else np.nan,
            "rapid_fall_delta_mae":gap[fall].mean() if fall.any() else np.nan,
            "mean_rapid_delta_mae":.5*(gap[rise].mean()+gap[fall].mean()) if rise.any() and fall.any() else np.nan,
            "trajectory_delta_mae":np.abs(path-target).mean()-np.abs(base-target).mean(),
            **{f"{key}_{h}":v for h,d in changes.items() for key,v in d.items()}}


def rank(screen):
    columns=["margin_misses","strict_misses","mean_low_high_gain","delta_mae_60","mean_rapid_delta_mae","trajectory_delta_mae"]
    return (screen.groupby(["variant","config"],as_index=False)[columns].mean()
            .sort_values([*columns,"config"],ascending=[True,True,False,True,True,True,True]))


def evaluate_fold(rule,name,number,fold,hold,records,arrays,base,basis,baseline,plan,settings):
    rows=[]
    for s,seed in enumerate(SEEDS):
        inputs={key:value[s,hold] for key,value in basis.items()}
        for m,mode in enumerate(SCENARIOS):
            original=base[s,m,hold]
            path=correction.apply_rule(rule,inputs,original,arrays["origin"][hold])
            rows.append({"variant":name,"config":number,"fold":fold,"seed":seed,"scenario":mode,
                         "fit_patients":records.loc[~hold,"patient_id"].nunique(),
                         "held_patients":records.loc[hold,"patient_id"].nunique(),"held_windows":int(hold.sum()),
                         **score(path,original,arrays["target"][hold],arrays["origin"][hold],
                                 baseline[(fold,s,m)],plan,settings)})
    return rows


def develop(plan,commit):
    if LOCK.exists():
        raise ValueError("Phase 24 settings are already locked")
    records,arrays,cache,_=load_source("development")
    masks=phase22.fold_masks(records)
    settings=read_json(ROOT/"phase3_config.json")["evaluation"]
    base,basis=basis_arrays(arrays)
    start,selected=exact_meal_cohort(records,arrays["known"])
    audit,peak_audit=baseline_audit(records,arrays,base,start,selected,settings)
    print("Completed F5+S3 development rapid-change and peak audit.",flush=True)
    baseline={(fold,s,m):{h:metric_row(base[s,m,hold,i],arrays["target"][hold,i]) for h,i in HORIZON_INDEX.items()}
              for fold,hold in masks.items() for s in range(len(SEEDS)) for m in range(len(SCENARIOS))}
    rows=[]
    fold_rules={}
    for name in VARIANTS[:-1]:
        for number,config in enumerate(plan["grids"][name]):
            for fold,hold in masks.items():
                if set(records.loc[~hold,"patient_id"]) & set(records.loc[hold,"patient_id"]):
                    raise AssertionError("Correction fit overlaps held patient")
                rule=correction.fit_rule(name,config,basis[name],base,arrays["target"],~hold)
                fold_rules[(name,number,fold)]=rule
                rows.extend(evaluate_fold(rule,name,number,fold,hold,records,arrays,base,basis,
                                           baseline,plan,settings))
        print(f"Screened {name} across three disjoint fit/holdout cohorts.",flush=True)
    standalone=pd.DataFrame(rows)
    ordered=rank(standalone)
    chosen=ordered.groupby("variant",sort=False).head(1)
    finalists=chosen.head(3).variant.tolist()
    selected_configs={r.variant:int(r.config) for r in chosen.itertuples()}
    combinations_grid=[{"components":list(pair),"strength":strength} for pair in combinations(finalists,2)
                       for strength in plan["combination_strengths"]]
    for number,config in enumerate(combinations_grid):
        for fold,hold in masks.items():
            parts=[fold_rules[(name,selected_configs[name],fold)] for name in config["components"]]
            rule={"variant":VARIANTS[-1],"config":config,"components":parts}
            rows.extend(evaluate_fold(rule,VARIANTS[-1],number,fold,hold,records,arrays,base,basis,
                                      baseline,plan,settings))
    screen=pd.DataFrame(rows)
    ranking=rank(screen)
    chosen=ranking.groupby("variant",sort=False).head(1)
    full_fit=np.ones(len(records),dtype=bool)
    policies={name:correction.fit_rule(name,plan["grids"][name][config],basis[name],base,arrays["target"],full_fit)
              for name,config in selected_configs.items()}
    combine_id=int(chosen.loc[chosen.variant.eq(VARIANTS[-1]),"config"].iloc[0])
    combo=combinations_grid[combine_id]
    policies[VARIANTS[-1]]={"variant":VARIANTS[-1],"config":combo,"components":[policies[name] for name in combo["components"]]}
    increments=np.abs(np.diff(np.column_stack((arrays["origin"],arrays["target"])),axis=1))
    tables={"development_error_audit":audit,"development_peak_audit":peak_audit,
            "development_screen":screen,"development_ranking":ranking,
            "development_folds":pd.read_csv(phase22.RESULTS/"development_folds.csv")}
    for name,table in tables.items():
        table.to_csv(RESULTS/f"{name}.csv",index=False)
    write_json(LOCK,{"plan_sha256":sha256(PLAN),"plan_commit":commit,"rules":policies,
                     "selected_configs":{r.variant:int(r.config) for r in chosen.itertuples()},
                     "combined_grid":combinations_grid,"standalone_finalists":finalists,
                     "development_recommendation":chosen.iloc[0].variant,"development_windows":len(records),
                     "large_step_mg_dl":float(np.quantile(increments,.999)),
                     "source_cache_identity":cache["identity"],"source_cache_files":cache["files"],
                     "evidence":{name:sha256(RESULTS/f"{name}.csv") for name in tables}})
    print(f"Locked seven Phase 24 variants. Development recommendation {chosen.iloc[0].variant}.",flush=True)


def activation_rows(name,seed,mode,path,base,records):
    delta=path-base
    for patient,ix in {"all":slice(None),**records.groupby("patient_id").indices}.items():
        for h,i in HORIZON_INDEX.items():
            values=delta[ix,i]
            active=np.abs(values)>.1
            yield {"experiment":name,"seed":seed,"scenario":mode,"patient_id":patient,"horizon_min":h,
                   "windows":len(values),"active_count":int(active.sum()),"active_fraction":active.mean(),
                   "over_one_mg_dl_fraction":(np.abs(values)>1.).mean(),"mean_signed_correction":values.mean(),
                   "mean_absolute_correction":np.abs(values).mean(),
                   "mean_active_absolute_correction":np.abs(values[active]).mean() if active.any() else 0.}


def changes_and_strict(metrics,smooth):
    keys=["seed","scenario","patient_id","scope","horizon_min"]
    rows=[]
    for name in VARIANTS:
        current=metrics[metrics.experiment.eq(name)].set_index(keys)
        for ref in REFERENCES:
            baseline=metrics[metrics.experiment.eq(ref)].set_index(keys)
            for idx,row in current.iterrows():
                rows.append({"experiment":name,"reference":ref,**dict(zip(keys,idx,strict=True)),
                             **phase192.deltas(row,baseline.loc[idx])})
    changes=pd.DataFrame(rows)
    checks=[]
    validity=smooth.set_index(["experiment","seed","scenario"])
    for (name,ref,seed,mode),table in changes.query("patient_id=='all' and scope=='endpoint'").groupby(
            ["experiment","reference","seed","scenario"]):
        h=table.set_index("horizon_min")
        strict=phase192.strict_objective(h.loc[60],h.loc[120])
        strict["low60_improved"]=h.at[60,"delta_low_threshold_accuracy"]>0.
        strict["positive_finite"]=validity.loc[(name,seed,mode),"invalid_windows"]==0
        checks.append({"experiment":name,"reference":ref,"seed":seed,"scenario":mode,
                       **strict,"objective_met":all(strict.values())})
    return changes,pd.DataFrame(checks)


def validate(plan,commit):
    lock_commit=phase11.checked_commit(LOCK)
    lock=read_json(LOCK)
    if lock["plan_sha256"]!=sha256(PLAN) or any(
            sha256(RESULTS/f"{name}.csv")!=digest for name,digest in lock["evidence"].items()):
        raise ValueError("Committed development evidence changed")
    records,arrays,cache,a1=load_source("validation")
    if lock["source_cache_identity"]["checkpoints"]!=cache["identity"]["checkpoints"]:
        raise ValueError("Frozen source checkpoint mismatch")
    settings=read_json(ROOT/"phase3_config.json")["evaluation"]
    base,basis=basis_arrays(arrays)
    start,selected=exact_meal_cohort(records,arrays["known"])
    metrics,conditions,peak_rows,smooth,activation,crossings,physiology,timing=[],[],[],[],[],[],[],[]
    for s,seed in enumerate(SEEDS):
        inputs={key:value[s] for key,value in basis.items()}
        for m,mode in enumerate(SCENARIOS):
            original=base[s,m]
            for name in (*MODELS,*VARIANTS):
                if name in MODELS:
                    source=MODELS.index(name)
                    path=arrays["paths"][s,m,:,source]
                    egp=arrays["egp"][s,m,:,source]
                else:
                    clock=perf_counter()
                    path=correction.apply_rule(lock["rules"][name],inputs,original,arrays["origin"])
                    timing.append({"experiment":name,"seed":seed,"scenario":mode,
                                   "ms_per_window":1000.*(perf_counter()-clock)/len(path)})
                    activation.extend(activation_rows(name,seed,mode,path,original,records))
                    egp=arrays["egp"][s,m,:,MODELS.index(BASE)]
                metrics.extend(curve_metric_rows(name,seed,mode,path,arrays["target"],records))
                conditions.extend({"seed":seed,**row} for row in trajectory_rows(name,mode,path,arrays["target"],
                                  arrays["known"],records,settings))
                peak_rows.extend(peak_summary(name,seed,mode,path,arrays["target"],arrays["known"],start,selected,original))
                diagnostic=correction.smoothness(arrays["origin"],path,arrays["target"],original,lock["large_step_mg_dl"])
                if name in VARIANTS and diagnostic["max_abs_correction"]>correction.CAP+1e-8:
                    raise ValueError("Correction cap exceeded")
                smooth.append({"experiment":name,"seed":seed,"scenario":mode,**diagnostic})
                physiology.append({"experiment":name,"seed":seed,"scenario":mode,"windows":len(path),
                    "negative_egp_window_rate":egp.any(axis=1).mean(),"negative_egp_boundary_rate":egp.mean(),
                    "invalid_windows":diagnostic["invalid_windows"],"scope":"frozen source simulation"})
                for event in ("low","high"):
                    crossings.append({"experiment":name,"seed":seed,"scenario":mode,"event":event,
                                      **timing_summary(path,arrays["target"],arrays["origin"],event)})
    metrics=pd.DataFrame(metrics)
    phase22.verify_references(metrics)
    peak_table=pd.DataFrame(peak_rows)
    archive=pd.read_csv(ROOT/"phase21/validation_peaks.csv")
    keys=["experiment","seed","scenario"]
    fields=["n","matched_interior_peaks","median_delay_minutes","peak_mae_mg_dl"]
    frozen=peak_table[(peak_table.experiment.isin(MODELS))&
                      (peak_table.seed.eq(42)|peak_table.experiment.isin(MODELS[4:]))].set_index(keys)[fields].sort_index()
    archived=archive[archive.experiment.isin(MODELS)].set_index(keys)[fields].sort_index()
    pd.testing.assert_frame_equal(frozen,archived,rtol=1e-6,atol=1e-7,check_dtype=False)
    smooth=pd.DataFrame(smooth)
    changes,strict=changes_and_strict(metrics,smooth)
    pooled=metrics[metrics.patient_id.eq("all")]
    pooled=pooled[~(pooled.experiment.eq("A0")&pooled.seed.ne(42))]
    guards=phase7_report.acceptance(pooled,candidates=[*MODELS[1:],*VARIANTS],a1_reference=a1)
    aggregate=aggregate_across_seeds(metrics,["experiment","scenario","patient_id","scope","horizon_min"],MEASURES)
    equal=(metrics[metrics.patient_id.ne("all")].groupby(["experiment","scenario","seed","scope","horizon_min"])[list(MEASURES)]
           .mean().reset_index())
    paired=aggregate_across_seeds(changes,["experiment","reference","scenario","patient_id","scope","horizon_min"],
                                  [key for key in changes if key.startswith("delta_")])
    tables={"validation_metrics":metrics,"validation_mean_sd":aggregate,"validation_equal_patient":equal,
            "validation_changes":changes,"validation_change_mean_sd":paired,"validation_cohorts":pd.DataFrame(conditions),
            "validation_peaks":peak_table,"validation_crossings":pd.DataFrame(crossings),
            "validation_smoothness":smooth,"validation_activation":pd.DataFrame(activation),
            "validation_physiology":pd.DataFrame(physiology),"validation_runtime":pd.DataFrame(timing),
            "validation_guardrails":guards,"validation_strict":strict}
    for name,table in tables.items():
        table.to_csv(RESULTS/f"{name}.csv",index=False)
    write_json(RESULTS/"validation_audit.json",{"plan_commit":commit,"validation_lock_commit":lock_commit,
        "frozen_references_reproduced":True,"frozen_peak_metrics_reproduced":True,"testing_rows_loaded":False,
        "meal_peak_windows":int(selected.sum()),"source_cache":cache})
    print("Completed locked Phase 24 validation and reference reproduction.",flush=True)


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
