#!/usr/bin/env python3
"""Duration-based low-glucose event matching on the locked forecast episodes.

An event requires at least 15 continuous minutes below threshold. Runs separated by
less than 30 minutes above threshold are merged. Each predicted event is matched at
most once to an actual event when its predicted onset lies from 60 minutes before
through 30 minutes after actual onset. Forecast episodes are spaced at least 120
minutes apart, preventing repeated credit across overlapping origins.
"""
from common import *

def events(values,threshold):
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

def episode_counts(actual,predicted,origin_low,threshold):
    observed=events(actual,threshold); alerts=events(predicted,threshold); used=set(); matched=[]
    for oi,(start,stop) in enumerate(observed):
        candidates=[(abs(a-start),ai,a) for ai,(a,b) in enumerate(alerts) if ai not in used and start-12<=a<=start+6]
        if candidates:
            _,ai,a=min(candidates); used.add(ai); matched.append((oi,ai,(start-a)*5))
    new=sum(1 for start,_ in observed if not origin_low and start>=0); persistent=len(observed)-new
    new_matched=sum(1 for oi,_,_ in matched if not origin_low and observed[oi][0]>=0); persistent_matched=len(matched)-new_matched
    return {"events":len(observed),"detected_events":len(matched),"missed_events":len(observed)-len(matched),"false_alerts":len(alerts)-len(used),"alerts":len(alerts),"new_events":new,"new_events_detected":new_matched,"persistent_events":persistent,"persistent_events_detected":persistent_matched,"lead_minutes":[x[2] for x in matched]}

def aggregate(rows,patient_days):
    sums={key:sum(x[key] for x in rows) for key in ["events","detected_events","missed_events","false_alerts","alerts","new_events","new_events_detected","persistent_events","persistent_events_detected"]}; leads=[v for x in rows for v in x["lead_minutes"]]
    sums.update({"event_recall":sums["detected_events"]/sums["events"] if sums["events"] else np.nan,"new_event_recall":sums["new_events_detected"]/sums["new_events"] if sums["new_events"] else np.nan,"persistent_event_recall":sums["persistent_events_detected"]/sums["persistent_events"] if sums["persistent_events"] else np.nan,"false_alerts_per_patient_day":sums["false_alerts"]/patient_days if patient_days else np.nan,"median_warning_lead_minutes":np.median(leads) if leads else np.nan,"mean_warning_lead_minutes":np.mean(leads) if leads else np.nan,"matched_with_lead_count":len(leads)}); return sums

def main():
    cache=np.load(CACHE/"predictions.npz"); actual=cache["actual"][:,:24]; records=pd.read_parquet(CACHE/"forecast_records.parquet"); histories=[]
    loaded,frame,_=load_contract(); dataset,_=build_windows(frame,"validation",48,256,42); origin_glucose=dataset.tensors[0][:,-1,0].numpy(); run_table=pd.read_csv(RESULTS/"final_runs.csv"); specs=[("A0",0)]+[(r.model,int(r.seed)) for r in run_table.itertuples()]; summary=[]; patient_rows=[]
    for model,seed in specs:
        for scenario,key in [("known_future_inputs","known"),("deployment_no_new_events","deployment")]:
            prediction=cache[f"{model}__{seed}__{key}"][:,:24]
            for threshold,label in [(70,"hypoglycemia"),(54,"severe_hypoglycemia")]:
                all_rows=[]
                for patient,indexes in records.groupby("patient_id").groups.items():
                    idx=np.asarray(list(indexes)); rows=[episode_counts(actual[i],prediction[i],origin_glucose[i]<threshold,threshold) for i in idx]; days=len(idx)*2/24; result=aggregate(rows,days); patient_rows.append({"model":model,"seed":seed,"scenario":scenario,"event":label,"patient_id":patient,"forecast_episodes":len(idx),"patient_days":days,**result}); all_rows+=rows
                pooled=aggregate(all_rows,len(records)*2/24); patients=[x for x in patient_rows if x["model"]==model and x["seed"]==seed and x["scenario"]==scenario and x["event"]==label]; macro={metric:float(np.nanmean([x[metric] for x in patients])) if np.isfinite([x[metric] for x in patients]).any() else np.nan for metric in ["event_recall","new_event_recall","persistent_event_recall","false_alerts_per_patient_day","median_warning_lead_minutes","mean_warning_lead_minutes"]}; summary.append({"model":model,"seed":seed,"scenario":scenario,"event":label,"aggregation":"pooled","eligible_patients":sum(x["events"]>0 for x in patients),"forecast_coverage_patient_days":len(records)*2/24,**pooled}); summary.append({"model":model,"seed":seed,"scenario":scenario,"event":label,"aggregation":"patient_macro","eligible_patients":sum(x["events"]>0 for x in patients),"forecast_coverage_patient_days":len(records)*2/24,**pooled,**macro})
    pd.DataFrame(summary).to_csv(RESULTS/"duration_event_metrics.csv",index=False); pd.DataFrame(patient_rows).to_csv(RESULTS/"patient_duration_event_metrics.csv",index=False); write_json(RESULTS/"event_definition.json",{"duration_minutes":15,"separation_minutes":30,"matching_window_minutes":{"before_actual_onset":60,"after_actual_onset":30},"forecast_window_minutes":120,"episode_spacing_minutes":120,"deduplication":"each observed and predicted event matched at most once; nonoverlapping forecast episodes","new_event":"origin glucose at or above threshold","persistent_event":"origin glucose already below threshold","limitations":"sparse sampled forecast coverage; patient-days denote evaluated two-hour windows, not continuous calendar monitoring"}); print("saved duration event evaluation")
if __name__=="__main__": main()
