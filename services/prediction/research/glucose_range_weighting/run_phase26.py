"""Patient-disjoint uncertainty fitting, frozen point correction and alert evaluation."""
from __future__ import annotations

import argparse
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from threadpoolctl import threadpool_limits

import prediction_uncertainty as u
import phase7_reporting as phase7_report
import run_phase11 as phase11
import run_phase19_2 as phase192
import run_phase22 as phase22
import run_phase24 as phase24
from adaptive_selection import MODELS
from common import ROOT,REPO,HORIZON_INDEX,read_json,sha256,write_json
from phase2_reporting import aggregate_across_seeds
from phase6_reporting import curve_metric_rows,metric_row
from phase26_features import prepare,NAMES
from run_phase3 import SCENARIOS,SEEDS

PLAN=ROOT/"phase26_plan.json"
RESULTS=ROOT/"phase26"
LOCK=RESULTS/"validation_lock.json"
BASE="P24-R6"
F5="F5+S3"
REFERENCES=(*MODELS,BASE)
METHODS=u.METHODS
MEASURES=phase22.MEASURES


def verify_plan():
    commit=phase11.checked_commit(PLAN)
    plan=read_json(PLAN)
    for name,digest in plan["files"].items():
        if sha256(REPO/name)!=digest:
            raise ValueError(f"Changed Phase 26 protocol dependency: {name}")
    return plan,commit


def matrix(features,h,mask):
    return features[:,mask,h,:].reshape(-1,features.shape[-1])


def endpoint_targets(prepared,mode,h,mask,path=None):
    forecast=prepared.r6 if path is None else path
    i=u.POSITIONS[h]
    pred=forecast[:,mode,mask,i]
    target=np.broadcast_to(prepared.arrays["target"][mask,i],pred.shape)
    return pred,target


def fit_risk(prepared,name,config,mode,h,fit):
    x=matrix(prepared.features[name],h,fit)
    pred,target=endpoint_targets(prepared,mode,h,fit)
    error=np.abs(target-pred).reshape(-1).clip(0.,150.)
    return u.fit_tree(x,error,config["depth"],config["min_leaf"])


def scale_from_rule(prepared,name,rule,h,mask):
    return u.tree_predict(rule,matrix(prepared.features[name],h,mask)).reshape(len(SEEDS),int(mask.sum()))


def screen_scales(prepared,plan,masks):
    oof,rules={},{}
    evidence=[]
    for name in METHODS[:5]:
        for number,config in enumerate(plan["risk_grid"]):
            scales=np.empty((len(SEEDS),len(SCENARIOS),len(prepared.records),3),dtype=np.float64)
            for fold,hold in masks.items():
                if set(prepared.records.loc[~hold,"patient_id"]) & set(prepared.records.loc[hold,"patient_id"]):
                    raise AssertionError("Risk fit includes held-out patient")
                for m,mode in enumerate(SCENARIOS):
                    for h,horizon in enumerate(u.HORIZONS):
                        rule=fit_risk(prepared,name,config,m,h,~hold)
                        rules[(name,number,fold,m,h)]=rule
                        values=scale_from_rule(prepared,name,rule,h,hold)
                        scales[:,m,hold,h]=values
                        pred,target=endpoint_targets(prepared,m,h,hold)
                        for s,seed in enumerate(SEEDS):
                            evidence.append({"experiment":name,"config":number,"fold":fold,"seed":seed,
                                             "scenario":mode,"horizon_min":horizon,"windows":int(hold.sum()),
                                             **u.scale_score(values[s],pred[s],target[s])})
            oof[name,number]=scales
        print(f"Completed patient-disjoint uncertainty fitting for {name}.",flush=True)
    screen=pd.DataFrame(evidence)
    fields=["scale_log_score","scale_mae","spearman_abs_error","threshold_miss_auc","large_error_auc","false_low_auc","false_high_auc"]
    ranking=(screen.groupby(["experiment","config"],as_index=False)[fields].mean()
             .sort_values(["scale_log_score","scale_mae","threshold_miss_auc","config"],ascending=[True,True,False,True]))
    best=ranking.groupby("experiment",sort=False).head(1)
    selected={row.experiment:int(row.config) for row in best.itertuples()}
    return screen,ranking,selected,oof,rules


def indicator_audit(prepared):
    rows=[]
    for h,horizon in enumerate(u.HORIZONS):
        data=prepared.features[METHODS[4]][:,:,h].reshape(-1,len(NAMES[METHODS[4]]))
        for m,mode in enumerate(SCENARIOS):
            point=prepared.r6[:,m,:,u.POSITIONS[h]].reshape(-1)
            target=np.tile(prepared.arrays["target"][:,u.POSITIONS[h]],len(SEEDS))
            error=np.abs(point-target)
            miss=error>=u.tolerance(target)
            for k,name in enumerate(NAMES[METHODS[4]]):
                v=data[:,k]
                row={"indicator":name,"scenario":mode,"horizon_min":horizon,
                     "spearman_abs_error":spearmanr(v,error).statistic if np.ptp(v)>0 else np.nan,
                     "threshold_miss_auc":u.safe_auc(miss,v),"large_error_auc":u.safe_auc(error>=40.,v)}
                for event in ("low","high"):
                    called=u.events(point,event)
                    row[f"false_{event}_spearman"]=spearmanr(v[called],(~u.events(target[called],event)).astype(int)).statistic if (
                        called.sum()>1 and np.ptp(v[called])>0 and np.unique(u.events(target[called],event)).size>1) else np.nan
                rows.append(row)
    return pd.DataFrame(rows)


def utility_rule(prepared,h,fit):
    i=u.POSITIONS[h]
    p=prepared.parent[:,:,fit,i]
    r=prepared.r6[:,:,fit,i]
    target=prepared.arrays["target"][fit,i]
    delta=np.mean(np.abs(r-p),axis=1)
    gain=(np.abs(p-target[None,None,:])-np.abs(r-target[None,None,:])).mean(axis=1)
    active=delta>.1
    x=matrix(prepared.features[METHODS[4]],h,fit)
    values=np.clip(gain/np.maximum(delta,.1),-1.,1.).reshape(-1)
    return u.fit_tree(x[active.reshape(-1)],values[active.reshape(-1)],2,300,minimum=-1.,maximum=1.)


def oof_gate_data(prepared,masks,risk_rules,selected):
    scale=np.empty((len(SEEDS),len(prepared.records),3))
    utility=np.empty_like(scale)
    cutoffs=np.empty((len(prepared.records),3,2))
    for fold,hold in masks.items():
        for h in range(3):
            risk=risk_rules[(METHODS[4],selected[METHODS[4]],fold,1,h)]
            fitted=scale_from_rule(prepared,METHODS[4],risk,h,~hold)
            cutoffs[hold,h]=np.quantile(fitted,[.60,.90])
            scale[:,hold,h]=scale_from_rule(prepared,METHODS[4],risk,h,hold)
            rule=utility_rule(prepared,h,~hold)
            utility[:,hold,h]=u.tree_predict(rule,matrix(prepared.features[METHODS[4]],h,hold)).reshape(len(SEEDS),int(hold.sum()))
    return scale,utility,cutoffs


def apply_gate(prepared,scale,utility,cutoffs,config):
    """Shared deployment-derived gate, cubic interpolation between endpoint weights."""
    # cutoffs are origin-independent fitted constants, or OOF fold constants.
    factor=u.drift_factor(scale,utility,cutoffs[None],config)
    path=np.empty_like(prepared.r6)
    for s in range(len(SEEDS)):
        for m in range(len(SCENARIOS)):
            path[s,m]=u.attenuate(prepared.parent[s,m],prepared.r6[s,m],factor[s])
    return path,factor


def gate_screen(prepared,plan,masks,risk_rules,chosen):
    scale,utility,cutoffs=oof_gate_data(prepared,masks,risk_rules,chosen)
    paths={}
    evidence=[]
    settings=read_json(ROOT/"phase3_config.json")["evaluation"]
    baseline={(fold,s,m):{h:metric_row(prepared.r6[s,m,hold,i],prepared.arrays["target"][hold,i])
           for h,i in HORIZON_INDEX.items()} for fold,hold in masks.items() for s in range(len(SEEDS))
           for m in range(len(SCENARIOS))}
    for number,config in enumerate(plan["gate_grid"]):
        path,factors=apply_gate(prepared,scale,utility,cutoffs,config)
        paths[number]=path
        for fold,hold in masks.items():
            for s,seed in enumerate(SEEDS):
                for m,mode in enumerate(SCENARIOS):
                    evidence.append({"config":number,"fold":fold,"seed":seed,"scenario":mode,
                                     "mean_retention60":factors[s,hold,1].mean(),
                                     **phase24.score(path[s,m,hold],prepared.r6[s,m,hold],prepared.arrays["target"][hold],
                                       prepared.arrays["origin"][hold],baseline[(fold,s,m)],plan,settings)})
    screen=pd.DataFrame(evidence)
    columns=["margin_misses","strict_misses","mean_low_high_gain","delta_mae_60","trajectory_delta_mae"]
    rank=(screen.groupby("config",as_index=False)[columns].mean()
          .sort_values([*columns,"config"],ascending=[True,True,False,True,True,True]))
    chosen=int(rank.iloc[0].config)
    return screen,rank,chosen,paths[chosen]


def paths_for(prepared,name):
    if name==BASE or name in (*METHODS[:5],METHODS[6]):
        return prepared.r6
    if name in MODELS:
        return prepared.arrays["paths"][:,:,:,MODELS.index(name),:]
    raise ValueError(f"Unknown source path {name}")


def calibration(prepared,paths,scales,conditional):
    result={}
    for m,mode in enumerate(SCENARIOS):
        for h,horizon in enumerate(u.HORIZONS):
            point=paths[:,m,:,u.POSITIONS[h]].reshape(-1)
            target=np.tile(prepared.arrays["target"][:,u.POSITIONS[h]],len(SEEDS))
            scale=scales[:,m,:,h].reshape(-1)
            rule=u.fit_distribution(point,target,scale,conditional)
            result[f"{mode}/{horizon}"]={"distribution":rule,"confidence_cutoffs":np.quantile(scale,[1/3,2/3]).tolist()}
    return result


def develop(plan,commit):
    if LOCK.exists():
        raise ValueError("Phase 26 already has a validation lock")
    prepared=prepare("development",sha256(PLAN))
    masks=phase22.fold_masks(prepared.records)
    audit=indicator_audit(prepared)
    print("Completed historical-indicator audit without accessing validation.",flush=True)
    screen,rank,selected,oof,risk_rules=screen_scales(prepared,plan,masks)
    chosen=rank.groupby("experiment",sort=False).head(1).iloc[0].experiment
    gate_evidence,gate_rank,gate_id,gate_paths=gate_screen(prepared,plan,masks,risk_rules,selected)
    final_fit=np.ones(len(prepared.records),dtype=bool)
    final={}
    for name in METHODS[:5]:
        config=plan["risk_grid"][selected[name]]
        final[name]={f"{mode}/{horizon}":fit_risk(prepared,name,config,m,h,final_fit)
                     for m,mode in enumerate(SCENARIOS) for h,horizon in enumerate(u.HORIZONS)}
    gate_rules={}
    for h,horizon in enumerate(u.HORIZONS):
        fitted=scale_from_rule(prepared,METHODS[4],final[METHODS[4]][f"{SCENARIOS[1]}/{horizon}"],h,final_fit)
        gate_rules[str(horizon)]={"cutoffs":np.quantile(fitted,[.60,.90]).tolist(),
                                   "utility":utility_rule(prepared,h,final_fit)}
    distributions={}
    for name in REFERENCES:
        reference=paths_for(prepared,name)
        baseline_scale=np.empty((len(SEEDS),len(SCENARIOS),len(prepared.records),3))
        constants={}
        for m,mode in enumerate(SCENARIOS):
            for h,horizon in enumerate(u.HORIZONS):
                error=np.abs(reference[:,m,:,u.POSITIONS[h]]-prepared.arrays["target"][None,:,u.POSITIONS[h]])
                value=float(np.clip(error.mean(),3.,150.))
                baseline_scale[:,m,:,h]=value
                constants[f"{mode}/{horizon}"]=value
        distributions[name]=calibration(prepared,reference,baseline_scale,False)
        for key,value in constants.items():
            distributions[name][key]["constant_scale"]=value
    for name in METHODS[:5]:
        distributions[name]=calibration(prepared,prepared.r6,oof[name,selected[name]],False)
    distributions[METHODS[5]]=calibration(prepared,gate_paths,oof[METHODS[4],selected[METHODS[4]]],False)
    distributions[METHODS[6]]=calibration(prepared,prepared.r6,oof[chosen,selected[chosen]],True)
    thresholds={}
    alert_dev=[]
    for m,mode in enumerate(SCENARIOS):
        for h,horizon in enumerate(u.HORIZONS):
            key=f"{mode}/{horizon}"
            point=prepared.r6[:,m,:,u.POSITIONS[h]].reshape(-1)
            target=np.tile(prepared.arrays["target"][:,u.POSITIONS[h]],len(SEEDS))
            scale=oof[chosen,selected[chosen]][:,m,:,h].reshape(-1)
            _,_,pl,ph=u.forecast_distribution(distributions[METHODS[6]][key]["distribution"],point,scale)
            thresholds[key]={}
            for event,probability in (("low",pl),("high",ph)):
                threshold=u.lock_threshold(probability,target,point,event)
                thresholds[key][event]=threshold
                alert_dev.append({"scenario":mode,"horizon_min":horizon,"event":event,**threshold})
    tables={"development_indicator_audit":audit,"development_uncertainty_screen":screen,
            "development_uncertainty_ranking":rank,"development_gate_screen":gate_evidence,
            "development_gate_ranking":gate_rank,"development_alert_thresholds":pd.DataFrame(alert_dev),
            "development_folds":pd.read_csv(phase22.RESULTS/"development_folds.csv")}
    for name,table in tables.items():
        table.to_csv(RESULTS/f"{name}.csv",index=False)
    write_json(LOCK,{"plan_sha256":sha256(PLAN),"plan_commit":commit,"selected_risk_grid":selected,
                     "risk_rules":final,"gate_config":plan["gate_grid"][gate_id],"gate_rules":gate_rules,
                     "probability_source":chosen,"calibration":distributions,"alert_thresholds":thresholds,
                     "source_identity":prepared.cache["identity"],"evidence":{name:sha256(RESULTS/f"{name}.csv") for name in tables}})
    print(f"Locked scale models, gate {plan['gate_grid'][gate_id]}, and probability source {chosen}.",flush=True)


def infer_scales(prepared,lock):
    all_rows=np.ones(len(prepared.records),dtype=bool)
    output={}
    for name in METHODS[:5]:
        values=np.empty((len(SEEDS),len(SCENARIOS),len(prepared.records),3))
        for m,mode in enumerate(SCENARIOS):
            for h,horizon in enumerate(u.HORIZONS):
                values[:,m,:,h]=scale_from_rule(prepared,name,lock["risk_rules"][name][f"{mode}/{horizon}"],h,all_rows)
        output[name]=values
    output[METHODS[5]]=output[METHODS[4]]
    output[METHODS[6]]=output[lock["probability_source"]]
    return output


def corrected_path(prepared,scales,lock):
    all_rows=np.ones(len(prepared.records),dtype=bool)
    utility=np.empty((len(SEEDS),len(prepared.records),3))
    cutoffs=np.empty((len(prepared.records),3,2))
    for h,horizon in enumerate(u.HORIZONS):
        rule=lock["gate_rules"][str(horizon)]
        utility[:,:,h]=u.tree_predict(rule["utility"],matrix(prepared.features[METHODS[4]],h,all_rows)).reshape(len(SEEDS),-1)
        cutoffs[:,h]=rule["cutoffs"]
    return apply_gate(prepared,scales[METHODS[4]][:,1],utility,cutoffs,lock["gate_config"])


def probability_metrics(actual,probability):
    brier=np.mean((probability-actual)**2)
    group=np.minimum((probability*10.).astype(int),9)
    ece=0.
    bins=[]
    for i in range(10):
        take=group==i
        if take.any():
            forecast=probability[take].mean()
            observed=actual[take].mean()
            ece+=take.mean()*abs(forecast-observed)
            bins.append({"bin":i,"n":int(take.sum()),"mean_probability":forecast,"observed_rate":observed})
    return {"brier":brier,"ece":ece,"roc_auc":u.safe_auc(actual,probability),
            "average_precision":u.safe_auc(actual,probability,True)},bins


def verify_references(metrics):
    phase22.verify_references(metrics)
    archive=pd.read_csv(phase24.RESULTS/"validation_metrics.csv")
    keys=["experiment","seed","scenario","patient_id","scope","horizon_min"]
    fields=["n",*phase192.MEASURES]
    pd.testing.assert_frame_equal(metrics[metrics.experiment.eq(BASE)].set_index(keys)[fields].sort_index(),
                                  archive[archive.experiment.eq(BASE)].set_index(keys)[fields].sort_index(),
                                  rtol=1e-6,atol=1e-7,check_dtype=False)


def paired_and_strict(metrics):
    keys=["seed","scenario","patient_id","scope","horizon_min"]
    rows=[]
    for name in METHODS:
        current=metrics[metrics.experiment.eq(name)].set_index(keys)
        for ref in (BASE,F5):
            original=metrics[metrics.experiment.eq(ref)].set_index(keys)
            for ix,row in current.iterrows():
                rows.append({"experiment":name,"reference":ref,**dict(zip(keys,ix,strict=True)),
                             **phase192.deltas(row,original.loc[ix])})
    changes=pd.DataFrame(rows)
    checks=[]
    for (name,ref,seed,mode),table in changes.query("patient_id=='all' and scope=='endpoint'").groupby(
            ["experiment","reference","seed","scenario"]):
        h=table.set_index("horizon_min")
        strict=phase192.strict_objective(h.loc[60],h.loc[120])
        strict["low60_improved"]=h.at[60,"delta_low_threshold_accuracy"]>0.
        checks.append({"experiment":name,"reference":ref,"seed":seed,"scenario":mode,**strict,"objective_met":all(strict.values())})
    return changes,pd.DataFrame(checks)


def validate(plan,commit):
    lock_commit=phase11.checked_commit(LOCK)
    lock=read_json(LOCK)
    if lock["plan_sha256"]!=sha256(PLAN) or any(sha256(RESULTS/f"{name}.csv")!=digest for name,digest in lock["evidence"].items()):
        raise ValueError("Validation lock or development evidence changed")
    start=perf_counter()
    prepared=prepare("validation",sha256(PLAN))
    if prepared.cache["identity"]["source"]["checkpoints"]!=lock["source_identity"]["source"]["checkpoints"]:
        raise ValueError("Source checkpoint identities differ")
    scales=infer_scales(prepared,lock)
    u6,factors=corrected_path(prepared,scales,lock)
    paths={name:(u6 if name==METHODS[5] else paths_for(prepared,name)) for name in (*REFERENCES,*METHODS)}
    shape=(len(SEEDS),len(SCENARIOS),len(prepared.records),3)
    for name in REFERENCES:
        values=np.empty(shape)
        for m,mode in enumerate(SCENARIOS):
            for h,horizon in enumerate(u.HORIZONS):
                values[:,m,:,h]=lock["calibration"][name][f"{mode}/{horizon}"]["constant_scale"]
        scales[name]=values
    metrics,intervals,alerts,probability,reliability,confidence,matched,retention,scale_quality=[],[],[],[],[],[],[],[],[]
    records=prepared.records
    patients={"all":slice(None),**records.groupby("patient_id").indices}
    for name,path in paths.items():
        for s,seed in enumerate(SEEDS):
            for m,mode in enumerate(SCENARIOS):
                point=path[s,m]
                target=prepared.arrays["target"]
                metrics.extend(curve_metric_rows(name,seed,mode,point,target,records))
                for h,horizon in enumerate(u.HORIZONS):
                    i=u.POSITIONS[h]
                    key=f"{mode}/{horizon}"
                    scale=scales[name][s,m,:,h]
                    dist=lock["calibration"][name][key]
                    lower,upper,pl,ph=u.forecast_distribution(dist["distribution"],point[:,i],scale)
                    if ((pl+ph)>1.+1e-9).any():
                        raise AssertionError("Low/high probability incoherence")
                    scale_quality.append({"experiment":name,"seed":seed,"scenario":mode,"horizon_min":horizon,
                                          **u.scale_score(scale,point[:,i],target[:,i])})
                    for patient,ix in patients.items():
                        actual=target[ix,i]
                        predicted=point[ix,i]
                        for level in u.LEVELS:
                            intervals.append({"experiment":name,"seed":seed,"scenario":mode,"horizon_min":horizon,
                                              "patient_id":patient,"nominal":level,"n":len(actual),
                                              **u.interval_score(actual,lower[level][ix],upper[level][ix],level)})
                        for event,p in (("low",pl),("high",ph)):
                            y=u.events(actual,event)
                            called=u.events(predicted,event)
                            alerts.append({"experiment":name,"seed":seed,"scenario":mode,"horizon_min":horizon,
                                           "patient_id":patient,"policy":"point","event":event,**u.detection(y,called)})
                            if name==METHODS[6]:
                                threshold=lock["alert_thresholds"][key][event]["threshold"]
                                alerts.append({"experiment":name,"seed":seed,"scenario":mode,"horizon_min":horizon,
                                    "patient_id":patient,"policy":"locked_probability","event":event,
                                    **u.detection(y,p[ix]>=threshold)})
                            if patient=="all":
                                scores,bins=probability_metrics(y,p[ix])
                                identity={"experiment":name,"seed":seed,"scenario":mode,"horizon_min":horizon,"event":event}
                                probability.append({**identity,**scores})
                                reliability.extend({**identity,**b} for b in bins)
                                if name in METHODS:
                                    refs=(BASE,F5) if name!=METHODS[6] else REFERENCES
                                    for ref in refs:
                                        matched.append({**identity,"reference":ref,
                                            **u.matched_recall(p,target[:,i],point[:,i],paths[ref][s,m,:,i],event)})
                    if name in METHODS:
                        group=np.digitize(scale,dist["confidence_cutoffs"])
                        for j,label in enumerate(("high","medium","low")):
                            mask=group==j
                            if not mask.any():
                                continue
                            confidence.append({"experiment":name,"seed":seed,"scenario":mode,"horizon_min":horizon,
                                               "confidence":label,"mean_scale":scale[mask].mean(),
                                               **metric_row(point[mask,i],target[mask,i]),
                                               "coverage90":u.interval_score(target[mask,i],lower[.90][mask],upper[.90][mask],.90)["coverage"],
                                               "width90":(upper[.90][mask]-lower[.90][mask]).mean()})
                    if name==METHODS[5] and m==1:
                        for patient,ix in patients.items():
                            values=factors[s,ix,h]
                            active=np.abs(prepared.r6[s,m,ix,i]-prepared.parent[s,m,ix,i])>.1
                            retention.append({"experiment":name,"seed":seed,"patient_id":patient,"horizon_min":horizon,
                                              "n":len(values),"mean_retention":values.mean(),
                                              "correction_active_fraction":active.mean(),
                                              "attenuated_active_fraction":((values<1.-1e-8)&active).mean()})
        print(f"Evaluated all point, interval and alert outcomes for {name}.",flush=True)
    metrics=pd.DataFrame(metrics)
    verify_references(metrics)
    changes,strict=paired_and_strict(metrics)
    pooled=metrics[metrics.patient_id.eq("all")]
    pooled=pooled[~(pooled.experiment.eq("A0")&pooled.seed.ne(42))]
    guards=phase7_report.acceptance(pooled,candidates=[*REFERENCES[1:],*METHODS],a1_reference=prepared.a1)
    aggregate=aggregate_across_seeds(metrics,["experiment","scenario","patient_id","scope","horizon_min"],MEASURES)
    paired=aggregate_across_seeds(changes,["experiment","reference","scenario","patient_id","scope","horizon_min"],
                                  [key for key in changes if key.startswith("delta_")])
    tables={"validation_metrics":metrics,"validation_mean_sd":aggregate,"validation_changes":changes,
            "validation_change_mean_sd":paired,"validation_intervals":pd.DataFrame(intervals),
            "validation_alerts":pd.DataFrame(alerts),"validation_probability_metrics":pd.DataFrame(probability),
            "validation_probability_reliability":pd.DataFrame(reliability),"validation_confidence":pd.DataFrame(confidence),
            "validation_matched_recall":pd.DataFrame(matched),"validation_gate_retention":pd.DataFrame(retention),
            "validation_uncertainty_quality":pd.DataFrame(scale_quality),"validation_guardrails":guards,
            "validation_strict":strict}
    equal=(metrics[metrics.patient_id.ne("all")].groupby(["experiment","scenario","seed","scope","horizon_min"])[list(MEASURES)]
           .mean().reset_index())
    tables["validation_equal_patient"]=equal
    for name,table in tables.items():
        table.to_csv(RESULTS/f"{name}.csv",index=False)
    write_json(RESULTS/"validation_audit.json",{"plan_commit":commit,"validation_lock_commit":lock_commit,
        "frozen_references_reproduced":True,"testing_rows_loaded":False,"source_feature_cache":prepared.cache,
        "source_cache":prepared.source_cache,"windows":len(records),"seconds":perf_counter()-start,
        "no_windows_excluded":True,"U1_U5_U7_point_forecasts_equal_R6":True,
        "U6_120_endpoint_equal_R6":True})
    print("Completed locked full-window Phase 26 uncertainty and alert evaluation.",flush=True)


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
