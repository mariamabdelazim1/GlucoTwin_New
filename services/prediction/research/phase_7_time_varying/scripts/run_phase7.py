#!/usr/bin/env python3
"""Select, fit, and evaluate frozen patient time-varying profiles."""
from __future__ import annotations
import json, sys, time
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from torch.utils.data import TensorDataset

HERE=Path(__file__).resolve(); ROOT=HERE.parents[1]; PREDICTION=HERE.parents[3]
PHASE5=ROOT.parent/"phase_5_calibration"; PHASE51=ROOT.parent/"phase_5_1_confirmation"; PHASE6=ROOT.parent/"phase_6_ukf"
RESULTS=ROOT/"results"; CACHE=ROOT/"cache"
for directory in (RESULTS,CACHE): directory.mkdir(parents=True,exist_ok=True)
for path in [PREDICTION,HERE.parent,PHASE5/"scripts",PHASE51/"scripts",PHASE6/"scripts"]: sys.path.insert(0,str(path))
import optimize  # noqa: E402
from bolus_optimization.physiology import initialize_state,predict_from_state  # noqa: E402
from common import apply_correction,build_model,build_windows,calibrate,frozen_theta,historical_episodes,load_contract,long_arrays,patient_groups,sha256  # noqa: E402
from evaluate import matched_validation  # noqa: E402
from run_confirmation import bootstrap,duration_aggregate,duration_counts,forecast_tables,open_tables  # noqa: E402
from profiles import calibrate_profile  # noqa: E402
from temporal import deterministic_offset_minutes,simulate_time_varying  # noqa: E402

FAMILIES=["V1","V2","V3"]; MODELS=["A0","P2_fixed","V1","V2","V3","V4"]
HORIZONS=[5,30,60,120,240]; OPEN_HOURS=[2,4,6,12,24,48]

def write_json(path,value): path.write_text(json.dumps(value,indent=2,default=str)+"\n")
def configs(): return json.loads((ROOT/"experiment_config.json").read_text())["screen_configurations"]
def first_origins(records): return records.sort_values("origin").groupby("patient_id",sort=True).first().reset_index()

def fit_p2(model,groups,records,max_episodes=28):
    results={}
    for row in first_origins(records).itertuples():
        result=calibrate(model,groups[(row.dataset,row.patient_id)],pd.Timestamp(row.origin),"P2",7,1.,lambda_p=.001,max_iterations=30,lr=.05,max_episodes=max_episodes)
        if not result["success"]: raise RuntimeError(result)
        results[row.patient_id]=result
    return results

def corrected_rows(base,records,p2):
    return torch.stack([apply_correction(base[i:i+1],"P2",torch.tensor(p2[row.patient_id]["delta"],dtype=base.dtype))[0] for i,row in records.iterrows()])

def calibration_arrays(model,group,cutoff,p2_result,max_episodes):
    built=historical_episodes(group,cutoff,7,24,max_episodes)
    if built is None: raise RuntimeError("insufficient temporal-profile history")
    (histories,gh,replay,future,target),indexes=built
    base=frozen_theta(model,histories); corrected=apply_correction(base,"P2",torch.tensor(p2_result["delta"],dtype=base.dtype))
    origins=pd.to_datetime(group.timestamp.iloc[indexes].to_numpy())
    if pd.Timestamp(origins.max())>pd.Timestamp(cutoff): raise AssertionError("profile origin exceeds cutoff")
    return corrected,gh,replay,future,target,origins

def fit_profiles(model,groups,records,p2,family,config,max_episodes):
    results={}
    for row in first_origins(records).itertuples():
        arrays=calibration_arrays(model,groups[(row.dataset,row.patient_id)],pd.Timestamp(row.origin),p2[row.patient_id],max_episodes)
        results[row.patient_id]=calibrate_profile(optimize,family,*arrays,unity_lambda=config["unity_lambda"],smoothness_lambda=config["smoothness_lambda"],learning_rate=config["learning_rate"],max_updates=config["max_updates"])
    return results

def profile_rows(records,profiles,field): return torch.tensor(np.stack([profiles[row.patient_id][field] for row in records.itertuples()]),dtype=torch.float32)

def temporal_predictions(histories,future,theta,records,profiles,offsets=False):
    gh=histories[:,-73:,0]; replay=histories[:,-73:-1,1:]; origins=pd.to_datetime(records.origin.to_numpy())
    if offsets: origins=pd.to_datetime([origin+pd.Timedelta(minutes=deterministic_offset_minutes(row.dataset,row.patient_id,origin)) for origin,row in zip(origins,records.itertuples())])
    si=profile_rows(records,profiles,"si_profile"); egp=profile_rows(records,profiles,"egp_profile")
    known,_,saturation=simulate_time_varying(optimize,gh,replay,future,theta,origins,si,egp)
    deployment_inputs=future.clone(); deployment_inputs[:,1:,1:]=0
    deployment,_,dep_saturation=simulate_time_varying(optimize,gh,replay,deployment_inputs,theta,origins,si,egp)
    return {"known":known.detach().numpy(),"deployment":deployment.detach().numpy()},saturation+dep_saturation

def macro120(prediction,target,records):
    return float(np.mean([np.abs(prediction[np.asarray(list(idx)),23]-target[np.asarray(list(idx)),23]).mean() for idx in records.groupby("patient_id").groups.values()]))

def matched_development(frame,groups):
    dataset,records=build_windows(frame,"development",48,256,707,stride=24); indexes=[]
    for (dataset_name,patient),part in records.groupby(["dataset","patient_id"]):
        start=pd.Timestamp(groups[(dataset_name,patient)].timestamp.iloc[0]); eligible=part[pd.to_datetime(part.origin)>=start+pd.Timedelta(days=8,hours=2)].sort_values("origin")
        positions=np.linspace(0,len(eligible)-1,8,dtype=int); indexes+=eligible.iloc[positions].index.tolist()
    indexes=np.asarray(sorted(indexes)); return TensorDataset(*(x[indexes] for x in dataset.tensors)),records.loc[indexes].reset_index(drop=True)

def screen(model,frame,groups):
    dataset,records=matched_development(frame,groups); histories,future,target=dataset.tensors
    p2_cache=CACHE/"development_p2.pt"
    if p2_cache.exists(): p2=torch.load(p2_cache,weights_only=False)
    else: p2=fit_p2(model,groups,records,max_episodes=12); torch.save(p2,p2_cache)
    theta=corrected_rows(frozen_theta(model,histories),records,p2); rows=[]
    for config in configs():
        for family in FAMILIES:
            started=time.perf_counter(); profiles=fit_profiles(model,groups,records,p2,family,config,12)
            prediction,saturation=temporal_predictions(histories,future,theta,records,profiles)
            rows.append({"family":family,"configuration":config["name"],"patients":17,"origins":len(records),"deployment_120_patient_macro_mae":macro120(prediction["deployment"],target.numpy(),records),"known_120_patient_macro_mae":macro120(prediction["known"],target.numpy(),records),"mean_selected_calibration_loss":np.mean([x["selected_loss"] for x in profiles.values()]),"patients_zero_retained":sum(x["zero_retained"] for x in profiles.values()),"profile_bound_saturation":saturation,"numerical_failures":0,"runtime_seconds":time.perf_counter()-started})
            print("screen",family,config["name"],rows[-1]["deployment_120_patient_macro_mae"],flush=True)
    table=pd.DataFrame(rows).sort_values(["deployment_120_patient_macro_mae","mean_selected_calibration_loss","family"]); table.to_csv(RESULTS/"development_screen.csv",index=False)
    winner=table.iloc[0]; selected=next(x for x in configs() if x["name"]==winner.configuration)
    write_json(RESULTS/"locked_selection.json",{"family":winner.family,"configuration":selected,"selection_source":"17 development patients, 136 origins","validation_seen":False})
    return winner.family,selected

def add_forecast(model_name,predictions,target,records):
    tables=list(forecast_tables(predictions,target,records))
    for table in tables: table.loc[:,"model"]=model_name
    return tables
def add_open(model_name,prediction,target,records):
    aggregate,patient=open_tables(prediction,target,records); aggregate.loc[:,"model"]=model_name; patient.loc[:,"model"]=model_name; return aggregate,patient

def duration_tables(predictions,target,histories,records):
    aggregate,patient=[],[]; origin_glucose=histories[:,-1,0].numpy()
    for model_name,scenarios in predictions.items():
        for scenario,prediction in scenarios.items():
            all_raw,details=[],[]
            for patient_id,indexes in records.groupby("patient_id").groups.items():
                idx=np.asarray(list(indexes)); raw=[duration_counts(target[i,:24],prediction[i,:24],origin_glucose[i]<70) for i in idx]; result=duration_aggregate(raw,len(idx)*2/24)
                row={"model":model_name,"scenario":scenario,"patient_id":patient_id,"evaluated_patient_days":len(idx)*2/24,**result}; patient.append(row); details.append(row); all_raw+=raw
            pooled=duration_aggregate(all_raw,len(records)*2/24); aggregate.append({"model":model_name,"scenario":scenario,"aggregation":"pooled","eligible_patients":sum(x["events"]>0 for x in details),"evaluated_patient_days":24,**pooled}); aggregate.append({"model":model_name,"scenario":scenario,"aggregation":"patient_macro","eligible_patients":sum(x["events"]>0 for x in details),"evaluated_patient_days":24,**pooled,"event_recall":np.nanmean([x["event_recall"] for x in details]),"false_alerts_per_patient_day":np.mean([x["false_alerts_per_patient_day"] for x in details])})
    return pd.DataFrame(aggregate),pd.DataFrame(patient)

def condition_table(predictions,target,records,groups):
    rows=[]; conditions=[]
    for row in records.itertuples():
        group=groups[(row.dataset,row.patient_id)]; index=int(row.local_index); recent2=group.iloc[index-24:index]; recent4=group.iloc[index-48:index]
        conditions.append({"overnight":pd.Timestamp(row.origin).hour<6,"fasting":recent4.consumed_carbs_g.sum()==0 and recent4.bolus_u.sum()==0,"post_meal":recent2.consumed_carbs_g.sum()>0})
    for model_name,scenarios in predictions.items():
        for scenario,prediction in scenarios.items():
            for condition in ["overnight","fasting","post_meal"]:
                mask=np.asarray([x[condition] for x in conditions]); error=prediction[mask,23]-target[mask,23]
                rows.append({"model":model_name,"scenario":scenario,"condition":condition,"origins":int(mask.sum()),"mae_mg_dl":np.abs(error).mean(),"rmse_mg_dl":np.sqrt(np.mean(error**2)),"bias_mg_dl":error.mean()})
    return pd.DataFrame(rows)

def main():
    loaded,frame,compatibility=load_contract(); model=build_model(loaded).eval(); [p.requires_grad_(False) for p in model.parameters()]; groups=patient_groups(frame)
    selected_family,selected_config=screen(model,frame,groups)
    dataset,records,_=matched_validation(frame); histories,future,target_tensor=dataset.tensors; target=target_tensor.numpy()
    table=pd.read_csv(PHASE51/"results/calibration_confirmation.csv").set_index("patient_id")
    p2={patient:{"delta":table.loc[patient,["delta_tmax_i","delta_tmax_g","delta_egp0"]].to_numpy(np.float32),"success":True} for patient in records.patient_id.unique()}
    base=frozen_theta(model,histories); theta=corrected_rows(base,records,p2); profiles={}; profile_logs=[]
    for family in FAMILIES:
        profiles[family]=fit_profiles(model,groups,records,p2,family,selected_config,28)
        for patient,result in profiles[family].items(): profile_logs.append({"model":family,"patient_id":patient,**{k:v for k,v in result.items() if k not in ["si_profile","egp_profile","evaluated_candidates"]},**{f"si_{j}":result["si_profile"][j] for j in range(4)},**{f"egp_{j}":result["egp_profile"][j] for j in range(4)}})
        print("fit validation",family,flush=True)
    pd.DataFrame(profile_logs).to_csv(RESULTS/"learned_profiles.csv",index=False)

    predictions={}; dep=future.clone(); dep[:,1:,1:]=0
    with torch.inference_mode():
        predictions["A0"]={"known":optimize.simulate(histories,future,base).numpy(),"deployment":optimize.simulate(histories,dep,base).numpy()}; predictions["P2_fixed"]={"known":optimize.simulate(histories,future,theta).numpy(),"deployment":optimize.simulate(histories,dep,theta).numpy()}; saturations={}
        for family in FAMILIES: predictions[family],saturations[family]=temporal_predictions(histories,future,theta,records,profiles[family])
        predictions["V4"],saturations["V4"]=temporal_predictions(histories,future,theta,records,profiles[selected_family],offsets=True)
    parts=[[],[],[],[]]
    for model_name,prediction in predictions.items():
        for destination,result in zip(parts,add_forecast(model_name,prediction,target,records)): destination.append(result)
    forecasting,patient_forecasting,classification,patient_classification=[pd.concat(x,ignore_index=True) for x in parts]

    selected,long_h,long_gh,long_replay,long_future,long_target=long_arrays(frame); keep=[]
    for i,row in selected.iterrows():
        start=pd.Timestamp(groups[(row.dataset,row.patient_id)].timestamp.iloc[0])
        if pd.Timestamp(row.origin)>=start+pd.Timedelta(days=8,hours=2): keep.append(i)
    selected=selected.iloc[keep].reset_index(drop=True); long_h=long_h[keep]; long_gh=long_gh[keep]; long_replay=long_replay[keep]; long_future=long_future[keep]; long_target=long_target[keep]
    base_long=frozen_theta(model,long_h); theta_long=corrected_rows(base_long,selected,p2); open_predictions={}
    with torch.inference_mode():
        for name,values in [("A0",base_long),("P2_fixed",theta_long)]: state=initialize_state(long_gh,long_replay,values).state; open_predictions[name]=predict_from_state(state,values,long_future).glucose_mg_dl.numpy()
        for family in FAMILIES:
            result,_,count=simulate_time_varying(optimize,long_gh,long_replay,long_future,theta_long,pd.to_datetime(selected.origin),profile_rows(selected,profiles[family],"si_profile"),profile_rows(selected,profiles[family],"egp_profile")); open_predictions[family]=result.numpy(); saturations[family]+=count
        offsets=pd.to_datetime([pd.Timestamp(row.origin)+pd.Timedelta(minutes=deterministic_offset_minutes(row.dataset,row.patient_id,row.origin)) for row in selected.itertuples()]); result,_,count=simulate_time_varying(optimize,long_gh,long_replay,long_future,theta_long,offsets,profile_rows(selected,profiles[selected_family],"si_profile"),profile_rows(selected,profiles[selected_family],"egp_profile")); open_predictions["V4"]=result.numpy(); saturations["V4"]+=count
    open_aggregate,open_patient=[],[]
    for model_name,prediction in open_predictions.items(): aggregate,patient=add_open(model_name,prediction,long_target,selected); open_aggregate.append(aggregate); open_patient.append(patient)
    open_metrics=pd.concat(open_aggregate,ignore_index=True); patient_open=pd.concat(open_patient,ignore_index=True)
    duration,patient_duration=duration_tables(predictions,target,histories,records); conditions=condition_table(predictions,target,records,groups)

    statistics=[]; outcomes=[]; tolerance=.001
    for scenario in ["known_future_inputs","deployment_no_new_events"]:
        for minutes in HORIZONS: outcomes.append((f"{scenario}_mae_{minutes}m",patient_forecasting[(patient_forecasting.scenario==scenario)&(patient_forecasting.scope=="endpoint")&(patient_forecasting.horizon_minutes==minutes)]))
    for hours in OPEN_HOURS: outcomes.append((f"open_loop_trajectory_mae_{hours}h",patient_open[(patient_open.scope=="trajectory")&(patient_open.horizon_hours==hours)]))
    for candidate in ["V1","V2","V3","V4"]:
        reference="P2_fixed" if candidate!="V4" else selected_family
        for outcome,source in outcomes:
            left=source[source.model==candidate].set_index("patient_id").mae_mg_dl; right=source[source.model==reference].set_index("patient_id").mae_mg_dl; delta=(left-right).dropna(); ci=bootstrap(delta)
            statistics.append({"outcome":outcome,"candidate":candidate,"reference":reference,"difference_candidate_minus_reference":delta.mean(),"patients_improved":int((delta < -tolerance).sum()),"patients_unchanged":int((delta.abs()<=tolerance).sum()),"patients_worsened":int((delta>tolerance).sum()),"patients":len(delta),"bootstrap_95_ci_low":ci[0],"bootstrap_95_ci_high":ci[1]})
    statistics=pd.DataFrame(statistics)
    drift_rows=[]
    for model_name,prediction in open_predictions.items():
        for i,row in selected.iterrows():
            timestamps=pd.date_range(pd.Timestamp(row.origin)+pd.Timedelta(minutes=5),periods=576,freq="5min"); error=prediction[i]-long_target[i]
            for block in range(4): mask=(timestamps.hour//6)==block; drift_rows.append({"model":model_name,"patient_id":row.patient_id,"episode":i,"block":block,"mae_mg_dl":np.abs(error[mask]).mean(),"bias_mg_dl":error[mask].mean()})
    drift=pd.DataFrame(drift_rows)
    for name,output in [("forecasting_metrics.csv",forecasting),("patient_forecasting_metrics.csv",patient_forecasting),("classification_metrics.csv",classification),("patient_classification_metrics.csv",patient_classification),("open_loop_metrics.csv",open_metrics),("patient_open_loop_metrics.csv",patient_open),("duration_event_metrics.csv",duration),("patient_duration_event_metrics.csv",patient_duration),("condition_metrics.csv",conditions),("statistical_comparison.csv",statistics),("time_block_drift.csv",drift)]: output.to_csv(RESULTS/name,index=False)
    pd.DataFrame([{"model":name,"physiological_bound_saturation":saturations.get(name,0),"finite":bool(np.isfinite(predictions[name]["known"]).all() and np.isfinite(open_predictions[name]).all())} for name in MODELS]).to_csv(RESULTS/"numerical_stability.csv",index=False)

    primary=[]
    for patient in sorted(records.patient_id.unique()):
        row={"patient_id":patient}
        for name in MODELS:
            row[f"{name}_deployment_120"]=patient_forecasting[(patient_forecasting.model==name)&(patient_forecasting.patient_id==patient)&(patient_forecasting.scenario=="deployment_no_new_events")&(patient_forecasting.scope=="endpoint")&(patient_forecasting.horizon_minutes==120)].mae_mg_dl.iloc[0]; row[f"{name}_open_24"]=patient_open[(patient_open.model==name)&(patient_open.patient_id==patient)&(patient_open.scope=="trajectory")&(patient_open.horizon_hours==24)].mae_mg_dl.iloc[0]; row[f"{name}_open_48"]=patient_open[(patient_open.model==name)&(patient_open.patient_id==patient)&(patient_open.scope=="trajectory")&(patient_open.horizon_hours==48)].mae_mg_dl.iloc[0]
        for metric in ["deployment_120","open_24","open_48"]: row[f"{selected_family}_minus_P2_{metric}"]=row[f"{selected_family}_{metric}"]-row[f"P2_fixed_{metric}"]
        primary.append(row)
    pd.DataFrame(primary).to_csv(RESULTS/"per_patient_primary.csv",index=False)
    def macro(table,name,**filters):
        part=table[table.model==name]
        for key,value in filters.items(): part=part[part[key]==value]
        return float(part[part.aggregation=="patient_macro"].iloc[0].mae_mg_dl)
    references={"known_120":macro(forecasting,"P2_fixed",scenario="known_future_inputs",scope="endpoint",horizon_minutes=120),"deployment_120":macro(forecasting,"P2_fixed",scenario="deployment_no_new_events",scope="endpoint",horizon_minutes=120),"open_24":macro(open_metrics,"P2_fixed",scope="trajectory",horizon_hours=24),"open_48":macro(open_metrics,"P2_fixed",scope="trajectory",horizon_hours=48)}; expected={"known_120":23.945,"deployment_120":31.009,"open_24":39.954,"open_48":43.309}; write_json(RESULTS/"reference_reproduction.json",{k:{"observed":references[k],"expected_rounded":expected[k],"absolute_difference":abs(references[k]-expected[k])} for k in expected})
    candidate=selected_family
    def fm(name,h): return macro(forecasting,name,scenario="deployment_no_new_events",scope="endpoint",horizon_minutes=h)
    def om(name,h): return macro(open_metrics,name,scope="trajectory",horizon_hours=h)
    def event(name,metric): return float(classification[(classification.model==name)&(classification.scenario=="deployment_no_new_events")&(classification.horizon_minutes==120)&(classification.event=="hypoglycemia")&(classification.aggregation=="pooled")][metric].iloc[0])
    def alerts(name): return float(duration[(duration.model==name)&(duration.scenario=="deployment")&(duration.aggregation=="pooled")].false_alerts_per_patient_day.iloc[0])
    acceptance={"deployment_120_improvement_at_least_0_5":fm("P2_fixed",120)-fm(candidate,120)>=.5,"open_24_improvement_at_least_1":om("P2_fixed",24)-om(candidate,24)>=1,"open_48_improvement_at_least_1":om("P2_fixed",48)-om(candidate,48)>=1,"short_horizon_deterioration_below_0_5":all(fm(candidate,h)-fm("P2_fixed",h)<.5 for h in [30,60]),"hypoglycemia_precision_deterioration_below_0_05":event(candidate,"precision")-event("P2_fixed","precision")>-.05,"hypoglycemia_f1_deterioration_below_0_05":event(candidate,"f1")-event("P2_fixed","f1")>-.05,"false_alert_increase_below_0_25":alerts(candidate)-alerts("P2_fixed")<.25,"aligned_outperforms_randomized_deployment_120":fm(candidate,120)<fm("V4",120),"aligned_outperforms_randomized_open_24":om(candidate,24)<om("V4",24),"aligned_outperforms_randomized_open_48":om(candidate,48)<om("V4",48),"zero_numerical_failures":all(np.isfinite(x).all() for x in open_predictions.values())}; acceptance={k:bool(v) for k,v in acceptance.items()}; acceptance["all_acceptance_criteria_pass"]=all(acceptance.values()); write_json(RESULTS/"acceptance_criteria.json",acceptance)
    write_json(RESULTS/"evaluation_counts.json",{"development_patients":17,"development_origins":136,"validation_patients":6,"forecast_origins":288,"open_loop_episodes":42,"test_rows_loaded":False,"future_cgm_updates":False,"checkpoint_sha256":sha256(PREDICTION/"baseline/model.pt"),"compatibility":compatibility})
    np.savez_compressed(CACHE/"predictions.npz",actual=target,long_actual=long_target,**{f"{model_name}__{scenario}":value for model_name,prediction in predictions.items() for scenario,value in prediction.items()},**{f"{name}__open":value for name,value in open_predictions.items()})
    print("phase7 complete",selected_family,selected_config["name"],acceptance,flush=True)

if __name__=="__main__": main()
