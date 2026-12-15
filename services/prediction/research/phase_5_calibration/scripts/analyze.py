#!/usr/bin/env python3
from common import *
def events(values,threshold=70):
    low=np.asarray(values)<threshold; raw=[]; start=None
    for i,value in enumerate(low):
        if value and start is None: start=i
        if start is not None and (not value or i==len(low)-1):
            stop=i if not value else i+1
            if stop-start>=3: raw.append([start,stop])
            start=None
    merged=[]
    for run in raw:
        if merged and run[0]-merged[-1][1]<6: merged[-1][1]=run[1]
        else: merged.append(run)
    return merged
def event_counts(actual,prediction,origin_low):
    observed=events(actual); alerts=events(prediction); used=set(); leads=[]
    for start,stop in observed:
        candidates=[(abs(a-start),i,a) for i,(a,b) in enumerate(alerts) if i not in used and start-12<=a<=start+6]
        if candidates: _,i,a=min(candidates); used.add(i); leads.append((start-a)*5)
    return {"events":len(observed),"detected_events":len(leads),"missed_events":len(observed)-len(leads),"false_alerts":len(alerts)-len(used),"alerts":len(alerts),"lead_minutes":leads,"new_events":sum(not origin_low for _ in observed),"persistent_events":sum(origin_low for _ in observed)}
def aggregate(rows,days):
    result={key:sum(x[key] for x in rows) for key in ["events","detected_events","missed_events","false_alerts","alerts","new_events","persistent_events"]}; leads=[v for x in rows for v in x["lead_minutes"]]; result.update({"event_recall":result["detected_events"]/result["events"] if result["events"] else np.nan,"false_alerts_per_patient_day":result["false_alerts"]/days,"median_warning_lead_minutes":np.median(leads) if leads else np.nan}); return result
def bootstrap(values):
    rng=np.random.default_rng(20261215); values=np.asarray(values); draws=np.array([rng.choice(values,len(values),replace=True).mean() for _ in range(10000)]); return np.quantile(draws,[.025,.975])
def main():
    loaded,frame,_=load_contract(); model=build_model(loaded).eval(); [p.requires_grad_(False) for p in model.parameters()]; dataset,records,groups=__import__('evaluate').matched_validation(frame); histories,future,target=dataset.tensors; base=frozen_theta(model,histories); corrections=pd.read_csv(RESULTS/"parameter_corrections.csv"); parameter_rows=[]
    for i,record in records.iterrows(): parameter_rows.append({"model":"A0","patient_id":record.patient_id,"origin":record.origin,**{p:float(base[i,j]) for j,p in enumerate(PARAMS)}})
    for row in corrections.itertuples(): parameter_rows.append({"model":row.model,"patient_id":row.patient_id,"origin":row.origin,**{p:getattr(row,"theta_"+p) for p in PARAMS}})
    parameter=pd.DataFrame(parameter_rows); stats=[]; stability=[]
    for (kind,p),part in parameter.melt(id_vars=["model","patient_id","origin"],value_vars=PARAMS,var_name="parameter",value_name="value").groupby(["model","parameter"]):
        values=part.value.to_numpy(); j=PARAMS.index(p); fraction=(np.log(values)-np.log(LOWER[j]))/(np.log(UPPER[j])-np.log(LOWER[j])); stats.append({"model":kind,"parameter":p,"mean":values.mean(),"sd":values.std(ddof=1),"minimum":values.min(),"maximum":values.max(),"within_patient_sd":part.groupby("patient_id").value.std(ddof=0).mean(),"between_patient_sd":part.groupby("patient_id").value.mean().std(ddof=1),"near_bound_percent":100*np.mean((fraction<=.01)|(fraction>=.99))}); stability.append({"model":kind,"parameter":p,"adjacent_log_change":part.sort_values(["patient_id","origin"]).groupby("patient_id").value.apply(lambda x:np.abs(np.diff(np.log(x))).mean()).mean()})
    pd.DataFrame(stats).to_csv(RESULTS/"parameter_statistics.csv",index=False); pd.DataFrame(stability).to_csv(RESULTS/"parameter_stability.csv",index=False); parameter["origin"]=parameter.origin.astype(str); parameter.to_parquet(CACHE/"parameter_rows.parquet",index=False)
    cache=np.load(CACHE/"predictions.npz"); actual=cache["actual"][:,:24]; origin_glucose=histories[:,-1,0].numpy(); summary=[]; patient_summary=[]
    for kind in ["A0","P1","P2","P3","P4","P5"]:
        for scenario in ["known","deployment"]:
            prediction=cache[f"{kind}__{scenario}"][:,:24]; all_rows=[]
            for patient,indexes in records.groupby("patient_id").groups.items():
                idx=np.asarray(list(indexes)); rows=[event_counts(actual[i],prediction[i],origin_glucose[i]<70) for i in idx]; result=aggregate(rows,len(idx)*2/24); patient_summary.append({"model":kind,"scenario":scenario,"patient_id":patient,"evaluated_patient_days":len(idx)*2/24,**result}); all_rows+=rows
            pooled=aggregate(all_rows,len(records)*2/24); patients=[x for x in patient_summary if x["model"]==kind and x["scenario"]==scenario]; summary.append({"model":kind,"scenario":scenario,"aggregation":"pooled","eligible_patients":sum(x["events"]>0 for x in patients),"evaluated_patient_days":len(records)*2/24,**pooled}); summary.append({"model":kind,"scenario":scenario,"aggregation":"patient_macro","eligible_patients":sum(x["events"]>0 for x in patients),"evaluated_patient_days":len(records)*2/24,**pooled,"event_recall":np.nanmean([x["event_recall"] for x in patients]),"false_alerts_per_patient_day":np.mean([x["false_alerts_per_patient_day"] for x in patients])})
    pd.DataFrame(summary).to_csv(RESULTS/"duration_event_metrics.csv",index=False); pd.DataFrame(patient_summary).to_csv(RESULTS/"patient_duration_event_metrics.csv",index=False)
    pf=pd.read_csv(RESULTS/"patient_forecasting_metrics.csv"); po=pd.read_csv(RESULTS/"patient_open_loop_metrics.csv"); pc=pd.read_csv(RESULTS/"patient_classification_metrics.csv"); pdur=pd.DataFrame(patient_summary); comparisons=[]
    for candidate in ["P1","P2","P3","P4","P5"]:
        for reference in ["A0","P5"]:
            if candidate==reference: continue
            outcomes=[]
            for scenario in ["known_future_inputs","deployment_no_new_events"]:
                for minutes in [30,60,120,240]: outcomes.append((f"{scenario}_mae_{minutes}m",pf[(pf.scenario==scenario)&(pf.scope=="endpoint")&(pf.horizon_minutes==minutes)],"mae_mg_dl",True))
            for hours in [12,24,48]: outcomes.append((f"open_loop_mae_{hours}h",po[(po.scope=="trajectory")&(po.horizon_hours==hours)],"mae_mg_dl",True))
            for metric in ["precision","recall","f1"]: outcomes.append((f"deployment_hypoglycemia_{metric}_120m",pc[(pc.scenario=="deployment_no_new_events")&(pc.horizon_minutes==120)&(pc.event=="hypoglycemia")],metric,False))
            for metric,lower in [("event_recall",False),("false_alerts_per_patient_day",True)]: outcomes.append((f"duration_{metric}",pdur[pdur.scenario=="deployment"],metric,lower))
            for outcome,table,value,lower in outcomes:
                left=table[table.model==candidate].set_index("patient_id")[value]; right=table[table.model==reference].set_index("patient_id")[value]; common=left.index.intersection(right.index); delta=(left.loc[common]-right.loc[common]).dropna();
                if not len(delta): continue
                ci=bootstrap(delta.to_numpy()); loo=[delta.drop(patient).mean() for patient in delta.index] if len(delta)>1 else [np.nan]; comparisons.append({"outcome":outcome,"candidate":candidate,"reference":reference,"difference_candidate_minus_reference":delta.mean(),"percent_change":100*delta.mean()/right.loc[delta.index].mean() if right.loc[delta.index].mean()!=0 else np.nan,"patients_improved":int((delta<0).sum() if lower else (delta>0).sum()),"patients_worsened":int((delta>0).sum() if lower else (delta<0).sum()),"patients":len(delta),"bootstrap_95_ci_low":ci[0],"bootstrap_95_ci_high":ci[1],"loo_min":np.nanmin(loo),"loo_max":np.nanmax(loo)})
    pd.DataFrame(comparisons).to_csv(RESULTS/"statistical_comparison.csv",index=False); write_json(RESULTS/"event_definition.json",{"minimum_duration_minutes":15,"separation_minutes":30,"matching_window_minutes":{"before_onset":60,"after_onset":30},"one_to_one_matching":True,"coverage":"48 sampled nonoverlapping two-hour windows per patient; not continuous monitoring"}); print("saved parameter, event, and statistical analyses")
if __name__=="__main__": main()
