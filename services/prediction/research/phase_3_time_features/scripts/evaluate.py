#!/usr/bin/env python3
from common import *
HORIZONS=[5,30,60,120,240];OPEN_HOURS=[2,4,6,12,24,48]

def models(loaded):
    yield "A0",0,build_model("A0",loaded),None
    runs=pd.read_csv(RESULTS/"final_runs.csv")
    for row in runs.itertuples():
        payload=torch.load(REPO/row.checkpoint,map_location="cpu",weights_only=False);model=payload["model"];model.eval();yield row.model,int(row.seed),model,Path(row.checkpoint)

def metrics(error):
    error=np.asarray(error);absolute=np.abs(error);return {"mae_mg_dl":absolute.mean(),"rmse_mg_dl":np.sqrt(np.mean(error**2)),"bias_mg_dl":error.mean(),"median_ae_mg_dl":np.median(absolute),"p90_ae_mg_dl":np.percentile(absolute,90),"p95_ae_mg_dl":np.percentile(absolute,95),"valid_observations":np.isfinite(error).sum(),"failure_rate":1-np.isfinite(error).mean()}

def summaries(model,seed,scenario,prediction,actual,records,rows,patient_rows):
    for minutes in HORIZONS:
        steps=minutes//5
        for scope,error in [("endpoint",prediction[:,steps-1]-actual[:,steps-1]),("trajectory",(prediction[:,:steps]-actual[:,:steps]).reshape(-1))]:
            rows.append({"model":model,"seed":seed,"scenario":scenario,"aggregation":"pooled","scope":scope,"horizon_minutes":minutes,"patients":6,"origins":len(actual),**metrics(error)})
            patient_metrics=[]
            for patient,indexes in records.groupby("patient_id").groups.items():
                idx=np.asarray(list(indexes));e=prediction[idx,steps-1]-actual[idx,steps-1] if scope=="endpoint" else (prediction[idx,:steps]-actual[idx,:steps]).reshape(-1);record={"model":model,"seed":seed,"scenario":scenario,"scope":scope,"horizon_minutes":minutes,"patient_id":patient,"origins":len(idx),**metrics(e)};patient_rows.append(record);patient_metrics.append(record)
            rows.append({"model":model,"seed":seed,"scenario":scenario,"aggregation":"patient_macro","scope":scope,"horizon_minutes":minutes,"patients":6,"origins":len(actual),**{key:np.mean([x[key] for x in patient_metrics]) for key in ["mae_mg_dl","rmse_mg_dl","bias_mg_dl","median_ae_mg_dl","p90_ae_mg_dl","p95_ae_mg_dl","failure_rate"]},"valid_observations":sum(x["valid_observations"] for x in patient_metrics)})

def range_event(model,seed,scenario,prediction,actual,history,rows):
    for minutes in HORIZONS:
        step=minutes//5;pred=prediction[:,step-1];target=actual[:,step-1];error=pred-target
        labels=np.select([target<54,target<70,target<=180,target<=250],["below_54","54_to_below_70","70_to_180","above_180_to_250"],default="above_250")
        for label in ["below_54","54_to_below_70","70_to_180","above_180_to_250","above_250"]:
            mask=labels==label
            rows.append({"model":model,"seed":seed,"scenario":scenario,"horizon_minutes":minutes,"stratum":label,"observations":int(mask.sum()),**(metrics(error[mask]) if mask.any() else {k:np.nan for k in metrics(np.array([0.])).keys()})})
        for event,truth,called in [("hypoglycemia",target<70,pred<70),("hyperglycemia",target>180,pred>180)]:
            tp=int((truth&called).sum());tn=int((~truth&~called).sum());fp=int((~truth&called).sum());fn=int((truth&~called).sum());safe=lambda n,d:n/d if d else np.nan;precision=safe(tp,tp+fp);recall=safe(tp,tp+fn)
            rows.append({"model":model,"seed":seed,"scenario":scenario,"horizon_minutes":minutes,"stratum":event,"observations":len(target),"precision":precision,"recall":recall,"specificity":safe(tn,tn+fp),"f1":safe(2*precision*recall,precision+recall),"false_positive_rate":safe(fp,fp+tn),"false_negative_rate":safe(fn,fn+tp),"true_positive":tp,"true_negative":tn,"false_positive":fp,"false_negative":fn})

def time_metrics(model,seed,scenario,prediction,actual,history,records,block_rows,hour_rows):
    origin=pd.to_datetime(records.origin);recent2=history[:,-25:-1];recent4=history[:,-49:-1]
    conditions={"all":np.ones(len(history),bool),"fasting":(recent4[:,:,2].sum(1)==0)&(recent4[:,:,3].sum(1)==0),"post_meal":recent2[:,:,3].sum(1)>0,"recent_bolus":recent2[:,:,2].sum(1)>0,"no_recent_events":(recent2[:,:,2].sum(1)==0)&(recent2[:,:,3].sum(1)==0)}
    blocks=[("00:00-05:59",0,6),("06:00-11:59",6,12),("12:00-17:59",12,18),("18:00-23:59",18,24)]
    for minutes in [30,60,120]:
        step=minutes//5;target_time=origin+pd.to_timedelta(minutes,unit="m");error=prediction[:,step-1]-actual[:,step-1];target=actual[:,step-1];pred=prediction[:,step-1]
        for basis,hours in [("origin",origin.dt.hour.to_numpy()),("target",target_time.dt.hour.to_numpy())]:
            for condition,condition_mask in conditions.items():
                for label,start,stop in blocks:
                    mask=condition_mask&(hours>=start)&(hours<stop)
                    if not mask.any():continue
                    low=target[mask]<70;high=target[mask]>180;block_rows.append({"model":model,"seed":seed,"scenario":scenario,"horizon_minutes":minutes,"time_basis":basis,"time_block":label,"condition":condition,"origins":int(mask.sum()),"patients":records.loc[mask,"patient_id"].nunique(),**metrics(error[mask]),"hypoglycemia_recall":np.mean(pred[mask][low]<70) if low.any() else np.nan,"hyperglycemia_recall":np.mean(pred[mask][high]>180) if high.any() else np.nan})
            for hour in range(24):
                mask=hours==hour
                if mask.any():hour_rows.append({"model":model,"seed":seed,"scenario":scenario,"horizon_minutes":minutes,"time_basis":basis,"hour":hour,"origins":int(mask.sum()),"patients":records.loc[mask,"patient_id"].nunique(),**metrics(error[mask])})

def parameter_analysis(table):
    stats=[];stability=[];correlations=[];by_time=[]
    for (model,seed),group in table.groupby(["model","seed"]):
        group=group.sort_values(["patient_id","origin"]);group["hour"]=pd.to_datetime(group.origin).dt.hour;group["time_block"]=(group.hour//6).map({0:"00:00-05:59",1:"06:00-11:59",2:"12:00-17:59",3:"18:00-23:59"})
        for j,p in enumerate(PARAMS):
            v=group[p].to_numpy();fraction=(np.log(v)-np.log(LOWER[j]))/(np.log(UPPER[j])-np.log(LOWER[j]));within=group.groupby("patient_id")[p].std(ddof=0);between=group.groupby("patient_id")[p].mean().std(ddof=1);stats.append({"model":model,"seed":seed,"parameter":p,"mean":v.mean(),"sd":v.std(ddof=1),"minimum":v.min(),"maximum":v.max(),"within_patient_sd":within.mean(),"between_patient_sd":between,"near_lower_percent":100*np.mean(fraction<=.01),"near_upper_percent":100*np.mean(fraction>=.99)})
            adjacent=group.groupby("patient_id")[p].apply(lambda x:np.abs(np.diff(np.log(x))).mean()).mean();stability.append({"model":model,"seed":seed,"parameter":p,"adjacent_log_change":adjacent,"within_patient_sd":within.mean(),"between_patient_sd":between})
            for (block,hour),part in group.groupby(["time_block","hour"]):by_time.append({"model":model,"seed":seed,"parameter":p,"time_block":block,"hour":hour,"mean":part[p].mean(),"sd":part[p].std(ddof=1),"observations":len(part),"patients":part.patient_id.nunique()})
        centered=group.copy();centered[PARAMS]=group[PARAMS]-group.groupby("patient_id")[PARAMS].transform("mean")
        for scope,source in [("pooled",group),("patient_centered",centered)]:
            for method in ["pearson","spearman"]:
                matrix=source[PARAMS].corr(method=method)
                for a in PARAMS:
                    for b in PARAMS:correlations.append({"model":model,"seed":seed,"scope":scope,"method":method,"parameter_1":a,"parameter_2":b,"correlation":matrix.loc[a,b]})
    return map(pd.DataFrame,[stats,stability,correlations,by_time])

def main():
    loaded,frame,_=load_contract();dataset,records=build_windows(frame,"validation",48,256,42);selected,h,c,rc,gh,replay,long_future,long_target=long_arrays(frame);forecast_rows=[];patient_rows=[];range_rows=[];block_rows=[];hour_rows=[];open_rows=[];patient_open=[];parameters=[];cache={}
    histories,actual_clock,random_clock,future,target=dataset.tensors
    for name,seed,model,path in models(loaded):
        model.eval();known=[];deployment=[];theta_values=[]
        with torch.inference_mode():
            for history,clock,randomized,inputs,observed in DataLoader(dataset,batch_size=256):
                used=selected_clock(name,clock,randomized);theta=model(history,used);dep=inputs.clone();dep[:,1:,1:]=0;theta_values.append(theta.numpy());known.append(optimize.simulate(history,inputs,theta,70.,5).numpy());deployment.append(optimize.simulate(history,dep,theta,70.,5).numpy())
        known=np.concatenate(known);deployment=np.concatenate(deployment);theta_values=np.concatenate(theta_values);actual=target.numpy();cache[f"{name}__{seed}__known"]=known;cache[f"{name}__{seed}__deployment"]=deployment
        parameter=pd.concat((records.reset_index(drop=True),pd.DataFrame(theta_values,columns=PARAMS)),axis=1);parameter["model"]=name;parameter["seed"]=seed;parameters.append(parameter)
        for scenario,prediction in [("known_future_inputs",known),("deployment_no_new_events",deployment)]:
            summaries(name,seed,scenario,prediction,actual,records,forecast_rows,patient_rows);range_event(name,seed,scenario,prediction,actual,histories.numpy(),range_rows);time_metrics(name,seed,scenario,prediction,actual,histories.numpy(),records,block_rows,hour_rows)
        with torch.inference_mode():
            clock=selected_clock(name,c,rc);theta=model(h,clock);state=initialize_state(gh,replay,theta,70.,5);long_prediction=predict_from_state(state.state,theta,long_future,70.,5).glucose_mg_dl.numpy()
        cache[f"{name}__{seed}__open"]=long_prediction
        for hours in OPEN_HOURS:
            steps=hours*12
            for scope,error in [("endpoint",long_prediction[:,steps-1]-long_target[:,steps-1]),("trajectory",(long_prediction[:,:steps]-long_target[:,:steps]).reshape(-1))]:
                open_rows.append({"model":name,"seed":seed,"aggregation":"pooled","scope":scope,"horizon_hours":hours,"patients":6,"episodes":len(selected),**metrics(error)})
                per=[]
                for patient,indexes in selected.groupby("patient_id").groups.items():idx=np.asarray(list(indexes));e=long_prediction[idx,steps-1]-long_target[idx,steps-1] if scope=="endpoint" else (long_prediction[idx,:steps]-long_target[idx,:steps]).reshape(-1);record={"model":name,"seed":seed,"scope":scope,"horizon_hours":hours,"patient_id":patient,"episodes":len(idx),**metrics(e)};patient_open.append(record);per.append(record)
                open_rows.append({"model":name,"seed":seed,"aggregation":"patient_macro","scope":scope,"horizon_hours":hours,"patients":6,"episodes":len(selected),**{key:np.mean([x[key] for x in per]) for key in ["mae_mg_dl","rmse_mg_dl","bias_mg_dl","median_ae_mg_dl","p90_ae_mg_dl","p95_ae_mg_dl","failure_rate"]},"valid_observations":sum(x["valid_observations"] for x in per)})
        print("evaluated",name,seed,flush=True)
    parameter_table=pd.concat(parameters,ignore_index=True);stats,stability,correlation,by_time=parameter_analysis(parameter_table)
    pd.DataFrame(forecast_rows).to_csv(RESULTS/"forecasting_metrics.csv",index=False);pd.DataFrame([x for x in forecast_rows if x["scenario"]=="deployment_no_new_events"]).to_csv(RESULTS/"deployment_metrics.csv",index=False);pd.DataFrame(patient_rows).to_csv(RESULTS/"patient_forecasting_metrics.csv",index=False);pd.DataFrame(open_rows).to_csv(RESULTS/"open_loop_metrics.csv",index=False);pd.DataFrame(patient_open).to_csv(RESULTS/"patient_open_loop_metrics.csv",index=False);pd.DataFrame(range_rows).to_csv(RESULTS/"glucose_range_metrics.csv",index=False);pd.DataFrame(block_rows).to_csv(RESULTS/"time_block_metrics.csv",index=False);pd.DataFrame(hour_rows).to_csv(RESULTS/"hourly_metrics.csv",index=False);stats.to_csv(RESULTS/"parameter_statistics.csv",index=False);stability.to_csv(RESULTS/"parameter_stability.csv",index=False);correlation.to_csv(RESULTS/"parameter_correlations.csv",index=False);by_time.to_csv(RESULTS/"parameter_by_time.csv",index=False)
    parameter_table.to_parquet(CACHE/"parameter_rows.parquet",index=False);np.savez_compressed(CACHE/"predictions.npz",actual=actual,long_actual=long_target,**cache)
    records.to_parquet(CACHE/"forecast_records.parquet",index=False);write_json(RESULTS/"evaluation_counts.json",{"development_training_windows":2176,"validation_patients":6,"forecast_origins":len(records),"origins_by_patient":records.patient_id.value_counts().to_dict(),"open_loop_episodes":len(selected),"open_loop_by_patient":selected.patient_id.value_counts().to_dict(),"test_used":False})
if __name__=="__main__":main()
