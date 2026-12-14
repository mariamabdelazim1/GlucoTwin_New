#!/usr/bin/env python3
"""Patient-level matched comparisons, seed aggregation, recommendations, and plots."""
from common import *
import matplotlib.pyplot as plt
import seaborn as sns

def bootstrap(values,seed=42,n=5000):
    values=np.asarray(values,float);rng=np.random.default_rng(seed);samples=values[rng.integers(0,len(values),(n,len(values)))].mean(1)
    return np.percentile(samples,[2.5,97.5]).tolist()

def main():
    f=pd.read_csv(RESULTS/"forecasting_metrics.csv");pf=pd.read_csv(RESULTS/"patient_forecasting_metrics.csv");o=pd.read_csv(RESULTS/"open_loop_metrics.csv");po=pd.read_csv(RESULTS/"patient_open_loop_metrics.csv");g=pd.read_csv(RESULTS/"glucose_range_metrics.csv");stability=pd.read_csv(RESULTS/"parameter_stability.csv");ident=pd.read_csv(RESULTS/"identifiability_metrics.csv")
    primary=[];comparisons=[]
    forecast_macro=pf[(pf.scenario=="known_future_inputs")&(pf.scope=="endpoint")].groupby(["model","seed","horizon_minutes"]).mae_mg_dl.mean().reset_index()
    for model,group in forecast_macro.groupby("model"):
        seeds=group.seed.nunique();row={"model":model,"seeds":seeds}
        for h in [30,60,120,240]:row[f"forecast_{h}min_mae_mean"]=group[group.horizon_minutes==h].mae_mg_dl.mean();row[f"forecast_{h}min_mae_sd"]=group[group.horizon_minutes==h].mae_mg_dl.std(ddof=1) if seeds>1 else np.nan
        og=o[(o.model==model)&(o.scope=="trajectory")]
        for h in [12,24,48]:row[f"open_{h}h_mae_mean"]=og[og.horizon_hours==h].mae_mg_dl.mean();row[f"open_{h}h_mae_sd"]=og[og.horizon_hours==h].mae_mg_dl.std(ddof=1) if seeds>1 else np.nan
        primary.append(row)
    summary=pd.DataFrame(primary);summary.to_csv(RESULTS/"model_summary.csv",index=False)
    # Seed-average patient unit differences against A0 and A1.
    for outcome,source,hcol,horizon in [("forecast_120m",pf,"horizon_minutes",120),("open_24h",po,"horizon_hours",24),("open_48h",po,"horizon_hours",48)]:
        subset=source[source[hcol]==horizon].copy()
        if outcome.startswith("forecast"):subset=subset[(subset.scenario=="known_future_inputs")&(subset.scope=="endpoint")]
        else:subset=subset[subset.scope=="trajectory"]
        patient=subset.groupby(["model","patient_id"]).mae_mg_dl.mean().reset_index()
        for model in patient.model.unique():
            for reference in ["A0","A1"]:
                if model==reference:continue
                merged=patient[patient.model==model].merge(patient[patient.model==reference],on="patient_id",suffixes=("_candidate","_reference"));delta=merged.mae_mg_dl_candidate-merged.mae_mg_dl_reference;lo,hi=bootstrap(delta)
                comparisons.append({"model":model,"reference":reference,"outcome":outcome,"patients":len(delta),"mean_delta_mae_mg_dl":delta.mean(),"percent_change":100*delta.mean()/merged.mae_mg_dl_reference.mean(),"patients_improved":int((delta<0).sum()),"patients_worsened":int((delta>0).sum()),"bootstrap_ci95_low":lo,"bootstrap_ci95_high":hi,"leave_one_patient_out_min":min(np.delete(delta.to_numpy(),i).mean() for i in range(len(delta))),"leave_one_patient_out_max":max(np.delete(delta.to_numpy(),i).mean() for i in range(len(delta)))})
    comparison=pd.DataFrame(comparisons);comparison.to_csv(RESULTS/"statistical_comparison.csv",index=False)
    # Event summary at 120 minutes, known inputs, averaged across seeds.
    event_source=g[(g.scenario=="known_future_inputs")&(g.horizon_minutes==120)&g.stratum.isin(["hypoglycemia","hyperglycemia"])]
    event_rows=[]
    for (model,stratum),group in event_source.groupby(["model","stratum"]):
        row={"model":model,"event":stratum,"seeds":group.seed.nunique()}
        for metric_name in ["precision","recall","specificity","f1"]:
            row[metric_name+"_mean"]=group[metric_name].mean();row[metric_name+"_sd"]=group[metric_name].std(ddof=1) if len(group)>1 else np.nan
        event_rows.append(row)
    pd.DataFrame(event_rows).to_csv(RESULTS/"event_summary.csv",index=False)
    # Evidence-based recommendation; locked B2 compared to A1 and A0.
    b2=comparison[(comparison.model=="B2")];c=comparison[(comparison.model=="C")];d=comparison[(comparison.model=="D1")]
    recommendations=pd.DataFrame([
        {"candidate":"A0","decision":"retain production baseline","reason":"No experimental candidate delivered consistent material improvement across primary outcomes and patients."},
        {"candidate":"B2","decision":"research-equivalent, do not promote","reason":"Weak-direction penalty selected on development but validation performance is effectively identical to matched A1; it does not add observational information."},
        {"candidate":"B1/B3","decision":"follow-up only","reason":"Single-seed validation is slightly better, but these were not the locked development winner and lack three-seed confirmation."},
        {"candidate":"C","decision":"reject pure five-output architecture","reason":"Shared SI worsened short- and long-horizon validation accuracy despite reducing intrinsic coordinate count."},
        {"candidate":"D1","decision":"do not promote","reason":"Residual flexibility did not recover A1 accuracy in four training epochs and introduced seed variability without a compensating validation benefit."},
    ]);recommendations.to_csv(RESULTS/"model_recommendations.csv",index=False)
    sns.set_theme(style="whitegrid",context="talk")
    def save(name):plt.tight_layout();plt.savefig(FIGURES/name,dpi=220,bbox_inches="tight");plt.close()
    shortlisted=["A0","A1","B2","C","D1"]
    x=f[(f.scenario=="known_future_inputs")&(f.scope=="endpoint")&f.model.isin(shortlisted)];plt.figure(figsize=(10,6));sns.lineplot(x,x="horizon_minutes",y="mae_mg_dl",hue="model",marker="o",errorbar="sd");plt.ylabel("Endpoint MAE (mg/dL)");save("mae_vs_forecast_horizon.png")
    plt.figure(figsize=(10,6));sns.lineplot(x,x="horizon_minutes",y="rmse_mg_dl",hue="model",marker="o",errorbar="sd");plt.ylabel("Endpoint RMSE (mg/dL)");save("rmse_vs_forecast_horizon.png")
    x=o[(o.scope=="trajectory")&o.model.isin(shortlisted)];plt.figure(figsize=(10,6));sns.lineplot(x,x="horizon_hours",y="mae_mg_dl",hue="model",marker="o",errorbar="sd");plt.ylabel("Open-loop trajectory MAE (mg/dL)");save("open_loop_error_growth.png")
    x=pd.read_csv(RESULTS/"training_history.csv");plt.figure(figsize=(11,6));sns.lineplot(x[x.stage=="final"],x="epoch",y="train_forecast",hue="model",style="seed",markers=True);save("training_loss_curves.png")
    plt.figure(figsize=(11,6));components=x[x.stage=="final"].groupby(["model","epoch"])[["train_forecast","train_population","train_weak","train_residual"]].mean().reset_index().melt(["model","epoch"]);sns.lineplot(components,x="epoch",y="value",hue="variable",style="model");plt.yscale("symlog",linthresh=.01);save("loss_components.png")
    p=pf[(pf.scenario=="known_future_inputs")&(pf.horizon_minutes==120)&pf.model.isin(shortlisted)].groupby(["model","patient_id"]).mae_mg_dl.mean().reset_index();base=p[p.model=="A0"][["patient_id","mae_mg_dl"]].rename(columns={"mae_mg_dl":"base"});p=p.merge(base);p["improvement"]=p.base-p.mae_mg_dl;plt.figure(figsize=(12,6));sns.barplot(p[p.model!="A0"],x="patient_id",y="improvement",hue="model");plt.xticks(rotation=30);save("per_patient_improvements.png")
    s=pd.read_csv(RESULTS/"parameter_distributions.csv");plt.figure(figsize=(12,6));sns.barplot(s[s.model.isin(shortlisted)],x="parameter",y="within_to_between_ratio",hue="model");save("parameter_stability_comparison.png")
    sh=pd.read_parquet(CACHE/"shared_si_rows.parquet");plt.figure(figsize=(9,6));sns.histplot(sh[sh.model.isin(["C","D1"])],x="shared_log_multiplier",hue="model",element="step",stat="density",common_norm=False);save("si_multiplier_distributions.png")
    residual=sh[sh.model=="D1"][["si_residual_1","si_residual_2","si_residual_3"]].melt();plt.figure(figsize=(9,6));sns.histplot(residual,x="value",hue="variable",element="step");save("si_residual_distributions.png")
    ii=ident[(ident.coordinate_space=="actual_model_coordinates")&ident.model.isin(shortlisted)];plt.figure(figsize=(10,6));sns.lineplot(ii,x="horizon_hours",y="entropy_effective_rank",hue="model",marker="o");save("effective_rank_comparison.png")
    plt.figure(figsize=(10,6));sns.lineplot(ii,x="horizon_hours",y="condition_number",hue="model",marker="o");plt.yscale("log");save("information_condition_comparison.png")
    comp=pd.read_csv(RESULTS/"parameter_compensation.csv");plt.figure(figsize=(12,6));sns.barplot(comp,x="pair",y="physical_parameter_space_mean_abs_48h_change",hue="model");plt.xticks(rotation=25);save("parameter_compensation.png")
    ev=g[(g.scenario=="known_future_inputs")&(g.horizon_minutes==120)&(g.stratum=="hypoglycemia")&g.model.isin(shortlisted)];plt.figure(figsize=(9,6));sns.barplot(ev,x="model",y="recall",errorbar="sd");save("hypoglycemia_recall.png")
    hp=g[(g.scenario=="known_future_inputs")&(g.horizon_minutes==120)&(g.stratum=="hyperglycemia")&g.model.isin(shortlisted)];plt.figure(figsize=(9,6));sns.barplot(hp,x="model",y="recall",errorbar="sd");save("hyperglycemia_recall.png")
    hs=pd.read_csv(RESULTS/"hyperparameter_search.csv");plt.figure(figsize=(9,6));sns.scatterplot(hs,x="lambda_population",y="best_selection_total",hue="model",style="model",s=150);plt.xscale("symlog",linthresh=1e-5);save("regularization_strength_accuracy.png")
    pareto=summary.copy();plt.figure(figsize=(9,6));sns.scatterplot(pareto,x="forecast_120min_mae_mean",y="open_48h_mae_mean",hue="model",s=180);save("short_long_pareto.png")
    seeds=f[(f.scenario=="known_future_inputs")&(f.scope=="endpoint")&(f.horizon_minutes==120)&f.model.isin(["A1","B2","C","D1"])];plt.figure(figsize=(9,6));sns.pointplot(seeds,x="model",y="mae_mg_dl",hue="seed",dodge=.3);save("training_seed_variability.png")
    corr=pd.read_csv(RESULTS/"parameter_correlations.csv");matrix=corr[(corr.model=="A1")&(corr.seed==42)&(corr.scope=="patient_centered")&(corr.method=="pearson")].pivot(index="parameter_1",columns="parameter_2",values="correlation");plt.figure(figsize=(8,7));sns.heatmap(matrix,vmin=-1,vmax=1,cmap="vlag",annot=True,fmt=".2f");save("parameter_correlation_heatmap.png")
    dist=s[s.model.isin(shortlisted)];plt.figure(figsize=(12,6));sns.barplot(dist,x="parameter",y="between_patient_sd",hue="model");save("parameter_distribution_comparison.png")
    response=pd.read_csv(RESULTS/"simulator_response_checks.csv");plt.figure(figsize=(10,6));sns.barplot(response,x="model",y="mean_120min_response_mg_dl",hue="stimulus");save("simulator_response_checks.png")
    spectra=pd.read_csv(RESULTS/"information_spectra.csv");spectra=spectra[(spectra.horizon_hours==24)&spectra.model.isin(shortlisted)];plt.figure(figsize=(10,6));sns.lineplot(spectra,x="singular_index",y="relative_singular_value",hue="model",marker="o");plt.yscale("log");save("information_eigenvalue_spectra.png")
    predictions=np.load(CACHE/"validation_predictions.npz");actual=predictions["A0__0__forecast"][2];a0=predictions["A0__0__forecast"][0];score=np.abs(a0[:,23]-actual[:,23]);order=np.argsort(score);chosen=[order[len(order)//4],order[len(order)//2],order[3*len(order)//4]]
    fig,axes=plt.subplots(3,1,figsize=(11,10),sharex=True)
    for axis,index in zip(axes,chosen):
        axis.plot(np.arange(1,49)*5,actual[index],label="Observed",color="black",linewidth=2)
        for model,seed in [("A0",0),("B2",42),("C",42),("D1",42)]:axis.plot(np.arange(1,49)*5,predictions[f"{model}__{seed}__forecast"][0][index],label=model,alpha=.8)
        axis.set_ylabel("Glucose (mg/dL)")
    axes[0].legend(ncol=5);axes[-1].set_xlabel("Forecast horizon (minutes)");save("predicted_actual_representative_trajectories.png")
    # Baseline gate and source integrity.
    phase1=json.loads((PREDICTION/"research/phase_1_sensitivity/results/reproduction_check.json").read_text())
    write_json(RESULTS/"baseline_reproduction.json",{"phase1_exact_reproduction":phase1,"phase2_checkpoint_sha256":sha256(BASELINE),"phase2_dataset_sha256":sha256(DATASET),"production_checkpoint_unchanged":sha256(BASELINE)==EXPECTED_CHECKPOINT_SHA,"test_used":False})
if __name__=="__main__":main()
