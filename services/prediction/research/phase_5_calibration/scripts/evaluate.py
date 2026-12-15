#!/usr/bin/env python3
from common import *
HORIZONS=[5,30,60,120,240]; OPEN_HOURS=[2,4,6,12,24,48]
def error_metrics(error):
    error=np.asarray(error); return {"mae_mg_dl":np.abs(error).mean(),"rmse_mg_dl":np.sqrt(np.mean(error**2)),"bias_mg_dl":error.mean(),"median_ae_mg_dl":np.median(np.abs(error)),"p90_ae_mg_dl":np.percentile(np.abs(error),90),"valid_observations":np.isfinite(error).sum(),"invalid_rate":1-np.isfinite(error).mean()}
def confusion(truth,called):
    truth=np.asarray(truth,bool); called=np.asarray(called,bool); tp=int((truth&called).sum()); tn=int((~truth&~called).sum()); fp=int((~truth&called).sum()); fn=int((truth&~called).sum()); positives=tp+fn; called_positive=tp+fp; denominator=2*tp+fp+fn
    return {"precision":tp/called_positive if called_positive else (0. if positives else np.nan),"recall":tp/positives if positives else np.nan,"specificity":tn/(tn+fp) if tn+fp else np.nan,"f1":2*tp/denominator if denominator else (0. if positives else np.nan),"true_positive":tp,"true_negative":tn,"false_positive":fp,"false_negative":fn,"positive_observations":positives}
def matched_validation(frame):
    dataset,records=build_windows(frame,"validation",48,256,42); groups=patient_groups(frame); indexes=[]
    for (dataset_name,patient),part in records.groupby(["dataset","patient_id"]):
        start=pd.Timestamp(groups[(dataset_name,patient)].timestamp.iloc[0]); eligible=part[pd.to_datetime(part.origin)>=start+pd.Timedelta(days=8,hours=2)].sort_values("origin")
        positions=np.linspace(0,len(eligible)-1,min(48,len(eligible)),dtype=int); indexes+=eligible.iloc[positions].index.tolist()
    indexes=np.array(sorted(indexes)); tensors=tuple(x[indexes] for x in dataset.tensors); return TensorDataset(*tensors),records.loc[indexes].reset_index(drop=True),groups
def main():
    loaded,frame,_=load_contract(); model=build_model(loaded).eval(); [p.requires_grad_(False) for p in model.parameters()]; dataset,records,groups=matched_validation(frame); histories,future,target=dataset.tensors; locked=json.loads((RESULTS/"locked_selection.json").read_text()); base=frozen_theta(model,histories); specs=["A0","P1","P2","P3","P4","P5"]; caches={kind:{} for kind in specs}; calibration_logs=[]; correction_rows=[]
    def result_for(kind,record):
        config=locked["configurations"][kind]; origin=pd.Timestamp(record.origin); key=(record.patient_id,"initial") if config["frequency"]=="frozen" else (record.patient_id,origin.floor("D"))
        if key not in caches[kind]:
            result=calibrate(model,groups[(record.dataset,record.patient_id)],origin,kind,config["days"],config["lambda_c"],lambda_p=locked["lambda_p"],max_iterations=8,max_episodes=8); caches[kind][key]=result; calibration_logs.append({"model":kind,"patient_id":record.patient_id,"calibration_time":origin,"cache_key":str(key),"days":config["days"],"frequency":config["frequency"],**{k:v for k,v in result.items() if k not in ("history","delta","median")},"delta":json.dumps(np.asarray(result.get("delta",[])).tolist()),"median":json.dumps(np.asarray(result.get("median",[])).tolist())})
        return caches[kind][key]
    theta_by_model={"A0":base}
    for kind in specs[1:]:
        values=[]
        for i,record in enumerate(records.itertuples()):
            result=result_for(kind,record); corrected=corrected_theta(base[i:i+1],kind,result); values.append(corrected[0]); full=np.zeros(7) if kind=="P5" else correction_vector(kind,torch.as_tensor(result.get("delta",np.zeros(len(MODEL_PARAMETERS[kind]))))).numpy(); correction_rows.append({"model":kind,"patient_id":record.patient_id,"origin":record.origin,"success":result["success"],"historical_mae_mg_dl":result.get("historical_mae_mg_dl",np.nan),"subsequent_120_error_pending":True,"bound_saturation":result.get("bound_saturation",0),**{f"delta_{p}":full[j] for j,p in enumerate(PARAMS)},**{f"theta_{p}":float(corrected[0,j]) for j,p in enumerate(PARAMS)}})
            if (i+1)%96==0: print("calibrated",kind,i+1,"/",len(records),flush=True)
        theta_by_model[kind]=torch.stack(values)
    forecast_rows=[]; patient_rows=[]; event_rows=[]; patient_event=[]; cache={}; actual=target.numpy()
    for kind in specs:
        theta=theta_by_model[kind]; known=[]; deployment=[]
        with torch.inference_mode():
            for start in range(0,len(dataset),128):
                h=histories[start:start+128]; f=future[start:start+128]; t=theta[start:start+128]; dep=f.clone(); dep[:,1:,1:]=0; known.append(optimize.simulate(h,f,t,70.,5).numpy()); deployment.append(optimize.simulate(h,dep,t,70.,5).numpy())
        known=np.concatenate(known); deployment=np.concatenate(deployment); cache[f"{kind}__known"]=known; cache[f"{kind}__deployment"]=deployment
        for scenario,prediction in [("known_future_inputs",known),("deployment_no_new_events",deployment)]:
            for minutes in HORIZONS:
                step=minutes//5
                for scope,error in [("endpoint",prediction[:,step-1]-actual[:,step-1]),("trajectory",(prediction[:,:step]-actual[:,:step]).reshape(-1))]:
                    forecast_rows.append({"model":kind,"scenario":scenario,"aggregation":"pooled","scope":scope,"horizon_minutes":minutes,"patients":6,"origins":len(records),**error_metrics(error)}); per=[]
                    for patient,indexes in records.groupby("patient_id").groups.items():
                        idx=np.asarray(list(indexes)); e=prediction[idx,step-1]-actual[idx,step-1] if scope=="endpoint" else (prediction[idx,:step]-actual[idx,:step]).reshape(-1); row={"model":kind,"scenario":scenario,"scope":scope,"horizon_minutes":minutes,"patient_id":patient,"origins":len(idx),**error_metrics(e)}; patient_rows.append(row); per.append(row)
                    forecast_rows.append({"model":kind,"scenario":scenario,"aggregation":"patient_macro","scope":scope,"horizon_minutes":minutes,"patients":6,"origins":len(records),**{key:np.mean([x[key] for x in per]) for key in ["mae_mg_dl","rmse_mg_dl","bias_mg_dl","median_ae_mg_dl","p90_ae_mg_dl","invalid_rate"]},"valid_observations":sum(x["valid_observations"] for x in per)})
                p=prediction[:,step-1]; y=actual[:,step-1]
                for event,truth,called in [("hypoglycemia",y<70,p<70),("hyperglycemia",y>180,p>180)]:
                    event_rows.append({"model":kind,"scenario":scenario,"horizon_minutes":minutes,"event":event,"aggregation":"pooled","eligible_patients":records.loc[truth,"patient_id"].nunique(),**confusion(truth,called)}); details=[]
                    for patient,indexes in records.groupby("patient_id").groups.items():
                        idx=np.asarray(list(indexes)); row={"model":kind,"scenario":scenario,"horizon_minutes":minutes,"event":event,"patient_id":patient,**confusion(truth[idx],called[idx])}; patient_event.append(row); details.append(row)
                    eligible=[x for x in details if x["positive_observations"]>0]; event_rows.append({"model":kind,"scenario":scenario,"horizon_minutes":minutes,"event":event,"aggregation":"patient_macro","eligible_patients":len(eligible),**{metric:np.nanmean([x[metric] for x in eligible]) for metric in ["precision","recall","specificity","f1"]},**{metric:sum(x[metric] for x in details) for metric in ["true_positive","true_negative","false_positive","false_negative","positive_observations"]}})
        print("forecast",kind,flush=True)
    # Attach unseen 120-minute deployment error to correction records in matching order.
    correction_table=pd.DataFrame(correction_rows)
    for kind in specs[1:]: correction_table.loc[correction_table.model==kind,"subsequent_120_abs_error_mg_dl"]=np.abs(cache[f"{kind}__deployment"][:,23]-actual[:,23])
    # Matched long-loop episodes with sufficient history.
    selected,long_h,gh,replay,long_future,long_target=long_arrays(frame); keep=[]
    for i,row in selected.iterrows():
        start=pd.Timestamp(groups[(row.dataset,row.patient_id)].timestamp.iloc[0]);
        if pd.Timestamp(row.origin)>=start+pd.Timedelta(days=8,hours=2): keep.append(i)
    selected=selected.iloc[keep].reset_index(drop=True); long_h=long_h[keep]; gh=gh[keep]; replay=replay[keep]; long_future=long_future[keep]; long_target=long_target[keep]; base_long=frozen_theta(model,long_h); open_rows=[]; patient_open=[]
    for kind in specs:
        values=[]
        for i,row in selected.iterrows(): values.append(base_long[i] if kind=="A0" else corrected_theta(base_long[i:i+1],kind,result_for(kind,row))[0])
        theta=torch.stack(values)
        with torch.inference_mode(): state=initialize_state(gh,replay,theta,70.,5); prediction=predict_from_state(state.state,theta,long_future,70.,5).glucose_mg_dl.numpy()
        cache[f"{kind}__open"]=prediction
        for hours in OPEN_HOURS:
            steps=hours*12
            for scope,error in [("endpoint",prediction[:,steps-1]-long_target[:,steps-1]),("trajectory",(prediction[:,:steps]-long_target[:,:steps]).reshape(-1))]:
                open_rows.append({"model":kind,"aggregation":"pooled","scope":scope,"horizon_hours":hours,"patients":selected.patient_id.nunique(),"episodes":len(selected),**error_metrics(error)}); per=[]
                for patient,indexes in selected.groupby("patient_id").groups.items():
                    idx=np.asarray(list(indexes)); e=prediction[idx,steps-1]-long_target[idx,steps-1] if scope=="endpoint" else (prediction[idx,:steps]-long_target[idx,:steps]).reshape(-1); row={"model":kind,"scope":scope,"horizon_hours":hours,"patient_id":patient,"episodes":len(idx),**error_metrics(e)}; patient_open.append(row); per.append(row)
                open_rows.append({"model":kind,"aggregation":"patient_macro","scope":scope,"horizon_hours":hours,"patients":len(per),"episodes":len(selected),**{key:np.mean([x[key] for x in per]) for key in ["mae_mg_dl","rmse_mg_dl","bias_mg_dl","median_ae_mg_dl","p90_ae_mg_dl","invalid_rate"]},"valid_observations":sum(x["valid_observations"] for x in per)})
        print("open",kind,flush=True)
    pd.DataFrame(forecast_rows).to_csv(RESULTS/"forecasting_metrics.csv",index=False); pd.DataFrame(patient_rows).to_csv(RESULTS/"patient_forecasting_metrics.csv",index=False); pd.DataFrame(event_rows).to_csv(RESULTS/"classification_metrics.csv",index=False); pd.DataFrame(patient_event).to_csv(RESULTS/"patient_classification_metrics.csv",index=False); pd.DataFrame(open_rows).to_csv(RESULTS/"open_loop_metrics.csv",index=False); pd.DataFrame(patient_open).to_csv(RESULTS/"patient_open_loop_metrics.csv",index=False); pd.DataFrame(calibration_logs).to_csv(RESULTS/"calibration_log.csv",index=False); correction_table.to_csv(RESULTS/"parameter_corrections.csv",index=False); records.to_parquet(CACHE/"forecast_records.parquet",index=False); selected.to_parquet(CACHE/"open_records.parquet",index=False); np.savez_compressed(CACHE/"predictions.npz",actual=actual,long_actual=long_target,**cache); write_json(RESULTS/"evaluation_counts.json",{"forecast_origins":len(records),"origins_per_patient":records.patient_id.value_counts().to_dict(),"open_loop_episodes":len(selected),"open_loop_patients":selected.patient_id.nunique(),"test_rows_loaded":False,"validation_calibration_max_iterations":8,"validation_calibration_max_episodes":8})
if __name__=="__main__": main()
