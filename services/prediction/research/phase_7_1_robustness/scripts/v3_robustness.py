#!/usr/bin/env python3
"""V3-specific random-clock and second-period robustness checks."""
from __future__ import annotations
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import torch

HERE=Path(__file__).resolve(); ROOT=HERE.parents[1]; PREDICTION=HERE.parents[3]; PHASE5=ROOT.parent/"phase_5_calibration"; PHASE7=ROOT.parent/"phase_7_time_varying"
RESULTS=ROOT/"results"
for p in [PREDICTION,PHASE5/"scripts",PHASE7/"scripts",HERE.parent]: sys.path.insert(0,str(p))
import optimize  # noqa: E402
from common import apply_correction,build_model,frozen_theta,historical_episodes,load_contract,patient_groups  # noqa: E402
from profiles import calibrate_profile  # noqa: E402
from run_phase7 import corrected_rows,matched_development,profile_rows  # noqa: E402
from run_robustness import development_long,offset,patient_metrics,score_table  # noqa: E402
from temporal import simulate_time_varying  # noqa: E402

def main():
    loaded,frame,_=load_contract(); model=build_model(loaded).eval(); groups=patient_groups(frame); dataset,records=matched_development(frame,groups); histories,future,target=dataset.tensors; actual=target.numpy(); cutoffs={p:pd.Timestamp(x) for p,x in records.groupby("patient_id").origin.min().items()}; p2=torch.load(PHASE7/"cache/development_p2.pt",weights_only=False); theta=corrected_rows(frozen_theta(model,histories),records,p2); long_records,long_h,long_gh,long_replay,long_future,long_actual=development_long(frame,groups,cutoffs); theta_long=corrected_rows(frozen_theta(model,long_h),long_records,p2)
    cache=np.load(ROOT/"cache/development_selected_predictions.npz"); p2_metrics=patient_metrics({"known":cache["p2_known"],"deployment":cache["p2_deployment"]},actual,records,cache["p2_open"],long_actual,long_records)
    profiles=torch.load(ROOT/"cache/profiles_V3_R2.pt",weights_only=False); dep=future.clone(); dep[:,1:,1:]=0
    with torch.inference_mode():
        aligned_known,_,_=simulate_time_varying(optimize,histories[:,-73:,0],histories[:,-73:-1,1:],future,theta,pd.to_datetime(records.origin),profile_rows(records,profiles,"si_profile"),profile_rows(records,profiles,"egp_profile")); aligned_dep,_,_=simulate_time_varying(optimize,histories[:,-73:,0],histories[:,-73:-1,1:],dep,theta,pd.to_datetime(records.origin),profile_rows(records,profiles,"si_profile"),profile_rows(records,profiles,"egp_profile")); aligned_open,_,_=simulate_time_varying(optimize,long_gh,long_replay,long_future,theta_long,pd.to_datetime(long_records.origin),profile_rows(long_records,profiles,"si_profile"),profile_rows(long_records,profiles,"egp_profile"))
    aligned_metrics=patient_metrics({"known":aligned_known.numpy(),"deployment":aligned_dep.numpy()},actual,records,aligned_open.numpy(),long_actual,long_records); aligned_score=score_table(aligned_metrics,p2_metrics).weighted_score.mean(); random_rows=[]
    for replicate in range(5):
        fo=pd.to_datetime([pd.Timestamp(row.origin)+pd.Timedelta(minutes=offset(f"{row.dataset}|{row.patient_id}|{row.origin}",replicate)) for row in records.itertuples()]); oo=pd.to_datetime([pd.Timestamp(row.origin)+pd.Timedelta(minutes=offset(f"{row.dataset}|{row.patient_id}|{row.origin}",replicate)) for row in long_records.itertuples()])
        with torch.inference_mode():
            known,_,_=simulate_time_varying(optimize,histories[:,-73:,0],histories[:,-73:-1,1:],future,theta,fo,profile_rows(records,profiles,"si_profile"),profile_rows(records,profiles,"egp_profile")); deployment,_,_=simulate_time_varying(optimize,histories[:,-73:,0],histories[:,-73:-1,1:],dep,theta,fo,profile_rows(records,profiles,"si_profile"),profile_rows(records,profiles,"egp_profile")); opened,_,_=simulate_time_varying(optimize,long_gh,long_replay,long_future,theta_long,oo,profile_rows(long_records,profiles,"si_profile"),profile_rows(long_records,profiles,"egp_profile"))
        metrics=patient_metrics({"known":known.numpy(),"deployment":deployment.numpy()},actual,records,opened.numpy(),long_actual,long_records); random_score=score_table(metrics,p2_metrics).weighted_score.mean(); random_rows.append({"family":"V3","replicate":replicate,"aligned_score":aligned_score,"randomized_score":random_score,"aligned_minus_randomized":aligned_score-random_score})
    pd.DataFrame(random_rows).to_csv(RESULTS/"development_v3_randomized_clock_controls.csv",index=False)
    config=next(x for x in __import__("json").loads((PHASE7/"experiment_config.json").read_text())["screen_configurations"] if x["name"]=="R2"); rows=[]
    for patient in sorted(records.patient_id.unique()):
        group_key=next(key for key in groups if key[1]==patient); group=groups[group_key]; second=cutoffs[patient]+pd.Timedelta(days=7); built=historical_episodes(group,second,7,24,12)
        if built is None: continue
        (h,gh,replay,fu,ta),idx=built; th=apply_correction(frozen_theta(model,h),"P2",torch.tensor(p2[patient]["delta"],dtype=torch.float32)); result=calibrate_profile(optimize,"V3",th,gh,replay,fu,ta,pd.to_datetime(group.timestamp.iloc[idx].to_numpy()),unity_lambda=config["unity_lambda"],smoothness_lambda=config["smoothness_lambda"],learning_rate=config["learning_rate"],max_updates=config["max_updates"])
        for kind in ["si_profile","egp_profile"]:
            first=np.asarray(profiles[patient][kind]); second_values=np.asarray(result[kind]); rows.append({"patient_id":patient,"profile":kind,"mean_absolute_change":np.abs(second_values-first).mean(),"maximum_absolute_change":np.abs(second_values-first).max(),"correlation":np.corrcoef(first,second_values)[0,1] if np.std(first)>0 and np.std(second_values)>0 else np.nan,"first_bound_saturation":profiles[patient]["bound_saturation"],"second_bound_saturation":result["bound_saturation"]})
    pd.DataFrame(rows).to_csv(RESULTS/"v3_profile_period_stability.csv",index=False); print(pd.DataFrame(random_rows).to_string(index=False))
if __name__=="__main__": main()
