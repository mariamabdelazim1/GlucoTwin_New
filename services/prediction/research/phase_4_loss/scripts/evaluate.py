#!/usr/bin/env python3
from common import *
HORIZONS=[5,30,60,120,240]; OPEN_HOURS=[2,4,6,12,24,48]

def models(loaded):
    yield "A0",0,build_model(loaded)
    for row in pd.read_csv(RESULTS/"final_runs.csv").itertuples():
        yield row.model,int(row.seed),torch.load(REPO/row.checkpoint,map_location="cpu",weights_only=False)["model"]
def error_metrics(error):
    error=np.asarray(error); finite=np.isfinite(error); error=error[finite]; absolute=np.abs(error)
    return {"mae_mg_dl":absolute.mean(),"rmse_mg_dl":np.sqrt(np.mean(error**2)),"bias_mg_dl":error.mean(),"median_ae_mg_dl":np.median(absolute),"p90_ae_mg_dl":np.percentile(absolute,90),"p95_ae_mg_dl":np.percentile(absolute,95),"valid_observations":len(error),"invalid_rate":1-finite.mean()}
def confusion(truth,called):
    truth=np.asarray(truth,bool); called=np.asarray(called,bool); tp=int((truth&called).sum()); tn=int((~truth&~called).sum()); fp=int((~truth&called).sum()); fn=int((truth&~called).sum())
    positives=tp+fn; called_positive=tp+fp; f1den=2*tp+fp+fn
    precision=tp/called_positive if called_positive else (0. if positives else np.nan); recall=tp/positives if positives else np.nan; f1=2*tp/f1den if f1den else (0. if positives else np.nan)
    return {"precision":precision,"recall":recall,"specificity":tn/(tn+fp) if tn+fp else np.nan,"f1":f1,"false_positive_rate":fp/(fp+tn) if fp+tn else np.nan,"false_negative_rate":fn/positives if positives else np.nan,"true_positive":tp,"true_negative":tn,"false_positive":fp,"false_negative":fn,"positive_observations":positives,"called_positive":called_positive}
def patient_macro_confusion(truth,called,records):
    rows=[]
    for patient,indexes in records.groupby("patient_id").groups.items(): rows.append({"patient_id":patient,**confusion(truth[np.asarray(list(indexes))],called[np.asarray(list(indexes))])})
    metrics=["precision","recall","specificity","f1","false_positive_rate","false_negative_rate"]; result={key:float(np.nanmean([row[key] for row in rows])) if np.isfinite([row[key] for row in rows]).any() else np.nan for key in metrics}
    result.update({"eligible_patients_"+key:int(np.isfinite([row[key] for row in rows]).sum()) for key in metrics}); result.update({key:int(sum(row[key] for row in rows)) for key in ["true_positive","true_negative","false_positive","false_negative","positive_observations","called_positive"]}); return result,rows

def parameter_analysis(table):
    stats=[]; stability=[]
    for (model,seed),group in table.groupby(["model","seed"]):
        group=group.sort_values(["patient_id","origin"])
        for j,p in enumerate(PARAMS):
            values=group[p].to_numpy(); fraction=(np.log(values)-np.log(LOWER[j]))/(np.log(UPPER[j])-np.log(LOWER[j])); within=group.groupby("patient_id")[p].std(ddof=0); between=group.groupby("patient_id")[p].mean().std(ddof=1); adjacent=group.groupby("patient_id")[p].apply(lambda x:np.abs(np.diff(np.log(x))).mean()).mean()
            stats.append({"model":model,"seed":seed,"parameter":p,"mean":values.mean(),"sd":values.std(ddof=1),"minimum":values.min(),"maximum":values.max(),"within_patient_sd":within.mean(),"between_patient_sd":between,"near_lower_percent":100*np.mean(fraction<=.01),"near_upper_percent":100*np.mean(fraction>=.99)})
            stability.append({"model":model,"seed":seed,"parameter":p,"adjacent_log_change":adjacent,"within_patient_sd":within.mean(),"between_patient_sd":between})
    return pd.DataFrame(stats),pd.DataFrame(stability)

def main():
    loaded,frame,_=load_contract(); dataset,records=build_windows(frame,"validation",48,256,42); histories,future,target=dataset.tensors; selected,long_h,gh,replay,long_future,long_target=long_arrays(frame)
    forecast_rows=[]; patient_rows=[]; range_rows=[]; classification=[]; patient_events=[]; open_rows=[]; patient_open=[]; parameters=[]; cache={}
    for name,seed,model in models(loaded):
        model.eval(); theta_values=[]; known=[]; deployment=[]
        with torch.inference_mode():
            for history,inputs,observed in DataLoader(dataset,batch_size=256):
                theta=model(history); dep=inputs.clone(); dep[:,1:,1:]=0; theta_values.append(theta.numpy()); known.append(optimize.simulate(history,inputs,theta,70.,5).numpy()); deployment.append(optimize.simulate(history,dep,theta,70.,5).numpy())
        known=np.concatenate(known); deployment=np.concatenate(deployment); theta_values=np.concatenate(theta_values); actual=target.numpy(); cache[f"{name}__{seed}__known"]=known; cache[f"{name}__{seed}__deployment"]=deployment
        parameter=pd.concat([records.reset_index(drop=True),pd.DataFrame(theta_values,columns=PARAMS)],axis=1); parameter["model"]=name; parameter["seed"]=seed; parameters.append(parameter)
        for scenario,prediction in [("known_future_inputs",known),("deployment_no_new_events",deployment)]:
            for minutes in HORIZONS:
                step=minutes//5
                for scope,error in [("endpoint",prediction[:,step-1]-actual[:,step-1]),("trajectory",(prediction[:,:step]-actual[:,:step]).reshape(-1))]:
                    forecast_rows.append({"model":name,"seed":seed,"scenario":scenario,"aggregation":"pooled","scope":scope,"horizon_minutes":minutes,"patients":6,"origins":len(records),**error_metrics(error)})
                    per=[]
                    for patient,indexes in records.groupby("patient_id").groups.items():
                        idx=np.asarray(list(indexes)); e=prediction[idx,step-1]-actual[idx,step-1] if scope=="endpoint" else (prediction[idx,:step]-actual[idx,:step]).reshape(-1); row={"model":name,"seed":seed,"scenario":scenario,"scope":scope,"horizon_minutes":minutes,"patient_id":patient,"origins":len(idx),**error_metrics(e)}; patient_rows.append(row); per.append(row)
                    forecast_rows.append({"model":name,"seed":seed,"scenario":scenario,"aggregation":"patient_macro","scope":scope,"horizon_minutes":minutes,"patients":6,"origins":len(records),**{key:np.mean([x[key] for x in per]) for key in ["mae_mg_dl","rmse_mg_dl","bias_mg_dl","median_ae_mg_dl","p90_ae_mg_dl","p95_ae_mg_dl","invalid_rate"]},"valid_observations":sum(x["valid_observations"] for x in per)})
                p=prediction[:,step-1]; y=actual[:,step-1]; error=p-y
                strata={"below_54":y<54,"below_70":y<70,"70_to_180":(y>=70)&(y<=180),"above_180":y>180,"above_250":y>250}
                for label,mask in strata.items(): range_rows.append({"model":name,"seed":seed,"scenario":scenario,"horizon_minutes":minutes,"stratum":label,"observations":int(mask.sum()),"eligible_patients":records.loc[mask,"patient_id"].nunique(),**(error_metrics(error[mask]) if mask.any() else {k:np.nan for k in error_metrics(np.array([0.]))})})
                for event,truth,called in [("hypoglycemia",y<70,p<70),("hyperglycemia",y>180,p>180)]:
                    classification.append({"model":name,"seed":seed,"scenario":scenario,"horizon_minutes":minutes,"event":event,"aggregation":"pooled","patients":6,"eligible_patients":records.loc[truth,"patient_id"].nunique(),**confusion(truth,called)})
                    macro,patient_detail=patient_macro_confusion(truth,called,records); classification.append({"model":name,"seed":seed,"scenario":scenario,"horizon_minutes":minutes,"event":event,"aggregation":"patient_macro","patients":6,"eligible_patients":macro["eligible_patients_recall"],**macro})
                    for detail in patient_detail: patient_events.append({"model":name,"seed":seed,"scenario":scenario,"horizon_minutes":minutes,"event":event,**detail})
        with torch.inference_mode():
            theta=model(long_h); state=initialize_state(gh,replay,theta,70.,5); long_prediction=predict_from_state(state.state,theta,long_future,70.,5).glucose_mg_dl.numpy()
        cache[f"{name}__{seed}__open"]=long_prediction
        for hours in OPEN_HOURS:
            steps=hours*12
            for scope,error in [("endpoint",long_prediction[:,steps-1]-long_target[:,steps-1]),("trajectory",(long_prediction[:,:steps]-long_target[:,:steps]).reshape(-1))]:
                open_rows.append({"model":name,"seed":seed,"aggregation":"pooled","scope":scope,"horizon_hours":hours,"patients":6,"episodes":len(selected),**error_metrics(error)})
                per=[]
                for patient,indexes in selected.groupby("patient_id").groups.items():
                    idx=np.asarray(list(indexes)); e=long_prediction[idx,steps-1]-long_target[idx,steps-1] if scope=="endpoint" else (long_prediction[idx,:steps]-long_target[idx,:steps]).reshape(-1); row={"model":name,"seed":seed,"scope":scope,"horizon_hours":hours,"patient_id":patient,"episodes":len(idx),**error_metrics(e)}; patient_open.append(row); per.append(row)
                open_rows.append({"model":name,"seed":seed,"aggregation":"patient_macro","scope":scope,"horizon_hours":hours,"patients":6,"episodes":len(selected),**{key:np.mean([x[key] for x in per]) for key in ["mae_mg_dl","rmse_mg_dl","bias_mg_dl","median_ae_mg_dl","p90_ae_mg_dl","p95_ae_mg_dl","invalid_rate"]},"valid_observations":sum(x["valid_observations"] for x in per)})
        print("evaluated",name,seed,flush=True)
    parameter_table=pd.concat(parameters,ignore_index=True); stats,stability=parameter_analysis(parameter_table)
    pd.DataFrame(forecast_rows).to_csv(RESULTS/"forecasting_metrics.csv",index=False); pd.DataFrame(patient_rows).to_csv(RESULTS/"patient_forecasting_metrics.csv",index=False); pd.DataFrame(range_rows).to_csv(RESULTS/"glucose_range_metrics.csv",index=False); pd.DataFrame(classification).to_csv(RESULTS/"classification_metrics.csv",index=False); pd.DataFrame(patient_events).to_csv(RESULTS/"patient_classification_metrics.csv",index=False); pd.DataFrame(open_rows).to_csv(RESULTS/"open_loop_metrics.csv",index=False); pd.DataFrame(patient_open).to_csv(RESULTS/"patient_open_loop_metrics.csv",index=False); stats.to_csv(RESULTS/"parameter_statistics.csv",index=False); stability.to_csv(RESULTS/"parameter_stability.csv",index=False)
    parameter_table.to_parquet(CACHE/"parameter_rows.parquet",index=False); records.to_parquet(CACHE/"forecast_records.parquet",index=False); np.savez_compressed(CACHE/"predictions.npz",actual=actual,long_actual=long_target,**cache); write_json(RESULTS/"evaluation_counts.json",{"validation_patients":6,"forecast_origins":len(records),"open_loop_episodes":len(selected),"test_used":False})
if __name__=="__main__": main()
