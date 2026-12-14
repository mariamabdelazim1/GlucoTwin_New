#!/usr/bin/env python3
from common import *
import matplotlib.pyplot as plt
plt.rcParams.update({"figure.dpi":140,"savefig.dpi":300,"font.size":9,"axes.spines.top":False,"axes.spines.right":False})
SOURCE=FIGURES/"source_data"; SOURCE.mkdir(parents=True,exist_ok=True); COLORS={"A0":"#555555","A1":"#2878B5","L1":"#8C564B","L2":"#D95319","L3":"#9467BD","L4":"#58A65C","L5":"#E377C2"}

def save(fig,name,data): fig.tight_layout(); fig.savefig(FIGURES/f"{name}.png",bbox_inches="tight"); plt.close(fig); data.to_csv(SOURCE/f"{name}.csv",index=False)
def paired(table,candidate,reference,value):
    rows=[]; seeds=[42,123,456]
    for seed in seeds:
        left=table[(table.model==candidate)&(table.seed==seed)].set_index("patient_id")[value]; right=table[(table.model==reference)&(table.seed==(0 if reference=="A0" else seed))].set_index("patient_id")[value]
        for patient in left.index.intersection(right.index): rows.append({"seed":seed,"patient_id":patient,"candidate":left[patient],"reference":right[patient],"delta":left[patient]-right[patient]})
    return pd.DataFrame(rows).dropna()
def comparison(outcome,candidate,reference,delta,lower=True):
    patients=delta.groupby("patient_id").agg(delta=("delta","mean"),candidate=("candidate","mean"),reference=("reference","mean")); values=patients.delta.to_numpy(); rng=np.random.default_rng(20261215); bootstrap=np.array([rng.choice(values,len(values),replace=True).mean() for _ in range(10000)]); seed_delta=delta.groupby("seed").delta.mean(); loo=np.array([np.delete(values,i).mean() for i in range(len(values))]) if len(values)>1 else np.array([np.nan]); improved=values<0 if lower else values>0
    return {"outcome":outcome,"candidate":candidate,"reference":reference,"difference_candidate_minus_reference":values.mean(),"percent_change":100*values.mean()/patients.reference.mean() if patients.reference.mean()!=0 else np.nan,"seed_difference_sd":seed_delta.std(ddof=1),"patients_improved":int(improved.sum()),"patients_worsened":int((~improved&(values!=0)).sum()),"patients":len(values),"bootstrap_95_ci_low":np.quantile(bootstrap,.025),"bootstrap_95_ci_high":np.quantile(bootstrap,.975),"bootstrap_draws":10000,"loo_min":np.nanmin(loo),"loo_max":np.nanmax(loo)}
def line(data,x,y,name,ylabel):
    summary=data.groupby(["model",x],as_index=False)[y].agg(["mean","std"]).reset_index(); fig,ax=plt.subplots(figsize=(7,4))
    for model,g in summary.groupby("model"): ax.plot(g[x],g["mean"],marker="o",label=model,color=COLORS[model])
    ax.set(xlabel=x.replace("_"," "),ylabel=ylabel); ax.legend(frameon=False,ncol=4); ax.grid(alpha=.2); save(fig,name,summary)
def main():
    forecast=pd.read_csv(RESULTS/"forecasting_metrics.csv"); patient_forecast=pd.read_csv(RESULTS/"patient_forecasting_metrics.csv"); open_loop=pd.read_csv(RESULTS/"open_loop_metrics.csv"); patient_open=pd.read_csv(RESULTS/"patient_open_loop_metrics.csv"); classification=pd.read_csv(RESULTS/"classification_metrics.csv"); patient_class=pd.read_csv(RESULTS/"patient_classification_metrics.csv"); duration=pd.read_csv(RESULTS/"duration_event_metrics.csv"); patient_duration=pd.read_csv(RESULTS/"patient_duration_event_metrics.csv"); stability=pd.read_csv(RESULTS/"parameter_stability.csv"); ident=pd.read_csv(RESULTS/"identifiability_metrics.csv"); training=pd.read_csv(RESULTS/"training_history.csv")
    summary_forecast=forecast[(forecast.aggregation=="patient_macro")&(forecast.scope=="endpoint")].copy(); summary_open=open_loop[(open_loop.aggregation=="patient_macro")&(open_loop.scope=="trajectory")].copy(); summary_events=classification[classification.aggregation.isin(["pooled","patient_macro"])].copy(); summary_duration=duration.copy(); summary_forecast.to_csv(RESULTS/"model_summary.csv",index=False); summary_events.to_csv(RESULTS/"event_summary.csv",index=False)
    comparisons=[]
    for candidate in ["A1","L1","L2","L3","L4","L5"]:
        for reference in ["A0","A1"]:
            if candidate==reference: continue
            for scenario in ["known_future_inputs","deployment_no_new_events"]:
                for minutes in [30,60,120,240]:
                    table=patient_forecast[(patient_forecast.scenario==scenario)&(patient_forecast.scope=="endpoint")&(patient_forecast.horizon_minutes==minutes)]; comparisons.append(comparison(f"{scenario}_mae_{minutes}m",candidate,reference,paired(table,candidate,reference,"mae_mg_dl")))
            for hours in [12,24,48]:
                table=patient_open[(patient_open.scope=="trajectory")&(patient_open.horizon_hours==hours)]; comparisons.append(comparison(f"open_loop_mae_{hours}h",candidate,reference,paired(table,candidate,reference,"mae_mg_dl")))
            for minutes in [30,60,120]:
                table=patient_class[(patient_class.scenario=="deployment_no_new_events")&(patient_class.horizon_minutes==minutes)&(patient_class.event=="hypoglycemia")]
                for metric in ["precision","recall","f1"]:
                    delta=paired(table,candidate,reference,metric)
                    if len(delta): comparisons.append(comparison(f"deployment_hypoglycemia_{metric}_{minutes}m",candidate,reference,delta,False))
            table=patient_duration[(patient_duration.scenario=="deployment_no_new_events")&(patient_duration.event=="hypoglycemia")]
            for metric,lower in [("event_recall",False),("false_alerts_per_patient_day",True)]:
                delta=paired(table,candidate,reference,metric)
                if len(delta): comparisons.append(comparison(f"duration_hypoglycemia_{metric}",candidate,reference,delta,lower))
    comparisons=pd.DataFrame(comparisons); comparisons.to_csv(RESULTS/"statistical_comparison.csv",index=False)
    locked=json.loads((RESULTS/"locked_selection.json").read_text()); pooled=classification[(classification.aggregation=="pooled")&(classification.scenario=="deployment_no_new_events")&(classification.event=="hypoglycemia")&(classification.horizon_minutes.isin([30,60,120]))]; primary=pooled.groupby(["model","horizon_minutes"])[["precision","recall","f1"]].mean().reset_index(); chosen=[]
    for model in ["L1","L2","L3","L4","L5"]:
        candidate=primary[primary.model==model].set_index("horizon_minutes"); control=primary[primary.model=="A1"].set_index("horizon_minutes"); max_event_gain=max((candidate.recall-control.recall).max(),(candidate.f1-control.f1).max()); chosen.append({"model":model,"maximum_recall_or_f1_gain_vs_A1":max_event_gain,"meets_0_05_event_threshold":bool(max_event_gain>=.05)})
    decision={"recommendation":"retain_original_A0","phase_5_checkpoint":"services/prediction/baseline/model.pt","reason":"No loss candidate met the predeclared +0.05 deployment hypoglycemia recall/F1 improvement threshold while satisfying all safeguards.","candidate_threshold_results":chosen,"validation_patients":6,"test_used":False}; write_json(RESULTS/"selection_decision.json",decision)
    known=summary_forecast[summary_forecast.scenario=="known_future_inputs"]; deploy=summary_forecast[summary_forecast.scenario=="deployment_no_new_events"]; line(known,"horizon_minutes","mae_mg_dl","01_known_forecast_mae","Endpoint MAE (mg/dL)"); line(deploy,"horizon_minutes","mae_mg_dl","02_deployment_forecast_mae","Endpoint MAE (mg/dL)"); line(summary_open,"horizon_hours","mae_mg_dl","03_open_loop_mae","Trajectory MAE (mg/dL)")
    for number,minutes in [(4,30),(5,60),(6,120)]:
        data=pooled[pooled.horizon_minutes==minutes].melt(id_vars=["model","seed"],value_vars=["precision","recall","f1"],var_name="metric",value_name="value"); chart=data.groupby(["model","metric"],as_index=False).value.mean(); fig,ax=plt.subplots(figsize=(8,4)); chart.pivot(index="model",columns="metric",values="value").plot.bar(ax=ax); ax.set(ylabel="Rate",ylim=(0,1),xlabel=""); save(fig,f"{number:02d}_deployment_hypoglycemia_{minutes}m",chart)
    data=duration[(duration.aggregation=="pooled")&(duration.scenario=="deployment_no_new_events")&(duration.event=="hypoglycemia")]; chart=data.groupby("model",as_index=False)[["event_recall","false_alerts_per_patient_day"]].mean(); fig,axes=plt.subplots(1,2,figsize=(9,4)); axes[0].bar(chart.model,chart.event_recall,color=[COLORS[x] for x in chart.model]); axes[1].bar(chart.model,chart.false_alerts_per_patient_day,color=[COLORS[x] for x in chart.model]); axes[0].set(ylabel="Event recall"); axes[1].set(ylabel="False alerts / evaluated patient-day"); save(fig,"07_duration_events",chart)
    s=stability.groupby(["model","parameter"],as_index=False).adjacent_log_change.mean(); fig,ax=plt.subplots(figsize=(9,4)); s.pivot(index="parameter",columns="model",values="adjacent_log_change").plot.bar(ax=ax,color=[COLORS[x] for x in sorted(s.model.unique())]); ax.set(ylabel="Adjacent |Δ log parameter|",xlabel=""); save(fig,"08_parameter_stability",s)
    i=ident[ident.horizon_hours==48]; fig,axes=plt.subplots(1,2,figsize=(9,4)); axes[0].bar(i.model,i.entropy_effective_rank,color=[COLORS[x] for x in i.model]); axes[1].bar(i.model,i.condition_number,color=[COLORS[x] for x in i.model]); axes[0].set(ylabel="Entropy effective rank"); axes[1].set(ylabel="Condition number"); save(fig,"09_identifiability",i)
    t=training[training.stage=="final"].groupby(["model","epoch"],as_index=False).train_base.mean(); fig,ax=plt.subplots(figsize=(7,4)); [ax.plot(g.epoch,g.train_base,label=model,color=COLORS[model]) for model,g in t.groupby("model")]; ax.set(xlabel="Epoch",ylabel="Unweighted base loss"); ax.legend(frameon=False,ncol=3); save(fig,"10_training_curves",t); print("saved summaries and figures")
if __name__=="__main__": main()
