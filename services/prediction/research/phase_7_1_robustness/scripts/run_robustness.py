#!/usr/bin/env python3
from __future__ import annotations
import hashlib,json,sys,time
from pathlib import Path
import numpy as np
import pandas as pd
import torch

HERE=Path(__file__).resolve(); ROOT=HERE.parents[1]; PREDICTION=HERE.parents[3]
PHASE1=ROOT.parent/"phase_1_sensitivity"; PHASE5=ROOT.parent/"phase_5_calibration"; PHASE7=ROOT.parent/"phase_7_time_varying"
RESULTS=ROOT/"results"; CACHE=ROOT/"cache"
for d in [RESULTS,CACHE]: d.mkdir(parents=True,exist_ok=True)
for p in [PREDICTION,PHASE5/"scripts",PHASE7/"scripts"]: sys.path.insert(0,str(p))
import optimize  # noqa: E402
from bolus_optimization.physiology import initialize_state,predict_from_state  # noqa: E402
from common import apply_correction,build_model,frozen_theta,load_contract,patient_groups  # noqa: E402
from profiles import calibrate_profile  # noqa: E402
from run_phase7 import (condition_table,corrected_rows,duration_tables,forecast_tables,
                        matched_development,profile_rows,temporal_predictions)  # noqa: E402
from temporal import simulate_time_varying  # noqa: E402

FAMILIES=["V1","V2","V3"]
WEIGHTS={"deployment_120":.3,"open_24":.3,"open_48":.3,"known_120":.1}

def write_json(path,value): path.write_text(json.dumps(value,indent=2,default=str)+"\n")
def configs(): return json.loads((PHASE7/"experiment_config.json").read_text())["screen_configurations"]
def weighted(values): return sum(WEIGHTS[k]*values[k] for k in WEIGHTS)
def offset(key,replicate):
    choices=[180,360,540,720,900,1080,1260]; digest=hashlib.sha256(f"{key}|{replicate}".encode()).hexdigest(); return choices[int(digest[:8],16)%len(choices)]

def development_long(frame,groups,cutoffs):
    selected=pd.read_csv(PHASE1/"results/selected_episodes.csv"); selected=selected[selected.split=="development"].reset_index(drop=True)
    histories=[]; gh=[]; replay=[]; future=[]; target=[]; kept=[]
    for row in selected.itertuples():
        if pd.Timestamp(row.origin)<cutoffs[row.patient_id]: continue
        group=groups[(row.dataset,row.patient_id)]; i=int(row.local_index)
        if i+576>=len(group): continue
        kept.append(row._asdict()); histories.append(group.loc[i-288:i,list(optimize.FEATURES)].to_numpy(np.float32)); gh.append(group.cgm_mg_dl.iloc[i-72:i+1].to_numpy(np.float32)); replay.append(group.loc[i-72:i-1,["basal_rate_u_per_hour","bolus_u","consumed_carbs_g"]].to_numpy(np.float32)); future.append(group.loc[i:i+575,["basal_rate_u_per_hour","bolus_u","consumed_carbs_g"]].to_numpy(np.float32)); target.append(group.cgm_mg_dl.iloc[i+1:i+577].to_numpy(np.float32))
    return pd.DataFrame(kept),*[torch.from_numpy(np.stack(x)) for x in [histories,gh,replay,future]],np.stack(target)

def fit_config(model,groups,records,p2,family,config):
    path=CACHE/f"profiles_{family}_{config['name']}.pt"
    if path.exists(): return torch.load(path,weights_only=False)
    results={}
    for row in records.sort_values("origin").groupby("patient_id",sort=True).first().reset_index().itertuples():
        group=groups[(row.dataset,row.patient_id)]; cutoff=pd.Timestamp(row.origin)
        from common import historical_episodes
        built=historical_episodes(group,cutoff,7,24,12); (histories,gh,replay,future,target),indexes=built
        theta=apply_correction(frozen_theta(model,histories),"P2",torch.tensor(p2[row.patient_id]["delta"],dtype=torch.float32)); origins=pd.to_datetime(group.timestamp.iloc[indexes].to_numpy())
        results[row.patient_id]=calibrate_profile(optimize,family,theta,gh,replay,future,target,origins,unity_lambda=config["unity_lambda"],smoothness_lambda=config["smoothness_lambda"],learning_rate=config["learning_rate"],max_updates=config["max_updates"])
    torch.save(results,path); return results

def open_prediction(records,gh,replay,future,theta,profiles,origins=None):
    if origins is None: origins=pd.to_datetime(records.origin)
    result,_,sat=simulate_time_varying(optimize,gh,replay,future,theta,origins,profile_rows(records,profiles,"si_profile"),profile_rows(records,profiles,"egp_profile")); return result.detach().numpy(),sat

def patient_metrics(forecast_predictions,actual,records,open_predictions,long_actual,long_records):
    rows=[]
    for patient in sorted(records.patient_id.unique()):
        fi=np.asarray(list(records[records.patient_id==patient].index)); oi=np.asarray(list(long_records[long_records.patient_id==patient].index))
        row={"patient_id":patient,"known_120":np.abs(forecast_predictions["known"][fi,23]-actual[fi,23]).mean(),"deployment_120":np.abs(forecast_predictions["deployment"][fi,23]-actual[fi,23]).mean(),"open_24":np.abs(open_predictions[oi,:288]-long_actual[oi,:288]).mean(),"open_48":np.abs(open_predictions[oi]-long_actual[oi]).mean()}; rows.append(row)
    return pd.DataFrame(rows)

def score_table(candidate,reference):
    result=candidate[["patient_id"]].copy()
    for metric in WEIGHTS: result[metric+"_relative_improvement"]=(reference[metric]-candidate[metric])/reference[metric]
    result["weighted_score"]=sum(WEIGHTS[k]*result[k+"_relative_improvement"] for k in WEIGHTS); return result

def main():
    loaded,frame,compatibility=load_contract(); model=build_model(loaded).eval(); [p.requires_grad_(False) for p in model.parameters()]; groups=patient_groups(frame)
    dataset,records=matched_development(frame,groups); histories,future,target_tensor=dataset.tensors; actual=target_tensor.numpy(); cutoffs={p:pd.Timestamp(x) for p,x in records.groupby("patient_id").origin.min().items()}
    p2=torch.load(PHASE7/"cache/development_p2.pt",weights_only=False); theta=corrected_rows(frozen_theta(model,histories),records,p2)
    long_records,long_h,long_gh,long_replay,long_future,long_actual=development_long(frame,groups,cutoffs); theta_long=corrected_rows(frozen_theta(model,long_h),long_records,p2)
    dep=future.clone(); dep[:,1:,1:]=0
    with torch.inference_mode():
        p2_forecast={"known":optimize.simulate(histories,future,theta).numpy(),"deployment":optimize.simulate(histories,dep,theta).numpy()}; state=initialize_state(long_gh,long_replay,theta_long).state; p2_open=predict_from_state(state,theta_long,long_future).glucose_mg_dl.numpy()
    p2_patient=patient_metrics(p2_forecast,actual,records,p2_open,long_actual,long_records)
    p2_patient.to_csv(RESULTS/"development_p2_patient_metrics.csv",index=False)
    folds={patient:i%5 for i,patient in enumerate(sorted(records.patient_id.unique()))}; rows=[]; patient_rows=[]; stored={}
    for config in configs():
        for family in FAMILIES:
            started=time.perf_counter(); profiles=fit_config(model,groups,records,p2,family,config)
            with torch.inference_mode(): forecast,_=temporal_predictions(histories,future,theta,records,profiles); opened,saturation=open_prediction(long_records,long_gh,long_replay,long_future,theta_long,profiles)
            metrics=patient_metrics(forecast,actual,records,opened,long_actual,long_records); scores=score_table(metrics,p2_patient); scores["family"]=family; scores["configuration"]=config["name"]; patient_rows.append(scores); stored[(family,config["name"])]=(profiles,forecast,opened,metrics)
            fold_scores=[]
            for fold in range(5):
                patients=[p for p,f in folds.items() if f==fold]; value=scores[scores.patient_id.isin(patients)].weighted_score.mean(); fold_scores.append(value); rows.append({"family":family,"configuration":config["name"],"fold":fold,"patients":len(patients),"weighted_score":value})
            positive=scores.weighted_score.clip(lower=0); loo=[scores[scores.patient_id!=p].weighted_score.mean() for p in scores.patient_id]
            rows.append({"family":family,"configuration":config["name"],"fold":"mean","patients":17,"weighted_score":np.mean(fold_scores),"patient_mean_score":scores.weighted_score.mean(),"patients_improved":int((scores.weighted_score>0).sum()),"improved_fraction":float((scores.weighted_score>0).mean()),"minimum_loo_score":min(loo),"maximum_positive_gain_fraction":positive.max()/positive.sum() if positive.sum()>0 else np.nan,"profile_saturation":saturation,"runtime_seconds":time.perf_counter()-started})
            print("cv",family,config["name"],np.mean(fold_scores),flush=True)
    cv=pd.DataFrame(rows); cv.to_csv(RESULTS/"development_cv_scores.csv",index=False); patient_scores=pd.concat(patient_rows,ignore_index=True); patient_scores.to_csv(RESULTS/"development_patient_scores.csv",index=False)
    summary=cv[cv.fold=="mean"].copy().sort_values(["weighted_score","family"],ascending=[False,True]); winner=summary.iloc[0]; selected_family,selected_name=winner.family,winner.configuration; selected_config=next(x for x in configs() if x["name"]==selected_name)
    write_json(RESULTS/"locked_selection.json",{"family":selected_family,"configuration":selected_config,"score":winner.weighted_score,"source":"development-only five-fold patient-disjoint CV","validation_previously_exposed_but_not_used_for_selection":True})
    profiles,aligned_forecast,aligned_open,selected_metrics=stored[(selected_family,selected_name)]

    random_rows=[]
    for replicate in range(5):
        forecast_origins=pd.to_datetime([pd.Timestamp(row.origin)+pd.Timedelta(minutes=offset(f"{row.dataset}|{row.patient_id}|{row.origin}",replicate)) for row in records.itertuples()]); open_origins=pd.to_datetime([pd.Timestamp(row.origin)+pd.Timedelta(minutes=offset(f"{row.dataset}|{row.patient_id}|{row.origin}",replicate)) for row in long_records.itertuples()])
        with torch.inference_mode():
            si=profile_rows(records,profiles,"si_profile"); egp=profile_rows(records,profiles,"egp_profile"); known,_,_=simulate_time_varying(optimize,histories[:,-73:,0],histories[:,-73:-1,1:],future,theta,forecast_origins,si,egp); deployment,_,_=simulate_time_varying(optimize,histories[:,-73:,0],histories[:,-73:-1,1:],dep,theta,forecast_origins,si,egp); opened,_=open_prediction(long_records,long_gh,long_replay,long_future,theta_long,profiles,open_origins)
        metrics=patient_metrics({"known":known.numpy(),"deployment":deployment.numpy()},actual,records,opened,long_actual,long_records); scores=score_table(metrics,p2_patient)
        random_rows.append({"replicate":replicate,"weighted_score":scores.weighted_score.mean(),"aligned_score":score_table(selected_metrics,p2_patient).weighted_score.mean(),"aligned_minus_randomized":score_table(selected_metrics,p2_patient).weighted_score.mean()-scores.weighted_score.mean()})
    pd.DataFrame(random_rows).to_csv(RESULTS/"randomized_clock_controls.csv",index=False)

    stability_rows=[]; second_profiles={}
    for patient in sorted(records.patient_id.unique()):
        first=cutoffs[patient]; group_key=next(key for key in groups if key[1]==patient); group=groups[group_key]; second=first+pd.Timedelta(days=7)
        from common import historical_episodes
        built=historical_episodes(group,second,7,24,12)
        if built is None: continue
        (h,gh,rp,fu,ta),idx=built; th=apply_correction(frozen_theta(model,h),"P2",torch.tensor(p2[patient]["delta"],dtype=torch.float32)); result=calibrate_profile(optimize,selected_family,th,gh,rp,fu,ta,pd.to_datetime(group.timestamp.iloc[idx].to_numpy()),unity_lambda=selected_config["unity_lambda"],smoothness_lambda=selected_config["smoothness_lambda"],learning_rate=selected_config["learning_rate"],max_updates=selected_config["max_updates"]); second_profiles[patient]=result
        for kind in ["si_profile","egp_profile"]:
            first_values=np.asarray(profiles[patient][kind]); second_values=np.asarray(result[kind]); stability_rows.append({"patient_id":patient,"profile":kind,"mean_absolute_change":np.abs(second_values-first_values).mean(),"maximum_absolute_change":np.abs(second_values-first_values).max(),"correlation":np.corrcoef(first_values,second_values)[0,1] if np.std(first_values)>0 and np.std(second_values)>0 else np.nan,"first_bound_saturation":profiles[patient]["bound_saturation"],"second_bound_saturation":result["bound_saturation"]})
    pd.DataFrame(stability_rows).to_csv(RESULTS/"profile_period_stability.csv",index=False)

    selected_scores=score_table(selected_metrics,p2_patient); positive=selected_scores.weighted_score.clip(lower=0); random=pd.DataFrame(random_rows)
    p2_tables=list(forecast_tables(p2_forecast,actual,records)); selected_tables=list(forecast_tables(aligned_forecast,actual,records))
    for table,name in [(p2_tables[2],"P2_fixed"),(p2_tables[3],"P2_fixed"),(selected_tables[2],selected_family),(selected_tables[3],selected_family)]: table.loc[:,"model"]=name
    development_classification=pd.concat([p2_tables[2],selected_tables[2]],ignore_index=True); development_patient_classification=pd.concat([p2_tables[3],selected_tables[3]],ignore_index=True); development_classification.to_csv(RESULTS/"development_classification_metrics.csv",index=False); development_patient_classification.to_csv(RESULTS/"development_patient_classification_metrics.csv",index=False)
    development_duration,development_patient_duration=duration_tables({"P2_fixed":p2_forecast,selected_family:aligned_forecast},actual,histories,records); development_duration.to_csv(RESULTS/"development_duration_event_metrics.csv",index=False); development_patient_duration.to_csv(RESULTS/"development_patient_duration_event_metrics.csv",index=False)
    def short_macro(prediction,minutes):
        step=minutes//5; return np.mean([np.abs(prediction[np.asarray(list(idx)),step-1]-actual[np.asarray(list(idx)),step-1]).mean() for idx in records.groupby("patient_id").groups.values()])
    def event(table,model_name,metric): return float(table[(table.model==model_name)&(table.scenario=="deployment_no_new_events")&(table.horizon_minutes==120)&(table.event=="hypoglycemia")&(table.aggregation=="pooled")][metric].iloc[0])
    def alerts(model_name): return float(development_duration[(development_duration.model==model_name)&(development_duration.scenario=="deployment")&(development_duration.aggregation=="pooled")].false_alerts_per_patient_day.iloc[0])
    acceptance={"positive_mean_score":selected_scores.weighted_score.mean()>0,"all_loo_scores_positive":all(selected_scores[selected_scores.patient_id!=p].weighted_score.mean()>0 for p in selected_scores.patient_id),"improved_patient_fraction_at_least_0_6":(selected_scores.weighted_score>0).mean()>=.6,"single_patient_positive_gain_fraction_at_most_0_5":positive.max()/positive.sum()<=.5,"short_horizon_deterioration_below_0_5":all(short_macro(aligned_forecast["deployment"],m)-short_macro(p2_forecast["deployment"],m)<.5 for m in [30,60]),"hypoglycemia_precision_deterioration_below_0_05":event(development_classification,selected_family,"precision")-event(development_classification,"P2_fixed","precision")>-.05,"hypoglycemia_f1_deterioration_below_0_05":event(development_classification,selected_family,"f1")-event(development_classification,"P2_fixed","f1")>-.05,"false_alert_increase_below_0_25":alerts(selected_family)-alerts("P2_fixed")<.25,"zero_profile_saturation":winner.profile_saturation==0,"aligned_score_exceeds_random_mean":selected_scores.weighted_score.mean()>random.weighted_score.mean(),"aligned_wins_at_least_3_of_5":int((random.aligned_minus_randomized>0).sum())>=3}
    acceptance={k:bool(v) for k,v in acceptance.items()}; acceptance["development_robustness_pass"]=all(acceptance.values()); write_json(RESULTS/"development_acceptance.json",acceptance)
    condition_table({"P2_fixed":p2_forecast,selected_family:aligned_forecast},actual,records,groups).to_csv(RESULTS/"development_condition_metrics.csv",index=False)
    np.savez_compressed(CACHE/"development_selected_predictions.npz",actual=actual,long_actual=long_actual,p2_known=p2_forecast["known"],p2_deployment=p2_forecast["deployment"],p2_open=p2_open,aligned_known=aligned_forecast["known"],aligned_deployment=aligned_forecast["deployment"],aligned_open=aligned_open)
    write_json(RESULTS/"development_counts.json",{"patients":17,"forecast_origins":len(records),"open_loop_episodes":len(long_records),"folds":{str(i):sum(v==i for v in folds.values()) for i in range(5)},"test_rows_loaded":False,"future_cgm_updates":False,"compatibility":compatibility})
    print("selected",selected_family,selected_name,acceptance,flush=True)

if __name__=="__main__": main()
