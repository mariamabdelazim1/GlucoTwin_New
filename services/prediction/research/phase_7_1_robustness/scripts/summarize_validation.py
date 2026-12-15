#!/usr/bin/env python3
"""Summarize previously exposed validation and matched clock controls."""
from __future__ import annotations
import json,sys
from pathlib import Path
import numpy as np
import pandas as pd
import torch

HERE=Path(__file__).resolve(); ROOT=HERE.parents[1]; PREDICTION=HERE.parents[3]; PHASE5=ROOT.parent/"phase_5_calibration"; PHASE51=ROOT.parent/"phase_5_1_confirmation"; PHASE7=ROOT.parent/"phase_7_time_varying"
RESULTS=ROOT/"results"
for p in [PREDICTION,PHASE5/"scripts",PHASE7/"scripts",HERE.parent]: sys.path.insert(0,str(p))
import optimize  # noqa: E402
from common import build_model,frozen_theta,load_contract,long_arrays,patient_groups  # noqa: E402
from evaluate import matched_validation  # noqa: E402
from run_phase7 import corrected_rows,matched_development,profile_rows  # noqa: E402
from run_confirmation import forecast_tables  # noqa: E402
from temporal import simulate_time_varying  # noqa: E402
from run_robustness import offset,patient_metrics,score_table  # noqa: E402

def main():
    models=["P2_fixed","V1","V2","V3"]
    for filename in ["forecasting_metrics.csv","patient_forecasting_metrics.csv","classification_metrics.csv","patient_classification_metrics.csv","open_loop_metrics.csv","patient_open_loop_metrics.csv","duration_event_metrics.csv","patient_duration_event_metrics.csv","per_patient_primary.csv","statistical_comparison.csv"]:
        table=pd.read_csv(PHASE7/"results"/filename)
        if "model" in table: table=table[table.model.isin(models)]
        if filename=="statistical_comparison.csv": table=table[table.candidate.isin(["V1","V2","V3"])]
        table.to_csv(RESULTS/("validation_"+filename),index=False)

    loaded,frame,_=load_contract(); model=build_model(loaded).eval(); groups=patient_groups(frame); dataset,records,_=matched_validation(frame); histories,future,target_tensor=dataset.tensors; actual=target_tensor.numpy()
    p2_table=pd.read_csv(PHASE51/"results/calibration_confirmation.csv").set_index("patient_id"); p2={patient:{"delta":p2_table.loc[patient,["delta_tmax_i","delta_tmax_g","delta_egp0"]].to_numpy(np.float32)} for patient in records.patient_id.unique()}; theta=corrected_rows(frozen_theta(model,histories),records,p2)
    selected,long_h,long_gh,long_replay,long_future,long_actual=long_arrays(frame); keep=[]
    for i,row in selected.iterrows():
        if pd.Timestamp(row.origin)>=pd.Timestamp(groups[(row.dataset,row.patient_id)].timestamp.iloc[0])+pd.Timedelta(days=8,hours=2): keep.append(i)
    selected=selected.iloc[keep].reset_index(drop=True); long_h=long_h[keep]; long_gh=long_gh[keep]; long_replay=long_replay[keep]; long_future=long_future[keep]; long_actual=long_actual[keep]; theta_long=corrected_rows(frozen_theta(model,long_h),selected,p2)
    cache=np.load(PHASE7/"cache/predictions.npz"); p2_metrics=patient_metrics({"known":cache["P2_fixed__known"],"deployment":cache["P2_fixed__deployment"]},actual,records,cache["P2_fixed__open"],long_actual,selected)
    profiles_table=pd.read_csv(PHASE7/"results/learned_profiles.csv"); random_rows=[]
    for family in ["V2","V3"]:
        profiles={}
        for patient,row in profiles_table[profiles_table.model==family].set_index("patient_id").iterrows(): profiles[patient]={"si_profile":row[[f"si_{i}" for i in range(4)]].to_numpy(np.float32),"egp_profile":row[[f"egp_{i}" for i in range(4)]].to_numpy(np.float32)}
        aligned=patient_metrics({"known":cache[f"{family}__known"],"deployment":cache[f"{family}__deployment"]},actual,records,cache[f"{family}__open"],long_actual,selected); aligned_score=score_table(aligned,p2_metrics).weighted_score.mean()
        dep=future.clone(); dep[:,1:,1:]=0
        for replicate in range(5):
            fo=pd.to_datetime([pd.Timestamp(row.origin)+pd.Timedelta(minutes=offset(f"{row.dataset}|{row.patient_id}|{row.origin}",replicate)) for row in records.itertuples()]); oo=pd.to_datetime([pd.Timestamp(row.origin)+pd.Timedelta(minutes=offset(f"{row.dataset}|{row.patient_id}|{row.origin}",replicate)) for row in selected.itertuples()])
            with torch.inference_mode():
                si=profile_rows(records,profiles,"si_profile"); egp=profile_rows(records,profiles,"egp_profile"); known,_,_=simulate_time_varying(optimize,histories[:,-73:,0],histories[:,-73:-1,1:],future,theta,fo,si,egp); deployment,_,_=simulate_time_varying(optimize,histories[:,-73:,0],histories[:,-73:-1,1:],dep,theta,fo,si,egp); opened,_,_=simulate_time_varying(optimize,long_gh,long_replay,long_future,theta_long,oo,profile_rows(selected,profiles,"si_profile"),profile_rows(selected,profiles,"egp_profile"))
            metrics=patient_metrics({"known":known.numpy(),"deployment":deployment.numpy()},actual,records,opened.numpy(),long_actual,selected); random_score=score_table(metrics,p2_metrics).weighted_score.mean(); random_rows.append({"family":family,"replicate":replicate,"aligned_score":aligned_score,"randomized_score":random_score,"aligned_minus_randomized":aligned_score-random_score})
    pd.DataFrame(random_rows).to_csv(RESULTS/"validation_randomized_clock_controls.csv",index=False)

    patient_class=pd.read_csv(RESULTS/"validation_patient_classification_metrics.csv"); hypo=patient_class[(patient_class.scenario=="deployment_no_new_events")&(patient_class.horizon_minutes==120)&(patient_class.event=="hypoglycemia")&patient_class.model.isin(["P2_fixed","V3"])].copy(); hypo.to_csv(RESULTS/"validation_v3_hypoglycemia_by_patient.csv",index=False)
    # Development V3/R2 event check, especially whether gains extend beyond child#003.
    dev_dataset,dev_records=matched_development(frame,groups); dev_h,dev_future,dev_target=dev_dataset.tensors; dev_p2=torch.load(PHASE7/"cache/development_p2.pt",weights_only=False); dev_theta=corrected_rows(frozen_theta(model,dev_h),dev_records,dev_p2); dev_profiles=torch.load(ROOT/"cache/profiles_V3_R2.pt",weights_only=False); dev_dep=dev_future.clone(); dev_dep[:,1:,1:]=0
    with torch.inference_mode():
        p2_known=optimize.simulate(dev_h,dev_future,dev_theta).numpy(); p2_dep=optimize.simulate(dev_h,dev_dep,dev_theta).numpy(); v3_known,_,_=simulate_time_varying(optimize,dev_h[:,-73:,0],dev_h[:,-73:-1,1:],dev_future,dev_theta,pd.to_datetime(dev_records.origin),profile_rows(dev_records,dev_profiles,"si_profile"),profile_rows(dev_records,dev_profiles,"egp_profile")); v3_dep,_,_=simulate_time_varying(optimize,dev_h[:,-73:,0],dev_h[:,-73:-1,1:],dev_dep,dev_theta,pd.to_datetime(dev_records.origin),profile_rows(dev_records,dev_profiles,"si_profile"),profile_rows(dev_records,dev_profiles,"egp_profile"))
    dev_tables=[]
    for name,prediction in [("P2_fixed",{"known":p2_known,"deployment":p2_dep}),("V3",{"known":v3_known.numpy(),"deployment":v3_dep.numpy()})]:
        tables=list(forecast_tables(prediction,dev_target.numpy(),dev_records)); tables[2].loc[:,"model"]=name; tables[3].loc[:,"model"]=name; dev_tables.append(tables)
    pd.concat([x[2] for x in dev_tables],ignore_index=True).to_csv(RESULTS/"development_v3_classification_metrics.csv",index=False); dev_patient=pd.concat([x[3] for x in dev_tables],ignore_index=True); dev_patient[(dev_patient.scenario=="deployment_no_new_events")&(dev_patient.horizon_minutes==120)&(dev_patient.event=="hypoglycemia")].to_csv(RESULTS/"development_v3_hypoglycemia_by_patient.csv",index=False)
    from run_phase7 import condition_table
    condition_table({"P2_fixed":{"known":p2_known,"deployment":p2_dep},"V3":{"known":v3_known.numpy(),"deployment":v3_dep.numpy()}},dev_target.numpy(),dev_records,groups).to_csv(RESULTS/"development_v3_condition_metrics.csv",index=False)
    write={"validation_previously_exposed":True,"independent_confirmation":False,"forecast_origins":288,"open_loop_episodes":42,"patients":6,"test_rows_loaded":False,"future_cgm_updates":False}; (RESULTS/"validation_scope.json").write_text(json.dumps(write,indent=2)+"\n")
    print(pd.DataFrame(random_rows).to_string(index=False))
if __name__=="__main__": main()
