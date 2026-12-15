#!/usr/bin/env python3
import json
from pathlib import Path
import numpy as np
import pandas as pd

HERE=Path(__file__).resolve(); ROOT=HERE.parents[1]; RESULTS=ROOT/"results"
WEIGHTS={"deployment_120":.3,"open_24":.3,"open_48":.3,"known_120":.1}
def main():
    scores=pd.read_csv(RESULTS/"development_patient_scores.csv"); summaries=[]; loo=[]
    for (family,configuration),part in scores.groupby(["family","configuration"]):
        positive=part.weighted_score.clip(lower=0)
        row={"family":family,"configuration":configuration,"patients":len(part),"mean_weighted_score":part.weighted_score.mean(),"patients_improved":int((part.weighted_score>0).sum()),"improved_fraction":(part.weighted_score>0).mean(),"maximum_positive_gain_fraction":positive.max()/positive.sum() if positive.sum()>0 else np.nan}
        for metric in WEIGHTS: row[metric+"_mean_relative_improvement"]=part[metric+"_relative_improvement"].mean()
        for patient in part.patient_id:
            value=part[part.patient_id!=patient].weighted_score.mean(); loo.append({"family":family,"configuration":configuration,"omitted_patient":patient,"loo_weighted_score":value})
        row["minimum_loo_score"]=min(x["loo_weighted_score"] for x in loo if x["family"]==family and x["configuration"]==configuration); row["maximum_loo_score"]=max(x["loo_weighted_score"] for x in loo if x["family"]==family and x["configuration"]==configuration); summaries.append(row)
    pd.DataFrame(summaries).sort_values("mean_weighted_score",ascending=False).to_csv(RESULTS/"development_selection_summary.csv",index=False); pd.DataFrame(loo).to_csv(RESULTS/"leave_one_patient_out.csv",index=False)

    forecast=pd.read_csv(RESULTS/"validation_forecasting_metrics.csv"); opened=pd.read_csv(RESULTS/"validation_open_loop_metrics.csv"); rows=[]
    for model in ["P2_fixed","V1","V2","V3"]:
        def fm(scenario,h): return float(forecast[(forecast.model==model)&(forecast.scenario==scenario)&(forecast.scope=="endpoint")&(forecast.horizon_minutes==h)&(forecast.aggregation=="patient_macro")].mae_mg_dl.iloc[0])
        def om(h): return float(opened[(opened.model==model)&(opened.scope=="trajectory")&(opened.horizon_hours==h)&(opened.aggregation=="patient_macro")].mae_mg_dl.iloc[0])
        rows.append({"model":model,"known_120_mae":fm("known_future_inputs",120),"deployment_120_mae":fm("deployment_no_new_events",120),"open_24_mae":om(24),"open_48_mae":om(48)})
    primary=pd.DataFrame(rows); reference=primary[primary.model=="P2_fixed"].iloc[0]
    for metric in ["known_120_mae","deployment_120_mae","open_24_mae","open_48_mae"]: primary[metric.replace("_mae","_improvement")]=reference[metric]-primary[metric]
    primary.to_csv(RESULTS/"validation_primary_summary.csv",index=False)

    patient_f=pd.read_csv(RESULTS/"validation_patient_forecasting_metrics.csv"); patient_o=pd.read_csv(RESULTS/"validation_patient_open_loop_metrics.csv")
    def patient_values(model):
        result=pd.DataFrame({"patient_id":sorted(patient_f.patient_id.unique())})
        for label,table,filters in [("known_120",patient_f,{"scenario":"known_future_inputs","scope":"endpoint","horizon_minutes":120}),("deployment_120",patient_f,{"scenario":"deployment_no_new_events","scope":"endpoint","horizon_minutes":120}),("open_24",patient_o,{"scope":"trajectory","horizon_hours":24}),("open_48",patient_o,{"scope":"trajectory","horizon_hours":48})]:
            part=table[table.model==model]
            for key,value in filters.items(): part=part[part[key]==value]
            result[label]=result.patient_id.map(part.set_index("patient_id").mae_mg_dl)
        return result
    p2=patient_values("P2_fixed"); selected=patient_values("V2"); patient=selected[["patient_id"]].copy()
    for metric in WEIGHTS: patient[metric+"_relative_improvement"]=(p2[metric]-selected[metric])/p2[metric]
    patient["weighted_score"]=sum(WEIGHTS[k]*patient[k+"_relative_improvement"] for k in WEIGHTS); patient.to_csv(RESULTS/"validation_selected_patient_scores.csv",index=False)

    classification=pd.read_csv(RESULTS/"validation_classification_metrics.csv"); duration=pd.read_csv(RESULTS/"validation_duration_event_metrics.csv")
    def event(model,metric): return float(classification[(classification.model==model)&(classification.scenario=="deployment_no_new_events")&(classification.horizon_minutes==120)&(classification.event=="hypoglycemia")&(classification.aggregation=="pooled")][metric].iloc[0])
    def alerts(model): return float(duration[(duration.model==model)&(duration.scenario=="deployment")&(duration.aggregation=="pooled")].false_alerts_per_patient_day.iloc[0])
    p2row=primary[primary.model=="P2_fixed"].iloc[0]; v2row=primary[primary.model=="V2"].iloc[0]; positive=patient.weighted_score.clip(lower=0); random=pd.read_csv(RESULTS/"validation_randomized_clock_controls.csv"); random=random[random.family=="V2"]
    def short(model, scenario, horizon):
        return float(forecast[(forecast.model==model)&(forecast.scenario==scenario)&(forecast.scope=="endpoint")&(forecast.horizon_minutes==horizon)&(forecast.aggregation=="patient_macro")].mae_mg_dl.iloc[0])
    stability=pd.read_csv(ROOT.parent/"phase_7_time_varying"/"results"/"numerical_stability.csv"); v2_stability=stability[stability.model=="V2"].iloc[0]
    short_deteriorations=[short("V2", scenario, horizon)-short("P2_fixed", scenario, horizon) for scenario in ["known_future_inputs","deployment_no_new_events"] for horizon in [30,60]]
    acceptance={"deployment_120_improvement_at_least_0_5":p2row.deployment_120_mae-v2row.deployment_120_mae>=.5,"open_24_improvement_at_least_1":p2row.open_24_mae-v2row.open_24_mae>=1,"open_48_improvement_at_least_1":p2row.open_48_mae-v2row.open_48_mae>=1,"short_horizon_deterioration_below_0_5":max(short_deteriorations)<.5,"hypoglycemia_precision_deterioration_below_0_05":event("V2","precision")-event("P2_fixed","precision")>-.05,"hypoglycemia_f1_deterioration_below_0_05":event("V2","f1")-event("P2_fixed","f1")>-.05,"false_alert_increase_below_0_25":alerts("V2")-alerts("P2_fixed")<.25,"improved_patient_fraction_at_least_0_6":(patient.weighted_score>0).mean()>=.6,"single_patient_positive_gain_fraction_at_most_0_5":positive.max()/positive.sum()<=.5,"aligned_wins_all_randomized_controls":bool((random.aligned_minus_randomized>0).all()),"zero_numerical_failures":bool(v2_stability["finite"] and v2_stability.physiological_bound_saturation==0),"development_robustness_pass":json.loads((RESULTS/"development_acceptance.json").read_text())["development_robustness_pass"]}
    acceptance={k:bool(v) for k,v in acceptance.items()}; acceptance["all_phase_7_1_acceptance_pass"]=all(acceptance.values()); (RESULTS/"validation_acceptance.json").write_text(json.dumps(acceptance,indent=2)+"\n")
    answers={"v3_consistently_better_than_p2_fixed":False,"v3_outperforms_v1_and_v2_on_exposed_validation_primary_metrics":True,"v3_outperforms_v1_and_v2_on_development_composite":False,"v3_hypoglycemia_improvement_generalizes_beyond_child_003":False,"v3_temporal_profiles_stable_across_seven_day_periods":False,"phase_8_candidate":"P2_fixed","reason":"No temporal configuration achieved positive robust development score; selected V2/R2 failed development robustness and validation 48-hour threshold."}; (RESULTS/"explicit_answers.json").write_text(json.dumps(answers,indent=2)+"\n")
    print(primary.to_string(index=False)); print(json.dumps(acceptance,indent=2))
if __name__=="__main__": main()
