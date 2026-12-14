#!/usr/bin/env python3
"""Locked validation evaluation for all completed Phase 2 models."""
from __future__ import annotations
from common import *
from bolus_optimization.physiology import initialize_state, predict_from_state

FORECAST_HORIZONS=[30,60,90,120,180,240]
OPEN_HOURS=[2,4,6,12,24,48]

def completed_models(loaded):
    yield "A0",0,native_baseline(loaded),None
    runs=pd.read_csv(RESULTS/"final_runs.csv")
    for row in runs.itertuples():
        payload=torch.load(row.checkpoint,map_location="cpu",weights_only=False)
        model=payload["model"];model.eval();yield row.model,int(row.seed),model,Path(row.checkpoint)

def metric(error):
    absolute=np.abs(error);return {"mae_mg_dl":absolute.mean(),"rmse_mg_dl":np.sqrt(np.mean(error**2)),"bias_mg_dl":error.mean(),
        "median_ae_mg_dl":np.median(absolute),"error_sd_mg_dl":error.std(ddof=1),"max_ae_mg_dl":absolute.max()}

def forecast_arrays(frame):
    return build_windows(frame,"validation",48,256,42,stride=24)

def long_arrays(frame):
    selected=pd.read_csv(PREDICTION/"research/phase_1_sensitivity/results/selected_episodes.csv")
    selected=selected[selected.split=="validation"].copy(); histories=[];glucose_history=[];replay=[];future=[];target=[]
    grouped={(d,p):g.reset_index(drop=True) for (d,p),g in frame.groupby(["dataset","patient_id"])}
    for row in selected.itertuples():
        g=grouped[(row.dataset,row.patient_id)];i=int(row.local_index)
        histories.append(g.loc[i-288:i,list(optimize.FEATURES)].to_numpy(np.float32));glucose_history.append(g.cgm_mg_dl.iloc[i-72:i+1].to_numpy(np.float32))
        replay.append(g.loc[i-72:i-1,["basal_rate_u_per_hour","bolus_u","consumed_carbs_g"]].to_numpy(np.float32))
        future.append(g.loc[i:i+575,["basal_rate_u_per_hour","bolus_u","consumed_carbs_g"]].to_numpy(np.float32));target.append(g.cgm_mg_dl.iloc[i+1:i+577].to_numpy(np.float32))
    return selected.reset_index(drop=True),torch.from_numpy(np.stack(histories)),torch.from_numpy(np.stack(glucose_history)),torch.from_numpy(np.stack(replay)),torch.from_numpy(np.stack(future)),np.stack(target)

def parameter_rows(model_name,seed,model,dataset,records):
    values=[];shared=[];residual=[]
    model.eval()
    with torch.inference_mode():
        for history,_,_ in DataLoader(dataset,batch_size=512):
            if hasattr(model,"forward_with_aux"):theta,aux=model.forward_with_aux(history)
            else:theta=model(history);aux={"shared_log_multiplier":torch.full((len(history),),float("nan")),"residuals":torch.full((len(history),3),float("nan"))}
            values.append(theta.numpy());shared.append(aux["shared_log_multiplier"].numpy());residual.append(aux["residuals"].numpy())
    values=np.concatenate(values);shared=np.concatenate(shared);residual=np.concatenate(residual)
    table=pd.concat((records.reset_index(drop=True),pd.DataFrame(values,columns=PARAMS)),axis=1);table["model"]=model_name;table["seed"]=seed
    table["shared_log_multiplier"]=shared
    for j in range(3):table[f"si_residual_{j+1}"]=residual[:,j]
    return table

def summarize_parameters(table):
    rows=[];stability=[];correlations=[]
    for (model,seed),group in table.groupby(["model","seed"]):
        for j,p in enumerate(PARAMS):
            v=group[p].to_numpy();fraction=(np.log(v)-np.log(LOWER[j]))/(np.log(UPPER[j])-np.log(LOWER[j]));patient_means=group.groupby("patient_id")[p].mean();within=group.groupby("patient_id")[p].std(ddof=0)
            rows.append({"model":model,"seed":seed,"parameter":p,"minimum":v.min(),"maximum":v.max(),"mean":v.mean(),"median":np.median(v),"sd":v.std(ddof=1),"iqr":np.subtract(*np.percentile(v,[75,25])),"near_lower_percent":100*np.mean(fraction<=.01),"near_upper_percent":100*np.mean(fraction>=.99),"within_patient_sd_mean":within.mean(),"between_patient_sd":patient_means.std(ddof=1),"within_to_between_ratio":within.mean()/max(patient_means.std(ddof=1),1e-12)})
            adjacent=group.sort_values(["patient_id","origin"]).groupby("patient_id")[p].apply(lambda x:np.abs(np.diff(np.log(x))).mean()).mean()
            stability.append({"model":model,"seed":seed,"parameter":p,"mean_absolute_adjacent_log_change":adjacent,"within_patient_sd_mean":within.mean(),"between_patient_sd":patient_means.std(ddof=1)})
        centered=group.copy();centered[PARAMS]=group[PARAMS]-group.groupby("patient_id")[PARAMS].transform("mean")
        for scope,source in [("pooled",group),("patient_centered",centered)]:
            for method in ["pearson","spearman"]:
                matrix=source[PARAMS].corr(method=method)
                for a in PARAMS:
                    for b in PARAMS:correlations.append({"model":model,"seed":seed,"scope":scope,"method":method,"parameter_1":a,"parameter_2":b,"correlation":matrix.loc[a,b]})
    return pd.DataFrame(rows),pd.DataFrame(stability),pd.DataFrame(correlations)

def main():
    loaded,frame,_=load_contract(); forecast_ds,forecast_records=forecast_arrays(frame); selected,histories,gh,replay,future,long_target=long_arrays(frame)
    forecast_rows=[];patient_forecast=[];open_rows=[];patient_open=[];range_rows=[];parameter_tables=[];prediction_cache={}
    for model_name,seed,model,path in completed_models(loaded):
        model.eval(); parameter_tables.append(parameter_rows(model_name,seed,model,forecast_ds,forecast_records))
        pred_known=[];pred_deployment=[];observed=[]
        with torch.inference_mode():
            for history,inputs,target in DataLoader(forecast_ds,batch_size=256):
                theta=model(history);deployment=inputs.clone();deployment[:,1:,1:]=0
                pred_known.append(optimize.simulate(history,inputs,theta,70.,5).numpy());pred_deployment.append(optimize.simulate(history,deployment,theta,70.,5).numpy());observed.append(target.numpy())
        known=np.concatenate(pred_known);deploy=np.concatenate(pred_deployment);actual=np.concatenate(observed)
        prediction_cache[(model_name,seed,"forecast")]=(known,deploy,actual)
        starting_cgm=forecast_ds.tensors[0][:,-1,0].numpy()
        for scenario,prediction in [("known_future_inputs",known),("deployment_no_new_events",deploy)]:
            for minutes in FORECAST_HORIZONS:
                step=minutes//5; error=prediction[:,step-1]-actual[:,step-1]
                forecast_rows.append({"model":model_name,"seed":seed,"scenario":scenario,"scope":"endpoint","horizon_minutes":minutes,"patients":6,"forecast_origins":len(actual),"observations":len(error),"invalid_rate":1-np.isfinite(error).mean(),**metric(error)})
                for patient,indexes in forecast_records.groupby("patient_id").groups.items():patient_forecast.append({"model":model_name,"seed":seed,"scenario":scenario,"scope":"endpoint","horizon_minutes":minutes,"patient_id":patient,"forecast_origins":len(indexes),**metric(error[np.asarray(list(indexes))])})
                target=actual[:,step-1];labels=np.select([target<54,target<70,target<=180,target<=250],["severe_low","low","normal","high"],default="severe_high")
                for label in ["severe_low","low","normal","high","severe_high"]:
                    mask=labels==label
                    if mask.any():range_rows.append({"model":model_name,"seed":seed,"scenario":scenario,"horizon_minutes":minutes,"stratum":"target_"+label,"observations":mask.sum(),**metric(error[mask])})
                start_labels=np.select([starting_cgm<54,starting_cgm<70,starting_cgm<=180,starting_cgm<=250],["severe_low","low","normal","high"],default="severe_high")
                for label in ["severe_low","low","normal","high","severe_high"]:
                    mask=start_labels==label
                    if mask.any():range_rows.append({"model":model_name,"seed":seed,"scenario":scenario,"horizon_minutes":minutes,"stratum":"origin_"+label,"observations":mask.sum(),**metric(error[mask])})
                for event,truth,called in [("hypoglycemia",target<70,prediction[:,step-1]<70),("hyperglycemia",target>180,prediction[:,step-1]>180)]:
                    tp=(truth&called).sum();tn=(~truth&~called).sum();fp=(~truth&called).sum();fn=(truth&~called).sum();safe=lambda n,d:n/d if d else np.nan;precision=safe(tp,tp+fp);recall=safe(tp,tp+fn)
                    range_rows.append({"model":model_name,"seed":seed,"scenario":scenario,"horizon_minutes":minutes,"stratum":event,"observations":len(truth),"precision":precision,"recall":recall,"specificity":safe(tn,tn+fp),"f1":safe(2*precision*recall,precision+recall),"false_positive_rate":safe(fp,fp+tn),"false_negative_rate":safe(fn,fn+tp),"true_positive":tp,"false_negative":fn})
        with torch.inference_mode():
            theta=model(histories);state=initialize_state(gh,replay,theta,70.,5);result=predict_from_state(state.state,theta,future,70.,5);long_prediction=result.glucose_mg_dl.numpy()
        prediction_cache[(model_name,seed,"open")]=long_prediction
        for hours in OPEN_HOURS:
            steps=hours*12;endpoint=long_prediction[:,steps-1]-long_target[:,steps-1];trajectory=(long_prediction[:,:steps]-long_target[:,:steps]).reshape(-1)
            for scope,error in [("endpoint",endpoint),("trajectory",trajectory)]:
                open_rows.append({"model":model_name,"seed":seed,"scope":scope,"horizon_hours":hours,"patients":6,"episodes":len(selected),"observations":len(error),"invalid_rate":1-np.isfinite(error).mean(),**metric(error)})
            for patient,indexes in selected.groupby("patient_id").groups.items():
                idx=np.asarray(list(indexes));err=(long_prediction[idx,:steps]-long_target[idx,:steps]).reshape(-1);patient_open.append({"model":model_name,"seed":seed,"scope":"trajectory","horizon_hours":hours,"patient_id":patient,"episodes":len(idx),**metric(err)})
        print("evaluated",model_name,seed,flush=True)
    parameters=pd.concat(parameter_tables,ignore_index=True);stats,stability,corr=summarize_parameters(parameters)
    pd.DataFrame(forecast_rows).to_csv(RESULTS/"forecasting_metrics.csv",index=False);pd.DataFrame(patient_forecast).to_csv(RESULTS/"patient_forecasting_metrics.csv",index=False)
    pd.DataFrame(open_rows).to_csv(RESULTS/"open_loop_metrics.csv",index=False);pd.DataFrame(patient_open).to_csv(RESULTS/"patient_open_loop_metrics.csv",index=False)
    pd.DataFrame(range_rows).to_csv(RESULTS/"glucose_range_metrics.csv",index=False);stats.to_csv(RESULTS/"parameter_distributions.csv",index=False);stability.to_csv(RESULTS/"parameter_stability.csv",index=False);corr.to_csv(RESULTS/"parameter_correlations.csv",index=False)
    shared_rows=parameters[["model","seed","patient_id","origin","shared_log_multiplier","si_residual_1","si_residual_2","si_residual_3"]]
    shared_rows.to_parquet(CACHE/"shared_si_rows.parquet",index=False)
    shared_summary=[]
    for (model,seed),group in shared_rows.groupby(["model","seed"]):
        shared_var=group.shared_log_multiplier.var(ddof=1);residual_var=sum(group[f"si_residual_{j}"].var(ddof=1) for j in range(1,4));denominator=3*shared_var+residual_var
        shared_summary.append({"model":model,"seed":seed,"observations":len(group),"shared_log_multiplier_mean":group.shared_log_multiplier.mean(),"shared_log_multiplier_sd":group.shared_log_multiplier.std(ddof=1),"mean_residual_rms":np.sqrt(np.nanmean(group[[f"si_residual_{j}" for j in range(1,4)]].to_numpy()**2)),"shared_variation_fraction":3*shared_var/denominator if denominator>0 else np.nan,"output_saturation_percent":0.0})
    pd.DataFrame(shared_summary).to_csv(RESULTS/"shared_si_analysis.csv",index=False)
    np.savez_compressed(CACHE/"validation_predictions.npz",**{f"{k[0]}__{k[1]}__{k[2]}":v for k,v in prediction_cache.items()})
    write_json(RESULTS/"evaluation_counts.json",{"validation_patients":6,"forecast_origins":len(forecast_records),"forecast_origins_per_patient":forecast_records.patient_id.value_counts().to_dict(),"open_loop_episodes":len(selected),"open_loop_per_patient":selected.patient_id.value_counts().to_dict(),"test_patients_loaded":0})
if __name__=="__main__":main()
