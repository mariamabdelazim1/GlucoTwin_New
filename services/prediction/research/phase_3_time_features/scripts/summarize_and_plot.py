#!/usr/bin/env python3
"""Create Phase 3 summaries, paired patient statistics, and publication figures."""
from common import *
import matplotlib.pyplot as plt

plt.rcParams.update({"figure.dpi": 140, "savefig.dpi": 300, "font.size": 9,
                     "axes.spines.top": False, "axes.spines.right": False})
SOURCE = FIGURES / "source_data"; SOURCE.mkdir(parents=True, exist_ok=True)
COLORS = {"A0": "#555555", "A1": "#2878B5", "T1": "#D95319", "T2": "#58A65C"}
COMPARISONS = [("A1", "A0"), ("T1", "A0"), ("T1", "A1"), ("T1", "T2"), ("T2", "A1")]


def savefig(fig, name, data):
    fig.tight_layout(); fig.savefig(FIGURES / f"{name}.png", bbox_inches="tight"); plt.close(fig)
    data.to_csv(SOURCE / f"{name}.csv", index=False)


def seed_patient_delta(table, candidate, reference, value="mae_mg_dl"):
    candidate_rows = table[table.model == candidate]
    reference_rows = table[table.model == reference]
    seeds = sorted(candidate_rows.seed.unique()) if candidate != "A0" else sorted(reference_rows.seed.unique())
    rows = []
    for seed in seeds:
        left = candidate_rows[candidate_rows.seed == (0 if candidate == "A0" else seed)].set_index("patient_id")[value]
        right = reference_rows[reference_rows.seed == (0 if reference == "A0" else seed)].set_index("patient_id")[value]
        for patient in left.index.intersection(right.index): rows.append({"seed": seed, "patient_id": patient, "candidate": left[patient], "reference": right[patient], "delta": left[patient]-right[patient]})
    return pd.DataFrame(rows).dropna()


def comparison_row(outcome, candidate, reference, delta, lower_is_better=True):
    patient = delta.groupby("patient_id").agg(delta=("delta", "mean"), candidate=("candidate", "mean"), reference=("reference", "mean"))
    seed_delta = delta.groupby("seed").delta.mean()
    rng = np.random.default_rng(20261215); values = patient.delta.to_numpy()
    bootstrap = np.array([rng.choice(values, len(values), replace=True).mean() for _ in range(10000)])
    loo = np.array([np.delete(values, i).mean() for i in range(len(values))]) if len(values) > 1 else np.array([np.nan])
    absolute = float(values.mean()); baseline = float(patient.reference.mean())
    improved = values < 0 if lower_is_better else values > 0
    worsened = values > 0 if lower_is_better else values < 0
    return {"outcome": outcome, "candidate": candidate, "reference": reference,
            "difference_candidate_minus_reference": absolute,
            "mae_difference_candidate_minus_reference": absolute,
            "percent_change": 100 * absolute / baseline, "seed_difference_sd": float(seed_delta.std(ddof=1)) if len(seed_delta)>1 else 0.,
            "patients_improved": int(improved.sum()), "patients_worsened": int(worsened.sum()), "patients_tied": int((values == 0).sum()),
            "bootstrap_95_ci_low": float(np.quantile(bootstrap, .025)), "bootstrap_95_ci_high": float(np.quantile(bootstrap, .975)),
            "bootstrap_draws": 10000, "loo_min_difference": float(loo.min()), "loo_max_difference": float(loo.max()),
            "loo_sign_consistent": bool(np.all(loo < 0) or np.all(loo > 0)), "patients": len(values)}


def line_plot(data, x, y, hue, name, xlabel, ylabel):
    summary = data.groupby([hue, x], as_index=False)[y].agg(["mean", "std"]).reset_index()
    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    for model, group in summary.groupby(hue):
        ax.plot(group[x], group["mean"], marker="o", label=model, color=COLORS.get(model))
        if group["std"].notna().any(): ax.fill_between(group[x], group["mean"]-group["std"].fillna(0), group["mean"]+group["std"].fillna(0), alpha=.13, color=COLORS.get(model))
    ax.set(xlabel=xlabel, ylabel=ylabel); ax.legend(frameon=False); ax.grid(alpha=.2)
    savefig(fig, name, summary)


def main():
    forecast = pd.read_csv(RESULTS / "forecasting_metrics.csv")
    patient_forecast = pd.read_csv(RESULTS / "patient_forecasting_metrics.csv")
    open_loop = pd.read_csv(RESULTS / "open_loop_metrics.csv")
    patient_open = pd.read_csv(RESULTS / "patient_open_loop_metrics.csv")
    ranges = pd.read_csv(RESULTS / "glucose_range_metrics.csv")
    blocks = pd.read_csv(RESULTS / "time_block_metrics.csv")
    hourly = pd.read_csv(RESULTS / "hourly_metrics.csv")
    parameters = pd.read_csv(RESULTS / "parameter_by_time.csv")
    stability = pd.read_csv(RESULTS / "parameter_stability.csv")
    ablation = pd.read_csv(RESULTS / "clock_ablation.csv")
    sweep = pd.read_csv(RESULTS / "clock_sweep.csv")
    training = pd.read_csv(RESULTS / "training_history.csv")

    model_summary = forecast[(forecast.aggregation == "patient_macro") & (forecast.scope == "endpoint")].copy()
    model_summary["outcome_type"] = "forecast_endpoint"; model_summary["horizon"] = model_summary.horizon_minutes.astype(str) + "m"
    opened = open_loop[(open_loop.aggregation == "patient_macro") & (open_loop.scope == "trajectory")].copy()
    opened["outcome_type"] = "open_loop_trajectory"; opened["scenario"] = "recorded_inputs_open_loop"; opened["horizon"] = opened.horizon_hours.astype(str) + "h"
    columns = ["model", "seed", "outcome_type", "scenario", "horizon", "mae_mg_dl", "rmse_mg_dl", "bias_mg_dl", "failure_rate"]
    pd.concat([model_summary[columns], opened[columns]], ignore_index=True).to_csv(RESULTS / "model_summary.csv", index=False)
    event = ranges[ranges.stratum.isin(["hypoglycemia", "hyperglycemia"])].groupby(["model", "scenario", "horizon_minutes", "stratum"], as_index=False).agg({"precision":["mean","std"], "recall":["mean","std"], "f1":["mean","std"], "true_positive":"mean", "false_positive":"mean", "false_negative":"mean", "true_negative":"mean"})
    event.columns = ["_".join(x).rstrip("_") for x in event.columns]; event.to_csv(RESULTS / "event_summary.csv", index=False)

    prediction_cache = np.load(CACHE / "predictions.npz"); forecast_records = pd.read_parquet(CACHE / "forecast_records.parquet")
    actual_target = prediction_cache["actual"][:, 23]; patient_events = []
    for model in ["A0", "A1", "T1", "T2"]:
        seeds = [0] if model == "A0" else [42, 123, 456]
        for seed in seeds:
            for scenario in ["known", "deployment"]:
                predicted = prediction_cache[f"{model}__{seed}__{scenario}"][:, 23]
                for patient, indexes in forecast_records.groupby("patient_id").groups.items():
                    idx=np.asarray(list(indexes)); target_patient=actual_target[idx]; predicted_patient=predicted[idx]
                    for label, truth, called in [("hypoglycemia",target_patient<70,predicted_patient<70),("hyperglycemia",target_patient>180,predicted_patient>180)]:
                        tp=(truth&called).sum(); fp=(~truth&called).sum(); fn=(truth&~called).sum(); tn=(~truth&~called).sum(); safe=lambda n,d:n/d if d else np.nan
                        precision=safe(tp,tp+fp); recall=safe(tp,tp+fn); f1=safe(2*precision*recall,precision+recall)
                        patient_events.append({"model":model,"seed":seed,"scenario":scenario,"horizon_minutes":120,"patient_id":patient,"event":label,"precision":precision,"recall":recall,"f1":f1,"specificity":safe(tn,tn+fp),"true_positive":tp,"false_positive":fp,"false_negative":fn,"true_negative":tn})
    patient_events=pd.DataFrame(patient_events); patient_events.to_csv(RESULTS/"patient_event_metrics.csv",index=False)

    comparisons = []
    for scenario in ["known_future_inputs", "deployment_no_new_events"]:
        for minutes in [5, 30, 60, 120, 240]:
            table = patient_forecast[(patient_forecast.scenario == scenario) & (patient_forecast.scope == "endpoint") & (patient_forecast.horizon_minutes == minutes)]
            for candidate, reference in COMPARISONS:
                comparisons.append(comparison_row(f"{scenario}_endpoint_{minutes}m", candidate, reference, seed_patient_delta(table, candidate, reference)))
    for hours in [2, 4, 6, 12, 24, 48]:
        table = patient_open[(patient_open.scope == "trajectory") & (patient_open.horizon_hours == hours)]
        for candidate, reference in COMPARISONS:
            comparisons.append(comparison_row(f"open_loop_trajectory_{hours}h", candidate, reference, seed_patient_delta(table, candidate, reference)))
    for scenario in ["known", "deployment"]:
        for event_name in ["hypoglycemia", "hyperglycemia"]:
            table=patient_events[(patient_events.scenario==scenario)&(patient_events.event==event_name)]
            for metric in ["precision","recall","f1"]:
                for candidate,reference in COMPARISONS:
                    delta=seed_patient_delta(table,candidate,reference,metric)
                    if len(delta): comparisons.append(comparison_row(f"{scenario}_120m_{event_name}_{metric}",candidate,reference,delta,False))
    pd.DataFrame(comparisons).to_csv(RESULTS / "statistical_comparison.csv", index=False)

    known = forecast[(forecast.aggregation == "patient_macro") & (forecast.scope == "endpoint") & (forecast.scenario == "known_future_inputs")]
    line_plot(known, "horizon_minutes", "mae_mg_dl", "model", "01_forecast_mae_vs_horizon", "Forecast horizon (minutes)", "Patient-macro endpoint MAE (mg/dL)")
    focus = known[known.horizon_minutes == 120]; fig, ax = plt.subplots(figsize=(5.5, 4)); summary=focus.groupby("model",as_index=False).mae_mg_dl.agg(["mean","std"]).reset_index(); ax.bar(summary.model,summary["mean"],yerr=summary["std"].fillna(0),color=[COLORS[x] for x in summary.model]); ax.set(ylabel="120-minute MAE (mg/dL)"); savefig(fig,"02_model_comparison",summary)
    scenario120 = forecast[(forecast.aggregation=="patient_macro")&(forecast.scope=="endpoint")&(forecast.horizon_minutes==120)]; summary=scenario120.groupby(["model","scenario"],as_index=False).mae_mg_dl.mean(); fig,ax=plt.subplots(figsize=(7,4)); summary.pivot(index="model",columns="scenario",values="mae_mg_dl").plot.bar(ax=ax); ax.set(ylabel="120-minute MAE (mg/dL)",xlabel=""); ax.legend(frameon=False); savefig(fig,"03_known_vs_deployment",summary)
    line_plot(opened, "horizon_hours", "mae_mg_dl", "model", "04_open_loop_mae", "Open-loop horizon (hours)", "Trajectory MAE (mg/dL)")
    h=hourly[(hourly.scenario=="known_future_inputs")&(hourly.horizon_minutes==120)&(hourly.time_basis=="target")]; line_plot(h,"hour","mae_mg_dl","model","05_error_by_hour","Target hour","Endpoint MAE (mg/dL)")
    b=blocks[(blocks.scenario=="known_future_inputs")&(blocks.horizon_minutes==120)&(blocks.time_basis=="target")&(blocks.condition=="all")]; summary=b.groupby(["model","time_block"],as_index=False).mae_mg_dl.mean(); fig,ax=plt.subplots(figsize=(8,4)); summary.pivot(index="time_block",columns="model",values="mae_mg_dl").plot.bar(ax=ax,color=[COLORS[x] for x in sorted(summary.model.unique())]); ax.set(ylabel="120-minute MAE (mg/dL)",xlabel="Target-time block"); ax.legend(frameon=False); savefig(fig,"06_error_by_time_block",summary)
    a=ablation[(ablation.scenario=="known_future_inputs")&(ablation.horizon_minutes==120)]; summary=a.groupby("variant",as_index=False).mae_mg_dl.agg(["mean","std"]).reset_index(); fig,ax=plt.subplots(figsize=(8,4)); ax.bar(summary.variant,summary["mean"],yerr=summary["std"],color="#D95319"); ax.tick_params(axis="x",rotation=30); ax.set(ylabel="T1 120-minute MAE (mg/dL)"); savefig(fig,"07_clock_shift_ablation",summary)
    for number,label in [(8,"hypoglycemia"),(9,"hyperglycemia")]:
        e=event[(event.scenario=="known_future_inputs")&(event.horizon_minutes==120)&(event.stratum==label)]; melted=e.melt(id_vars="model",value_vars=["precision_mean","recall_mean"],var_name="metric",value_name="value"); fig,ax=plt.subplots(figsize=(6,4)); melted.pivot(index="model",columns="metric",values="value").plot.bar(ax=ax); ax.set(ylabel="Rate",ylim=(0,1),xlabel=""); ax.legend(frameon=False); savefig(fig,f"{number:02d}_{label}_precision_recall",melted)
    p=parameters[parameters.parameter=="si1"].groupby(["model","hour"],as_index=False)["mean"].mean(); line_plot(p,"hour","mean","model","10_parameters_across_day","Hour","Mean si1")
    s=stability.groupby(["model","parameter"],as_index=False).adjacent_log_change.mean(); fig,ax=plt.subplots(figsize=(8,4)); s.pivot(index="parameter",columns="model",values="adjacent_log_change").plot.bar(ax=ax,color=[COLORS[x] for x in sorted(s.model.unique())]); ax.set(ylabel="Mean adjacent |Δ log parameter|",xlabel=""); ax.legend(frameon=False); savefig(fig,"11_parameter_stability",s)
    table=patient_forecast[(patient_forecast.scenario=="known_future_inputs")&(patient_forecast.scope=="endpoint")&(patient_forecast.horizon_minutes==120)]; d=seed_patient_delta(table,"T1","A1").groupby("patient_id",as_index=False).delta.mean(); fig,ax=plt.subplots(figsize=(7,4)); ax.bar(d.patient_id.astype(str),-d.delta,color=np.where(d.delta<0,"#58A65C","#C44E52")); ax.axhline(0,color="black",lw=.8); ax.set(ylabel="T1 improvement over A1 (mg/dL)",xlabel="Validation patient"); ax.tick_params(axis="x",rotation=30); savefig(fig,"12_per_patient_improvement",d)
    t=training[training.stage=="final"]; fig,ax=plt.subplots(figsize=(7,4)); summary=t.groupby(["model","epoch"],as_index=False)[["train_forecast","selection_forecast"]].mean(); [ax.plot(g.epoch,g.train_forecast,label=f"{m} train",color=COLORS[m]) for m,g in summary.groupby("model")]; [ax.plot(g.epoch,g.selection_forecast,label=f"{m} selection",color=COLORS[m],ls="--") for m,g in summary.groupby("model")]; ax.set(xlabel="Epoch",ylabel="Normalized forecast loss"); ax.legend(frameon=False,ncol=2); savefig(fig,"13_training_curves",summary)
    seed=known[known.horizon_minutes==120]; fig,ax=plt.subplots(figsize=(6,4)); [ax.scatter(g.model,g.mae_mg_dl,color=COLORS[m],label=m if i==0 else None) for m,g in seed.groupby("model") for i in [0]]; ax.set(ylabel="120-minute MAE (mg/dL)",xlabel=""); savefig(fig,"14_seed_variability",seed[["model","seed","mae_mg_dl"]])
    cache=np.load(CACHE/"predictions.npz"); rows=[]; actual=cache["long_actual"][0,:288]; rows.extend({"model":"Observed","hour":(i+1)/12,"glucose":v} for i,v in enumerate(actual));
    for model in ["A0","A1","T1","T2"]:
        seeds=[0] if model=="A0" else [42,123,456]; prediction=np.mean([cache[f"{model}__{seed}__open"][0,:288] for seed in seeds],axis=0); rows.extend({"model":model,"hour":(i+1)/12,"glucose":v} for i,v in enumerate(prediction))
    trajectory=pd.DataFrame(rows); fig,ax=plt.subplots(figsize=(8,4)); [ax.plot(g.hour,g.glucose,label=m,color="black" if m=="Observed" else COLORS[m],lw=1.8 if m=="Observed" else 1) for m,g in trajectory.groupby("model",sort=False)]; ax.set(xlabel="Hours after origin",ylabel="Glucose (mg/dL)"); ax.legend(frameon=False,ncol=5); savefig(fig,"15_representative_trajectory",trajectory)
    sw=sweep.groupby(["assigned_boundary_hour"],as_index=False)[["glucose_30m","glucose_60m","glucose_120m"]].mean(); fig,ax=plt.subplots(figsize=(7,4)); [ax.plot(sw.assigned_boundary_hour,sw[col],label=col.replace("glucose_", "")) for col in ["glucose_30m","glucose_60m","glucose_120m"]]; ax.set(xlabel="Assigned boundary hour",ylabel="Predicted glucose (mg/dL)"); ax.legend(title="Horizon",frameon=False); savefig(fig,"16_controlled_clock_sweep",sw)
    print("saved summaries, statistics, and 16 figures")


if __name__ == "__main__":
    main()
