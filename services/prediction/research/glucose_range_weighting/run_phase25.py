"""Screen and lock bounded circadian insulin sensitivity profiles on frozen R6."""
from __future__ import annotations

import argparse
import hashlib
from time import perf_counter

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

import circadian_sensitivity as circ
import phase7_reporting as phase7_report
import run_phase11 as phase11
import run_phase19_2 as phase192
import run_phase22 as phase22
import run_phase24 as phase24
from adaptive_selection import MODELS
from common import ROOT,REPO,HORIZON_INDEX,optimize,read_json,sha256,write_json
from phase2_reporting import aggregate_across_seeds
from phase6_reporting import curve_metric_rows,metric_row
from phase25_forecasts import prepare,response_statistics,predict
from run_phase3 import SCENARIOS,SEEDS
from timing_metric_rows import trajectory_rows

PLAN=ROOT/"phase25_plan.json"
RESULTS=ROOT/"phase25"
LOCK=RESULTS/"validation_lock.json"
BASE="P24-R6"
F5="F5+S3"
VARIANTS=circ.FAMILIES
REFERENCES=(*MODELS,BASE)
POPULATION=(VARIANTS[0],VARIANTS[2],VARIANTS[4])
PERSONAL=(VARIANTS[1],VARIANTS[3],VARIANTS[5])
MEASURES=phase22.MEASURES


def verify_plan():
    commit=phase11.checked_commit(PLAN)
    plan=read_json(PLAN)
    for name,digest in plan["files"].items():
        if sha256(REPO/name)!=digest:
            raise ValueError(f"Changed Phase 25 dependency: {name}")
    return plan,commit


def context(prepared):
    hours,periods=circ.clock_features(prepared.records)
    historical=prepared.arrays["features"][0,:,:12]
    nuisance=circ.context_features(historical,prepared.arrays["origin"])
    gate=circ.exposure_gate(historical,prepared.records.minutes_since_last_meal.to_numpy())
    return hours,periods,historical,nuisance,gate


def fit_population_models(prepared,stats,ctx,fit):
    hours,_,_,nuisance,_=ctx
    return {"bin":circ.population(prepared.records,nuisance,hours,stats,fit,"bin"),
            "sin":circ.population(prepared.records,nuisance,hours,stats,fit,"sin"),
            "separate":circ.separate_population(prepared.records,nuisance,hours,stats,fit)}


def policy_logs(name,config,pop,prepared,stats,ctx,profile_cache):
    hours,periods,_,nuisance,gate=ctx
    if name in (VARIANTS[0],VARIANTS[2]):
        kind="bin" if name==VARIANTS[0] else "sin"
        return circ.bounded_logs(circ.evaluate_population(pop[kind],hours),gate,config["strength"])
    if name==VARIANTS[4]:
        profile=np.asarray(pop["separate"]["profile"])[periods]
        return np.clip(profile*gate[:,None]*config["strength"],-circ.MAX_LOG,circ.MAX_LOG)
    kind="bin" if name==VARIANTS[1] else "smooth"
    key=(kind,config["days"])
    if key not in profile_cache:
        profile_cache[key]=circ.historical_profile(prepared.records,hours,stats,nuisance,pop["bin"]["nuisance"],
                                                   config["days"],kind)
    shift,_,_=profile_cache[key]
    if name==VARIANTS[5]:
        confidence_key=("confidence",config["days"])
        if confidence_key not in profile_cache:
            profile_cache[confidence_key]=circ.confidence_gate(prepared.records,hours,stats,shift*gate,config["days"])
        confidence,_=profile_cache[confidence_key]
        shift=shift*confidence
    return circ.bounded_logs(shift,gate,config["strength"])


def combined_logs(logs,config):
    first,second=config["components"]
    fraction=config["population_fraction"]
    return np.clip(fraction*logs[first]+(1.-fraction)*logs[second],-circ.MAX_LOG,circ.MAX_LOG)


def time_error_audit(prepared,stats,ctx):
    _,periods,historical,_,_=ctx
    rows=[]
    for period,label in enumerate(circ.PERIODS):
        for group,mask in (("all",np.ones(len(periods),dtype=bool)),("clean",stats["valid"]),
                           ("strict",stats["valid"]&stats["strict"])):
            take=(periods==period)&mask
            if not take.any():
                continue
            known=prepared.arrays["known"][take]
            slope=historical[take,2]
            info={"period":label,"cohort":group,"windows":int(take.sum()),
                  "patients":prepared.records.loc[take,"patient_id"].nunique(),
                  "future_meal_rate":(known[:,:,2]>0.).any(axis=1).mean(),
                  "future_bolus_rate":(known[:,:,1]>0.).any(axis=1).mean(),
                  "meal_free_new_bolus":int(((known[:,:,2].sum(axis=1)==0)&(known[:,:,1].sum(axis=1)>0)).sum()),
                  "mean_bolus_iob":historical[take,8].mean(),"mean_basal_iob":historical[take,9].mean(),
                  "mean_cob80":historical[take,11].mean(),"mean_slope15":slope.mean(),
                  "high_response_fraction":(prepared.arrays["target"][take,11]>180.).mean(),
                  "probe_gain_plus":stats["gain_plus"][take].mean() if group!="all" else np.nan,
                  "probe_gain_minus":stats["gain_minus"][take].mean() if group!="all" else np.nan,
                  "raw_effective_log_preference":stats["b"][take].sum()/max(stats["g"][take].sum(),1e-9) if group!="all" else np.nan}
            for s,seed in enumerate(SEEDS):
                for m,mode in enumerate(SCENARIOS):
                    rows.append({**info,"seed":seed,"scenario":mode,**metric_row(prepared.r6[s,m,take,11],
                                                                                prepared.arrays["target"][take,11])})
    return pd.DataFrame(rows)


def score_prediction(name,number,prepared,output,masks,baseline,plan,settings,ctx):
    paths,egp,active,fallback,_,filter_count=output
    rows=[]
    for fold,hold in masks.items():
        for s,seed in enumerate(SEEDS):
            for m,mode in enumerate(SCENARIOS):
                result=phase24.score(paths[s,m,hold],prepared.r6[s,m,hold],prepared.arrays["target"][hold],
                                     prepared.arrays["origin"][hold],baseline[(fold,s,m)],plan,settings)
                negative_delta=100.*(egp[s,m,hold].any(axis=1).mean()-prepared.e[s,m,hold].any(axis=1).mean())
                result["margin_misses"]+=int(negative_delta>plan["egp_margin_pp"])
                rows.append({"variant":name,"config":number,"fold":fold,"seed":seed,"scenario":mode,
                    "held_windows":int(hold.sum()),"activation_fraction":active[s,hold].mean(),
                    "invalid_fallbacks":int(fallback[s,hold].sum()),"negative_egp_delta_pp":negative_delta,**result})
    return rows


def rank(rows):
    fields=["margin_misses","strict_misses","mean_low_high_gain","delta_mae_60","mean_rapid_delta_mae","trajectory_delta_mae",
            "negative_egp_delta_pp","activation_fraction"]
    return (pd.DataFrame(rows).groupby(["variant","config"],as_index=False)[fields].mean()
            .sort_values([*fields[:-1],"config"],ascending=[True,True,False,True,True,True,True,True]))


def develop(plan,commit):
    if LOCK.exists():
        raise ValueError("Circadian configurations already locked")
    prepared=prepare("development",sha256(PLAN))
    stats,probe_audit=response_statistics(prepared,sha256(PLAN))
    ctx=context(prepared)
    audit=time_error_audit(prepared,stats,ctx)
    print(f"Audited {probe_audit['clean_windows']} clean candidate responses, "
          f"{probe_audit['valid_responses']} usable after sensitivity probes.",flush=True)
    settings=read_json(ROOT/"phase3_config.json")["evaluation"]
    masks=phase22.fold_masks(prepared.records)
    fold_population={}
    for fold,hold in masks.items():
        if set(prepared.records.loc[hold,"patient_id"])&set(prepared.records.loc[~hold,"patient_id"]):
            raise ValueError("Population profile patient leakage")
        fold_population[fold]=fit_population_models(prepared,stats,ctx,~hold)
    profile_caches={fold:{} for fold in masks}
    baseline={(fold,s,m):{h:metric_row(prepared.r6[s,m,hold,i],prepared.arrays["target"][hold,i])
                           for h,i in HORIZON_INDEX.items()}
              for fold,hold in masks.items() for s in range(len(SEEDS)) for m in range(len(SCENARIOS))}
    rows,screen_cache,log_catalog=[],{},{}
    def screen(name,number,logs):
        key=hashlib.sha256(logs.tobytes()).hexdigest()
        if key in screen_cache:
            outcome=[{**row,"variant":name,"config":number} for row in screen_cache[key]]
        else:
            output=predict(prepared,logs)
            outcome=score_prediction(name,number,prepared,output,masks,baseline,plan,settings,ctx)
            screen_cache[key]=outcome
        rows.extend(outcome)
        log_catalog[(name,number)]=logs
    for name in VARIANTS[:-1]:
        for number,config in enumerate(plan["grids"][name]):
            logs=np.zeros((len(prepared.records),3))
            for fold,hold in masks.items():
                full=policy_logs(name,config,fold_population[fold],prepared,stats,ctx,profile_caches[fold])
                logs[hold]=full[hold]
            screen(name,number,logs)
        print(f"Completed exact held-fold simulation for {name}.",flush=True)
    ranked=rank(rows)
    chosen=ranked.groupby("variant",sort=False).head(1)
    # Choose complementary population and personal mechanisms, taking the
    # highest-ranked nontrivial option in each family when one exists.
    def strongest(group):
        choices=chosen[chosen.variant.isin(group)]
        active=choices[choices.activation_fraction>0.]
        return (active if len(active) else choices).iloc[0].variant
    pair=[strongest(POPULATION),strongest(PERSONAL)]
    chosen_configs={r.variant:int(r.config) for r in chosen.itertuples()}
    combo_grid=[{"components":pair,"population_fraction":fraction} for fraction in (.25,.5,.75)]
    pair_logs={name:log_catalog[(name,chosen_configs[name])] for name in pair}
    for number,config in enumerate(combo_grid):
        screen(VARIANTS[-1],number,combined_logs(pair_logs,config))
    ranked=rank(rows)
    chosen=ranked.groupby("variant",sort=False).head(1)
    full_population=fit_population_models(prepared,stats,ctx,np.ones(len(prepared.records),dtype=bool))
    configs={row.variant:(plan["grids"][row.variant][int(row.config)] if row.variant!=VARIANTS[-1]
                         else combo_grid[int(row.config)]) for row in chosen.itertuples()}
    tables={"development_time_audit":audit,"development_screen":pd.DataFrame(rows),"development_ranking":ranked,
            "development_folds":pd.read_csv(phase22.RESULTS/"development_folds.csv")}
    for name,table in tables.items():
        table.to_csv(RESULTS/f"{name}.csv",index=False)
    write_json(RESULTS/"development_population_diagnostics.json",{"fit_by_fold":fold_population,"full":full_population})
    write_json(RESULTS/"development_probe_audit.json",probe_audit)
    write_json(LOCK,{"plan_sha256":sha256(PLAN),"plan_commit":commit,"rules":configs,"population":full_population,
                     "development_recommendation":chosen.iloc[0].variant,
                     "source_identity":prepared.cache["identity"],"probe_identity":probe_audit,
                     "evidence":{name:sha256(RESULTS/f"{name}.csv") for name in tables},
                     "population_diagnostics_sha256":sha256(RESULTS/"development_population_diagnostics.json")})
    print(f"Locked all seven circadian variants. Recommendation {chosen.iloc[0].variant}.",flush=True)


def audit_parameters(name,seed,source,theta):
    rows=[]
    for j,param in enumerate(optimize.PARAM_NAMES[:3]):
        old=source[:,j]
        new=theta[:,j]
        change=np.log(new/old)
        rows.append({"experiment":name,"seed":seed,"parameter":param,"mean":new.mean(),
                     "p05":np.quantile(new,.05),"median":np.median(new),"p95":np.quantile(new,.95),
                     "min":new.min(),"max":new.max(),"mean_log_change":change.mean(),
                     "mean_abs_log_change":np.abs(change).mean(),"max_abs_log_change":np.abs(change).max()})
    return rows


def usage_rows(name,seed,periods,records,active,fallback,theta,source):
    changed=np.abs(np.log(theta[:,:3]/source[:,:3]))
    groups=[("all","all",np.ones(len(records),dtype=bool))]
    groups.extend(("period",label,periods==j) for j,label in enumerate(circ.PERIODS))
    groups.extend(("patient",patient,records.patient_id.eq(patient).to_numpy()) for patient in records.patient_id.unique())
    for scope,label,mask in groups:
        if not mask.any():
            continue
        yield {"experiment":name,"seed":seed,"scope":scope,"group":label,"windows":int(mask.sum()),
               "activated_windows":int(active[mask].sum()),"activation_fraction":active[mask].mean(),
               "invalid_fallbacks":int(fallback[mask].sum()),"mean_abs_log_si1":changed[mask,0].mean(),
               "mean_abs_log_si2":changed[mask,1].mean(),"mean_abs_log_si3":changed[mask,2].mean()}


def paired_changes(metrics,physiology):
    keys=["seed","scenario","patient_id","scope","horizon_min"]
    rows=[]
    for name in VARIANTS:
        current=metrics[metrics.experiment.eq(name)].set_index(keys)
        for ref in (BASE,F5):
            original=metrics[metrics.experiment.eq(ref)].set_index(keys)
            for idx,row in current.iterrows():
                rows.append({"experiment":name,"reference":ref,**dict(zip(keys,idx,strict=True)),
                             **phase192.deltas(row,original.loc[idx])})
    changes=pd.DataFrame(rows)
    checks=[]
    health=physiology[physiology.patient_id.eq("all")].set_index(["experiment","seed","scenario"])
    for (name,ref,seed,mode),table in changes.query("patient_id=='all' and scope=='endpoint'").groupby(
            ["experiment","reference","seed","scenario"]):
        h=table.set_index("horizon_min")
        strict=phase192.strict_objective(h.loc[60],h.loc[120])
        strict["low60_improved"]=h.at[60,"delta_low_threshold_accuracy"]>0.
        strict["positive_finite"]=health.loc[(name,seed,mode),"invalid_windows"]==0
        strict["negative_egp_preserved"]=health.loc[(name,seed,mode),"negative_egp_window_rate"]<=health.loc[(ref,seed,mode),"negative_egp_window_rate"]
        checks.append({"experiment":name,"reference":ref,"seed":seed,"scenario":mode,
                       **strict,"objective_met":all(strict.values())})
    return changes,pd.DataFrame(checks)


def verify_references(metrics):
    phase22.verify_references(metrics)
    archive=pd.read_csv(phase24.RESULTS/"validation_metrics.csv")
    keys=["experiment","seed","scenario","patient_id","scope","horizon_min"]
    fields=["n",*phase192.MEASURES]
    new=metrics[metrics.experiment.eq(BASE)].set_index(keys)[fields].sort_index()
    old=archive[archive.experiment.eq(BASE)].set_index(keys)[fields].sort_index()
    pd.testing.assert_frame_equal(new,old,rtol=1e-6,atol=1e-7,check_dtype=False)


def validate(plan,commit):
    lock_commit=phase11.checked_commit(LOCK)
    lock=read_json(LOCK)
    if lock["plan_sha256"]!=sha256(PLAN) or any(
            sha256(RESULTS/f"{name}.csv")!=digest for name,digest in lock["evidence"].items()):
        raise ValueError("Development selection changed")
    if lock["population_diagnostics_sha256"]!=sha256(RESULTS/"development_population_diagnostics.json"):
        raise ValueError("Population fit evidence changed")
    prepared=prepare("validation",sha256(PLAN))
    stats,probe_audit=response_statistics(prepared,sha256(PLAN))
    if prepared.cache["identity"]["checkpoints"]!=lock["source_identity"]["checkpoints"]:
        raise ValueError("Validation checkpoint identities changed")
    ctx=context(prepared)
    _,periods,_,_,_=ctx
    profile_cache={}
    logs={name:policy_logs(name,lock["rules"][name],lock["population"],prepared,stats,ctx,profile_cache)
          for name in VARIANTS[:-1]}
    logs[VARIANTS[-1]]=combined_logs(logs,lock["rules"][VARIANTS[-1]])
    print("All population settings locked; personal estimates use completed same-patient history.",flush=True)
    metrics,cohorts,peaks,times,usage,parameters,physiology,runtimes=[],[],[],[],[],[],[],[]
    settings=read_json(ROOT/"phase3_config.json")["evaluation"]
    patients={"all":slice(None),**prepared.records.groupby("patient_id").indices}
    def report(name,paths,flags):
        for s,seed in enumerate(SEEDS):
            for m,mode in enumerate(SCENARIOS):
                path=paths[s,m]
                metrics.extend(curve_metric_rows(name,seed,mode,path,prepared.arrays["target"],prepared.records))
                cohorts.extend({"seed":seed,**row} for row in trajectory_rows(name,mode,path,prepared.arrays["target"],
                               prepared.arrays["known"],prepared.records,settings))
                peaks.extend(phase24.peak_summary(name,seed,mode,path,prepared.arrays["target"],prepared.arrays["known"],
                             prepared.meal_start,prepared.meal_selected,prepared.r6[s,m]))
                for j,label in enumerate(circ.PERIODS):
                    take=periods==j
                    for h,i in HORIZON_INDEX.items():
                        times.append({"experiment":name,"seed":seed,"scenario":mode,"period":label,"horizon_min":h,
                                      **metric_row(path[take,i],prepared.arrays["target"][take,i])})
                for patient,ix in patients.items():
                    pred=path[ix]
                    egp=flags[s,m,ix]
                    physiology.append({"experiment":name,"seed":seed,"scenario":mode,"patient_id":patient,
                        "windows":len(pred),"negative_egp_window_rate":egp.any(axis=1).mean(),
                        "negative_egp_boundary_rate":egp.mean(),
                        "invalid_windows":int((~np.isfinite(pred)|(pred<=0.)).any(axis=1).sum())})
    for j,name in enumerate(MODELS):
        report(name,prepared.arrays["paths"][:,:,:,j],prepared.arrays["egp"][:,:,:,j])
    report(BASE,prepared.r6,prepared.e)
    for name in VARIANTS:
        start=perf_counter()
        paths,flags,active,fallback,theta,filter_count=predict(prepared,logs[name])
        runtimes.append({"experiment":name,"seconds":perf_counter()-start,
                         "windows":len(prepared.records),"filter_fallback_windows_across_seeds":filter_count})
        for s,seed in enumerate(SEEDS):
            parameters.extend(audit_parameters(name,seed,prepared.theta[s],theta[s]))
            usage.extend(usage_rows(name,seed,periods,prepared.records,active[s],fallback[s],theta[s],prepared.theta[s]))
        report(name,paths,flags)
        print(f"Validated {name}.",flush=True)
    metrics=pd.DataFrame(metrics)
    verify_references(metrics)
    physiology=pd.DataFrame(physiology)
    changes,strict=paired_changes(metrics,physiology)
    pooled=metrics[metrics.patient_id.eq("all")]
    pooled=pooled[~(pooled.experiment.eq("A0")&pooled.seed.ne(42))]
    guards=phase7_report.acceptance(pooled,candidates=[*REFERENCES[1:],*VARIANTS],a1_reference=prepared.a1)
    aggregate=aggregate_across_seeds(metrics,["experiment","scenario","patient_id","scope","horizon_min"],MEASURES)
    equal=(metrics[metrics.patient_id.ne("all")].groupby(["experiment","scenario","seed","scope","horizon_min"])[list(MEASURES)]
           .mean().reset_index())
    paired=aggregate_across_seeds(changes,["experiment","reference","scenario","patient_id","scope","horizon_min"],
                                  [key for key in changes if key.startswith("delta_")])
    tables={"validation_metrics":metrics,"validation_mean_sd":aggregate,"validation_equal_patient":equal,
            "validation_changes":changes,"validation_change_mean_sd":paired,"validation_cohorts":pd.DataFrame(cohorts),
            "validation_peaks":pd.DataFrame(peaks),"validation_time_of_day":pd.DataFrame(times),
            "validation_activation":pd.DataFrame(usage),"validation_parameters":pd.DataFrame(parameters),
            "validation_physiology":physiology,"validation_runtime":pd.DataFrame(runtimes),
            "validation_guardrails":guards,"validation_strict":strict,
            "validation_time_audit":time_error_audit(prepared,stats,ctx)}
    for name,table in tables.items():
        table.to_csv(RESULTS/f"{name}.csv",index=False)
    write_json(RESULTS/"validation_audit.json",{"plan_commit":commit,"validation_lock_commit":lock_commit,
        "frozen_references_reproduced":True,"testing_rows_loaded":False,"source_cache":prepared.cache,
        "probe_audit":probe_audit,"original_source_cache":prepared.source_cache,
        "meal_peak_windows":int(prepared.meal_selected.sum())})
    print("Completed frozen Phase 25 validation for both modes.",flush=True)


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
