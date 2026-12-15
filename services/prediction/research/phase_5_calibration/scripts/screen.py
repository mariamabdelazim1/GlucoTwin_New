#!/usr/bin/env python3
from common import *

def evaluate_config(model,groups,dataset,records,indexes,kind,days,lambda_c,frequency,max_per_patient=24,calibration_steps=24,max_iterations=6,max_episodes=8):
    selected=[]
    for patient,group_indexes in records.iloc[indexes].groupby("patient_id").groups.items():
        candidates=records.loc[list(group_indexes)].sort_values("origin"); dataset_name=candidates.dataset.iloc[0]; start=pd.to_datetime(groups[(dataset_name,patient)].timestamp.iloc[0]); candidates=candidates[pd.to_datetime(candidates.origin)>=start+pd.Timedelta(days=days+1,hours=2)]
        if len(candidates)>max_per_patient: candidates=candidates.iloc[np.linspace(0,len(candidates)-1,max_per_patient,dtype=int)]
        selected+=candidates.index.tolist()
    calibration_cache={}; rows=[]; logs=[]
    for index in sorted(selected,key=lambda i:(records.loc[i,"patient_id"],records.loc[i,"origin"])):
        record=records.loc[index]; patient=record.patient_id; group=groups[(record.dataset,patient)]; origin=pd.Timestamp(record.origin); key=(patient,"initial") if frequency=="frozen" else (patient,origin.floor("D"))
        if key not in calibration_cache:
            result=calibrate(model,group,origin,kind,days,lambda_c,steps=calibration_steps,max_iterations=max_iterations,max_episodes=max_episodes); calibration_cache[key]=result; logs.append({"model":kind,"days":days,"lambda_c":lambda_c,"frequency":frequency,"patient_id":patient,"calibration_time":origin,"calibration_steps":calibration_steps,**{k:v for k,v in result.items() if k not in ("history","median","delta")},"delta":json.dumps(np.asarray(result.get("delta",[])).tolist())})
        history,future,target=[x[index:index+1] for x in dataset.tensors]; base=frozen_theta(model,history); theta=corrected_theta(base,kind,calibration_cache[key]); deployment=future.clone(); deployment[:,1:,1:]=0
        with torch.inference_mode(): prediction=optimize.simulate(history,deployment,theta,70.,5)
        rows.append({"model":kind,"days":days,"lambda_c":lambda_c,"frequency":frequency,"patient_id":patient,"origin":origin,"error_120":float(prediction[0,23]-target[0,23]),"absolute_error_120":float(abs(prediction[0,23]-target[0,23])),"success":calibration_cache[key]["success"]})
    table=pd.DataFrame(rows); return {"model":kind,"days":days,"lambda_c":lambda_c,"frequency":frequency,"origins":len(table),"patients":table.patient_id.nunique(),"mae_120":table.absolute_error_120.mean(),"bias_120":table.error_120.mean(),"patients_improved_placeholder":0,"failure_rate":1-table.success.mean(),"calibration_runtime_seconds":sum(x["runtime_seconds"] for x in logs)},table,pd.DataFrame(logs)

def main():
    loaded,frame,_=load_contract(); model=build_model(loaded).eval(); [p.requires_grad_(False) for p in model.parameters()]; dataset,records=build_windows(frame,"development",24,128,42); train_idx,selection_idx,held=inner_split(records); groups=patient_groups(frame); screen=[]; logs=[]
    # Stage 1a: select the history length with the simplest identifiable P1 family.
    for days in [1,3,7,14]:
        summary,_,detail=evaluate_config(model,groups,dataset,records,selection_idx,"P1",days,.1,"frozen",12); screen.append({"stage":"window","parameter":"P1",**summary}); logs.append(detail); pd.DataFrame(screen).to_csv(RESULTS/"development_screen.csv",index=False); print("window P1",days,summary["mae_120"],flush=True)
    window_table=pd.DataFrame(screen); best_window=int(window_table.sort_values("mae_120").iloc[0].days)
    # Stage 1b: compare families/regularization only at the selected history length.
    for kind in ["P1","P2","P3","P4"]:
        for lambda_c in ([.1,1.0] if kind=="P4" else [.01,.1,1.0]):
            summary,_,detail=evaluate_config(model,groups,dataset,records,selection_idx,kind,best_window,lambda_c,"frozen",12); screen.append({"stage":"family_regularization","parameter":kind,**summary}); logs.append(detail); pd.DataFrame(screen).to_csv(RESULTS/"development_screen.csv",index=False); print("family",kind,best_window,lambda_c,summary["mae_120"],flush=True)
    for days in [1,3,7,14]:
        summary,_,detail=evaluate_config(model,groups,dataset,records,selection_idx,"P5",days,0,"frozen",12); screen.append({"stage":"median_window","parameter":"P5",**summary}); logs.append(detail); pd.DataFrame(screen).to_csv(RESULTS/"development_screen.csv",index=False); print("screen P5",days,summary["mae_120"],flush=True)
    stage=pd.DataFrame(screen); selected={}
    for kind in ["P1","P2","P3","P4","P5"]:
        choices=stage[((stage.stage=="family_regularization")&(stage.model==kind))|((stage.stage=="median_window")&(stage.model==kind))].sort_values(["mae_120","days","lambda_c"]); best=choices.iloc[0]; near=choices[choices.mae_120<=best.mae_120+.25].sort_values(["days","lambda_c"]).iloc[0]; selected[kind]={"days":int(near.days),"lambda_c":float(near.lambda_c)}
    frequency_rows=[]
    for kind,config in selected.items():
        for frequency in ["frozen","rolling_24h"]:
            summary,_,detail=evaluate_config(model,groups,dataset,records,selection_idx,kind,config["days"],config["lambda_c"],frequency,4,max_iterations=4,max_episodes=8); frequency_rows.append(summary); logs.append(detail); pd.DataFrame(frequency_rows).to_csv(RESULTS/"frequency_screen.csv",index=False); print("frequency",kind,frequency,summary["mae_120"],flush=True)
    frequency_table=pd.DataFrame(frequency_rows)
    for kind in selected:
        choices=frequency_table[frequency_table.model==kind].sort_values("mae_120"); best=choices.iloc[0]; frozen=choices[choices.frequency=="frozen"].iloc[0]; selected[kind]["frequency"]="frozen" if frozen.mae_120<=best.mae_120+.25 else str(best.frequency)
    long_rows=[]
    config=selected["P1"]
    for steps in [24,72]:
        summary,_,detail=evaluate_config(model,groups,dataset,records,selection_idx,"P1",config["days"],config["lambda_c"],"frozen",8,steps); summary["calibration_horizon_hours"]=steps/12; long_rows.append(summary); logs.append(detail)
    pd.DataFrame(screen).to_csv(RESULTS/"development_screen.csv",index=False); frequency_table.to_csv(RESULTS/"frequency_screen.csv",index=False); pd.DataFrame(long_rows).to_csv(RESULTS/"long_objective_screen.csv",index=False); pd.concat(logs,ignore_index=True).to_csv(RESULTS/"development_calibration_log.csv",index=False)
    locked={"locked_before_validation":True,"selection_patients":held,"selection_source":"patient-disjoint inner development only","configurations":selected,"lambda_p":.001,"optimizer":{"name":"Adam","learning_rate":.05,"max_iterations":30,"gradient_clip":5,"delta_bounds_log_factor":math.log(2),"convergence_relative_tolerance":1e-5,"convergence_patience":5},"calibration_objective_horizons_minutes":[30,60,120],"long_objective_development_subset_hours":[2,4,6],"primary_validation_outcomes":["deployment 120-minute patient-macro MAE","24-hour open-loop trajectory MAE","48-hour open-loop trajectory MAE","hypoglycemia F1","duration-event recall and false alerts"],"thresholds":{"deployment_120_improvement_mg_dl":.5,"open_loop_improvement_mg_dl":1.0,"short_horizon_deterioration_mg_dl":.5,"event_metric_deterioration":.05,"false_alert_increase_per_patient_day":.25,"failure_rate":.05},"test_rows_loaded":False}; write_json(RESULTS/"locked_selection.json",locked); print(json.dumps(locked,indent=2))
if __name__=="__main__": main()
