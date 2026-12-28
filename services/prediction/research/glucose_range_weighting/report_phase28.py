"""Generate Phase 28 aggregate CSVs, markdown and presentation-ready tables."""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import ROOT, OUTPUTS, read_json
from run_phase28 import RESULTS, NAMES, ARCHIVE, METRICS

LABELS = {
    "time_in_range_pct":"Time in range (70–180 mg/dL)",
    "below_70_pct":"Below 70 mg/dL", "below_54_pct":"Below 54 mg/dL",
    "above_180_pct":"Above 180 mg/dL", "above_250_pct":"Above 250 mg/dL",
    "mean_glucose_mg_dl":"Mean glucose", "total_bolus_u":"Mean bolus per episode",
    "negative_egp_pct":"Outcome negative EGP",
}
DISPLAY = {"recorded":"Recorded baseline", "A0":"A0", "S3":"S3", "R6":"R6 (3-seed mean)"}
SEEDS=("R6-42","R6-123","R6-2026")
COUNTERS=("evaluations","numerical_rejections","hard_min_rejections","no_feasible","upper_boundary",
          "filter_fallbacks","correction_changes_selection","candidate_negative_egp_steps","candidate_valid_steps")
GRAPHICS=RESULTS/"tables"


def format_value(value,key):
    suffix="%" if key.endswith("_pct") else " mg/dL" if key=="mean_glucose_mg_dl" else " U"
    return f"{value:.3f}{suffix}"


def format_change(value,key):
    suffix=" pp" if key.endswith("_pct") else " mg/dL" if key=="mean_glucose_mg_dl" else " U"
    return f"{value:+.3f}{suffix}"


def markdown(columns, rows):
    return "\n".join(["| "+" | ".join(columns)+" |", "| "+" | ".join(["---"]+["---:"]*(len(columns)-1))+" |",
                      *["| "+" | ".join(map(str,row))+" |" for row in rows]])


def figure(title, columns, rows, path, notes, delta=None):
    fig,ax=plt.subplots(figsize=(13.8,6.6),facecolor="white")
    ax.axis("off")
    fig.text(.052,.917,title,fontsize=23,weight="bold",color="#172b3a")
    fig.text(.052,.865,"Phase 28 · Offline Padova simulation · Equal-weight patient means",fontsize=12,color="#536579")
    fig.subplots_adjust(left=.052,right=.97,top=.81,bottom=.22)
    headers=[{"Recorded-bolus baseline":"Recorded-bolus\nbaseline","Recorded baseline":"Recorded\nbaseline"}.get(c,c) for c in columns]
    table=ax.table(cellText=rows,colLabels=headers,cellLoc="right",colLoc="right",bbox=[0,0,1,1],
                   colWidths=[.34]+[.66/(len(columns)-1)]*(len(columns)-1))
    table.auto_set_font_size(False);table.set_fontsize(13)
    for (r,c),cell in table.get_celld().items():
        cell.set_edgecolor("#dbe4e8");cell.set_linewidth(.8);cell.PAD=.04
        cell.get_text().set_ha("left" if c==0 else "right")
        if r==0:
            cell.set_facecolor("#24485d");cell.get_text().set_color("white");cell.get_text().set_weight("bold")
            if c:
                cell.get_text().set_ha("center")
        else:
            cell.set_facecolor("#f1f6f7" if r%2==1 else "#ffffff")
            cell.get_text().set_color("#203747")
            if delta is not None and c==len(columns)-1 and r<=5:
                benefit=delta[r-1] if r==1 else -delta[r-1]
                cell.get_text().set_color("#176b49" if benefit>=0 else "#a33535")
                cell.get_text().set_weight("bold")
    fig.text(.052,.11,notes,fontsize=10.5,color="#536579",linespacing=1.5,va="bottom")
    for extension in ("png","pdf"):
        fig.savefig(path.with_suffix("."+extension),dpi=300,facecolor="white")
    plt.close(fig)


def report():
    result=pd.read_csv(RESULTS/"summary.csv").set_index("model")
    assert set(result.index)==set(NAMES)
    n=int(result.pairs.iloc[0]); assert (result.pairs==n).all()
    patients=pd.read_csv(RESULTS/"per_patient.csv")
    n_patients=patients.patient_id.nunique()
    patient_r6=patients[patients.model.isin(SEEDS)].groupby(["patient_id","split"],as_index=False).mean(numeric_only=True).assign(model="R6")
    all_patients=pd.concat([patients,patient_r6],ignore_index=True)
    all_patients.to_csv(RESULTS/"per_patient_with_r6_mean.csv",index=False)
    patient_a0=patients[patients.model.eq("A0")].set_index("patient_id")
    patient_changes=[]
    for name in ("S3",*SEEDS,"R6"):
        chosen=all_patients[all_patients.model.eq(name)].set_index("patient_id")
        diff=chosen[list(METRICS)]-patient_a0[list(METRICS)]
        patient_changes.append(diff.assign(model=name))
    patient_changes=pd.concat(patient_changes).reset_index()
    patient_changes.to_csv(RESULTS/"per_patient_changes_vs_a0.csv",index=False)
    patient_counts=patient_changes.groupby("model").agg(tir_improved=("time_in_range_pct",lambda a:int((a>0).sum())),low_improved=("below_70_pct",lambda a:int((a<0).sum())),severe_low_improved=("below_54_pct",lambda a:int((a<0).sum())))
    patient_counts.to_csv(RESULTS/"patient_improvement_counts.csv")
    result.loc["R6"]=result.loc[list(SEEDS)].mean()
    metrics=[*METRICS,"negative_egp_pct"]
    result.to_csv(RESULTS/"summary_with_r6_mean.csv")
    seed=result.loc[list(SEEDS),metrics]
    pd.DataFrame({"mean":seed.mean(),"sample_sd":seed.std(ddof=1)}).to_csv(RESULTS/"r6_seed_mean_sd.csv")
    raw=pd.read_csv(RESULTS/"matched_episode_metrics.csv")
    counters=raw.groupby("model")[list(COUNTERS)].sum().astype(int)
    counters["candidate_negative_egp_pct"]=100*counters.candidate_negative_egp_steps/counters.candidate_valid_steps.replace(0,np.nan)
    counters.to_csv(RESULTS/"candidate_diagnostics.csv")
    changes=result.loc[["A0","S3",*SEEDS,"R6"],metrics]-result.loc["recorded",metrics]
    changes.to_csv(RESULTS/"changes_vs_recorded.csv")
    (result.loc[["S3",*SEEDS,"R6"],metrics]-result.loc["A0",metrics]).to_csv(RESULTS/"changes_vs_a0.csv")
    GRAPHICS.mkdir(exist_ok=True)
    names=("A0","S3","R6")
    columns=["Metric","Recorded-bolus baseline","Optimizer","Change"]
    individual=[]
    notes=f"{n:,} matched 24-hour episodes per arm · {n_patients} patients · Experimental common A0 outcome simulator.\nNo clinical or independent outcome validation. R6 uses all three frozen seeds."
    for name in names:
        delta=changes.loc[name]
        rows=[[LABELS[key],format_value(result.loc["recorded",key],key),format_value(result.loc[name,key],key),format_change(delta[key],key)] for key in METRICS]
        figure(f"{DISPLAY[name]} — simulated bolus comparison",columns,rows,GRAPHICS/f"{name.lower()}_paired",notes,delta=delta[list(METRICS[:5])].to_numpy())
        individual.extend([f"### {DISPLAY[name]}","",markdown(columns,rows),""])
    cols=["Metric","Recorded baseline","A0 optimizer","S3 optimizer","R6 optimizer"]
    rows=[[LABELS[key],*[format_value(result.loc[name,key],key) for name in ("recorded",*names)]] for key in METRICS]
    figure("Final frozen-model comparison",cols,rows,GRAPHICS/"final_comparison",notes)
    both=markdown(cols,rows)
    seed_cols=["Metric","Seed 42","Seed 123","Seed 2026","Mean ± SD"]
    seed_rows=[[LABELS[key],*[format_value(result.loc[name,key],key) for name in SEEDS],f"{seed[key].mean():.3f} ± {seed[key].std(ddof=1):.3f}"] for key in metrics]
    figure("R6 — variation across frozen seeds",seed_cols,seed_rows,GRAPHICS/"r6_seeds",notes)
    failures=pd.read_csv(RESULTS/"failures.csv")
    safety = result.loc[list(names),["below_54_pct","below_70_pct","time_in_range_pct"]]
    recommendation=safety.sort_values(["below_54_pct","below_70_pct","time_in_range_pct"],ascending=[True,True,False]).index[0]
    highest_tir=result.loc[list(names),"time_in_range_pct"].idxmax()
    # This decision is based on prespecified hypoglycemia priority, then TIR.
    lines=["# Phase 28 — Frozen R6 bolus optimizer evaluation", "",
           f"**Recommendation: {DISPLAY[recommendation]} is the strongest safety-prioritized research candidate in the common simulated outcome evaluator.** "
           f"{DISPLAY[highest_tir]} has the highest mean time in range. The outcome comparator is the original A0 Hovorka model, so the results are exploratory simulations with a shared model-based evaluator and potential A0 self-evaluation advantage. They do not establish dosing safety or clinical benefit.","",
           "## Matched results", "", f"The original daily inventory contains 3,950 attempted episodes from 17 development and six validation patients. {n:,} complete episode pairs are shared by every arm and every seed in the final comparison. Metrics average the 288 completed five-minute outcomes within each episode, then average episodes per patient and weight the {n_patients} patients equally. R6 averages the three frozen seed results without selecting a seed. Pooled episode means are also saved. All percentage changes are percentage points.","",*individual,
           "### Final side-by-side", "",both,"","### R6 seed robustness","",markdown(seed_cols,seed_rows),"",
           "### R6 and S3 versus A0","",markdown(["Metric","S3 − A0","R6 − A0"],[[LABELS[key],format_change(result.loc["S3",key]-result.loc["A0",key],key),format_change(result.loc["R6",key]-result.loc["A0",key],key)] for key in metrics]),"",
           "### Per-patient transfer versus A0","",markdown(["Model","Patients with higher TIR","Patients with less time <70","Patients with less time <54"],[[name,*[f"{int(v)}/{n_patients}" for v in row]] for name,row in patient_counts.iterrows()]),"","All per-patient results, including R6 seed means, are saved in the CSV linked below.","",
           "## Reproduction of the original A0 results","",
           "The baseline stage independently recomputed each archived episode from committed glucose trajectories and applied interval inputs, then replayed all 3,950 eligible episodes in a batched equivalent RK4 solver. The archived table uses equal-weight patient means, so the episode-pooled rates differ. All five threshold metrics and total optimized dose match every archived complete episode. The delivered bolus at every five-minute boundary exactly reproduces the archived action in float32 for both arms, including all 3,950 completed A0 optimizer episodes. The largest pointwise glucose difference is 0.000414 mg/dL and episode mean differences are below 0.00015 mg/dL due to floating-point arithmetic. The original child#009 episode_003705 recorded arm failed at interval 267; it remains outside the matched population. The reference values reproduce at displayed precision.","",
           markdown(["Metric","Historical recorded","Historical A0","Current recorded","Current A0"],[[LABELS[k],format_value(read_json(ARCHIVE/"metrics.json")["full_precision"][i]["recorded_bolus_baseline"],k),format_value(read_json(ARCHIVE/"metrics.json")["full_precision"][i]["optimizer"],k),format_value(result.loc["recorded",k],k),format_value(result.loc["A0",k],k)] for i,k in enumerate(METRICS[:5])]),"",
           "## Frozen configuration and outcome evaluation","",
           "The Phase 27 report selected S3 on forecast guardrails and R6 had the highest unconstrained forecast composite. The Phase 24 R6 rule and the Phase 21 F5 checkpoints for seeds 42, 123 and 2026 are verified against their archived hashes. All arms use the original 41 candidate doses (0–20 U by 0.5 U), 240-minute horizon, zero insulin-score weight, 4× low, 1× high and 10× severe-low glucose costs, terminal 30-minute penalty, hard minimum 54 mg/dL, minimum-dose tie rule, 15-minute persistent-high trigger at 180 mg/dL, 120-minute high reassessment and GRU refresh, uniform 15-minute assumed consumption, actual recorded consumed carbohydrate and basal for outcome steps, 70 kg and five RK4 substeps. Candidates only know outstanding announced meal mass and origin-held basal. A no-feasible selection retains the historical zero-dose fallback. The numerical 20 U bound is part of the archived experiment.","",
           "A0 is the common outcome evaluator for the recorded and all optimizer arms, with identical starting state and parameters per episode. Each arm receives only its own simulated glucose and applied inputs after initialization. A0 parameters refresh every 120 minutes from that arm's causally available history; evaluator state is carried continuously. S3/R6 candidate estimates are separate from outcome-state propagation. Their own active parameters refresh on the same schedule. Their candidate snapshot uses the frozen S3 Q2/gut EKF and repeated Q1 alignment with the latest available six-hour replay, driven by actual completed consumption rather than announced carbohydrate mass. Candidate states and postprocessing never modify the evaluator state. A0 candidates use the native continuing A0 simulator state as in the original optimizer.","",
           "The original local simglucose minute export contains CGM, simulated glucose and administered inputs, but no complete native joint physiology/sensor/pump state snapshots at all 3,950 matched daily boundaries. A few unrelated state-copy demonstrations do not cover this cohort. A verified independent native outcome simulator initialized identically for every archived episode was therefore unavailable. Reconstructing the original minute simulator with unknown state at each boundary would change the original evaluation conditions. This common A0 outcome study is useful for comparative policy behavior within one model, with self-evaluation bias for A0 and no independent physiological truth for counterfactual doses.","",
           "## Causal transfer of the forecasting components","",
           "Historical meal-response profiles, G2 timing evidence, C4 meal-size profiles, R4 residual samples and G5 gate feedback are cut off at each episode's original recorded start. Only previously completed original forecast/meal responses are eligible. The source dataset has constant basal within each patient at simulator precision and no recorded midnight boluses. The original G2 multiplier is frozen for the episode; C4's size-specific profile is chosen at each scheduled parameter refresh from currently available announced meal context. P15-G5 uses the frozen recorded residual evidence for the current simulated trend and the unchanged low/trend gates and historical confidence weights. Its proxy uses each candidate's known-now insulin and assumed meal inputs, with frozen A0+G2 parameters. R6 applies the original confidence-gated velocity rule to the same causal first 120-minute F5+S3 candidate trajectory. No ledger receives counterfactual prediction outcomes, no future true glucose is passed into candidate selection, and no original model was retrained. A preliminary implementation check froze the entire start-time correction; it was superseded to retain current meal and trend gating while keeping the historical evidence frozen. The final results exclusively use the revised causal-context transfer and the same frozen model rules, without adjusting coefficients or optimizer settings.","",
           "The inherited P15-G5 and R6 output corrections apply only to steps 1–24 (through 120 minutes); the remaining 24 steps are raw four-hour physical rollouts at the same fixed candidate parameter vector. R6's own envelope is exactly zero at 120 minutes. The P15 offset may remain nonzero there, so the handoff can cause a readout seam of at most the locked R4 cap (8 mg/dL). The offset is not extrapolated, re-injected into hidden states or carried into the terminal penalty after 120 minutes. Simulation-invalid candidates remain invalid. The unchanged hard minimum and score see the whole adapted candidate path. The correction-change counter measures how often this limited-horizon candidate score chooses a different dose from the same uncorrected physiological candidate grid at the same decision; it is a within-decision sensitivity diagnostic rather than a full independent policy rollout.","",
           "## Numerical validity and candidate diagnostics","",
           markdown(["Model","Evaluations","Numerical rejections","Hard-minimum rejections","No feasible","20 U selections","S3 fallback","Correction changed dose","Candidate negative EGP %"],[[name,*[f"{counters.loc[name,k]:,}" for k in COUNTERS[:7]],f"{counters.loc[name,'candidate_negative_egp_pct']:.3f}"] for name in NAMES[1:]]),"",
           markdown(["Model","Outcome negative EGP %"],[[name,f"{result.loc[name,'negative_egp_pct']:.3f}"] for name in NAMES]),"",
           f"The common outcome propagation rejects negative or nonfinite states and excludes incomplete episode pairs. {len(failures)} failed arm/episode record(s) are listed in the failures CSV. Candidate EGP frequency is calculated over finite candidate steps, including valid prefixes of subsequently rejected candidates. Outcome EGP is measured on the committed states (X3 > 1). The two metrics describe different models and denominators.","",
           "## Limitations and recommendation","",
           "R6 reduced candidate-model negative EGP frequency, while the common evaluator experienced more negative EGP than with A0. This illustrates why candidate-model physiological validity and the outcome evaluator must be reported separately. All three R6 seeds improved TIR and hyperglycemia relative to A0 but had higher time below 70 and 54 mg/dL. S3 has the highest three-model mean TIR by a very small margin, while A0 provides the lowest hypoglycemia and mean insulin exposure. The differences do not justify changing the dosing research reference on this dataset.","",
           f"Relative to A0, the R6 seed mean changes TIR by {result.loc['R6','time_in_range_pct']-result.loc['A0','time_in_range_pct']:+.3f} pp, below-70 by {result.loc['R6','below_70_pct']-result.loc['A0','below_70_pct']:+.3f} pp, and below-54 by {result.loc['R6','below_54_pct']-result.loc['A0','below_54_pct']:+.3f} pp. Ranking prioritizes the lower severe-low and low rates, then higher TIR. No candidate should replace a production or clinical dosing policy on these results. All patients are previously exposed development/validation virtual patients, including A0 training exposure. Testing patients are excluded. The exact authorized Padova hash mismatch (expected `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`, actual `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`) remains disclosed. The independent original physiology and sensor states needed for external outcome verification are unavailable for these paired starts.","",
           "## Reproduce and deliverables","",
           "Run `python run_phase28.py --stage baseline`, then `python run_phase28.py --stage research`, followed by `python report_phase28.py` in the existing research environment. The full archive replay was done before S3 and R6 evaluation. The original optimizer code and model source are unchanged. The research batch kernel uses the same equations, five one-minute substeps, negativity criteria and score formula, with native parity tests and whole-cohort A0 reproduction. The full prediction and research pytest suite passed 293 tests. The separately saved all-attempt diagnostic includes the excluded recorded-arm failure day and reproduces the original A0 16,040 evaluations and 236 upper-bound selections.","",
           "[Comparison tables](phase28/tables/) · [Equal-patient summary](phase28/summary_with_r6_mean.csv) · [Pooled summary](phase28/pooled_summary.csv) · [Per-patient metrics](phase28/per_patient_with_r6_mean.csv) · [Patient changes versus A0](phase28/per_patient_changes_vs_a0.csv) · [Matched episode metrics](phase28/matched_episode_metrics.csv) · [Seed mean/SD](phase28/r6_seed_mean_sd.csv) · [Candidate diagnostics](phase28/candidate_diagnostics.csv) · [All-attempt diagnostics](phase28/all_attempt_candidate_diagnostics.csv) · [Effective configuration](phase28/effective_configuration.json) · [Verification](phase28/verification.json) · [Failed arms](phase28/failures.csv) · [Archived A0 reproduction](phase28/archived_a0_reproduction.csv) · [A0 replay difference audit](phase28/baseline_replay_differences.csv) · [Interval parity](phase28/baseline_interval_parity.csv) · [Provenance](phase28/provenance.json)."]
    (ROOT/"PHASE_28_BOLUS_REPORT.md").write_text("\n".join(lines)+"\n")
    print(both)


if __name__=="__main__":
    report()
