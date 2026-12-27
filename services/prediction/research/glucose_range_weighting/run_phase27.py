"""Prelocked final validation and exploratory Padova retest; no model selection tuning."""
from __future__ import annotations

import argparse
from datetime import datetime,timezone

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

import phase7_reporting as phase7_report
import run_phase11 as phase11
import run_phase19_2 as phase192
import run_phase24 as phase24
from common import AUTHORIZED_DATASET_SHA,EXPECTED_DATASET_SHA,HORIZON_INDEX,OUTPUTS,REPO,ROOT,read_json,sha256,write_json
from phase2_reporting import aggregate_across_seeds
from phase6_reporting import curve_metric_rows
from phase25_forecasts import frozen_r6
from phase27_forecasts import MODELS,FIXED,reconstruct
from run_phase3 import SCENARIOS,SEEDS

PLAN=ROOT/"phase27_plan.json"
RESULTS=ROOT/"phase27"
VALIDATION_LOCK=RESULTS/"validation_selection_lock.json"
WORK=OUTPUTS/"phase27"
BASE="A0"
F5="F5+S3"
R6="P24-R6"
MEASURES=(*phase192.MEASURES,"balanced_mae","balanced_threshold_accuracy","bias","low_precision","high_precision",
          "low_f1","high_f1")
ARCHIVE_FIELDS=["n","low_n","normal_n","high_n","balanced_mae","balanced_threshold_accuracy",*phase192.MEASURES]


def verify_plan():
    commit=phase11.checked_commit(PLAN)
    plan=read_json(PLAN)
    for name,digest in plan["files"].items():
        if sha256(REPO/name)!=digest:
            raise ValueError(f"Changed locked Phase 27 dependency: {name}")
    return plan,commit


def begin_testing(plan_commit):
    validation_commit=phase11.checked_commit(VALIDATION_LOCK)
    lock=read_json(VALIDATION_LOCK)
    if lock["plan_sha256"]!=sha256(PLAN) or lock["plan_commit"]!=plan_commit or any(
            sha256(RESULTS/f"{name}")!=digest for name,digest in lock["files"].items()):
        raise ValueError("Validation selection artifacts changed before testing")
    marker=WORK/"testing_started.json"
    WORK.mkdir(exist_ok=True,parents=True)
    identity={"plan_commit":plan_commit,"plan_sha256":sha256(PLAN),
              "validation_lock_commit":validation_commit,"validation_lock_sha256":sha256(VALIDATION_LOCK)}
    attempts=[]
    if marker.exists():
        prior=read_json(marker)
        if any(prior[key]!=value for key,value in identity.items()):
            raise ValueError("Testing already started with a different selection lock")
        attempts=prior["attempts"]
    write_json(marker,{**identity,"attempts":[*attempts,datetime.now(timezone.utc).isoformat()]})
    return validation_commit


def with_precision(row):
    result=dict(row)
    for event in ("low","high"):
        fn=row[f"missed_{event}_count"]
        fp=row[f"false_{event}_count"]
        tp=row[f"{event}_n"]-fn
        tn=row["n"]-tp-fp-fn
        result.update({f"{event}_tp":tp,f"{event}_tn":tn,
                       f"{event}_precision":tp/(tp+fp) if tp+fp else np.nan,
                       f"{event}_f1":2.*tp/(2.*tp+fp+fn) if 2*tp+fp+fn else np.nan})
    return result


def archive_match(metrics,archive,names,identifier):
    keys=["experiment","seed","scenario","patient_id","scope","horizon_min"]
    prior=archive[archive.experiment.isin(names)].set_index(keys)[ARCHIVE_FIELDS].sort_index()
    current=metrics[metrics.experiment.isin(names)].set_index(keys)[ARCHIVE_FIELDS].sort_index()
    # Deterministic archived references are represented once, seed 42.
    current=current.loc[current.index.isin(prior.index)]
    pd.testing.assert_frame_equal(current,prior,rtol=1e-6,atol=1e-7,check_dtype=False)
    difference=(current-prior).abs()
    return difference.groupby(level=["experiment","scenario","scope","horizon_min"]).max().add_suffix("_max_abs_delta").reset_index().assign(archive=identifier)


def verify_archives(metrics,split):
    if split=="validation":
        archived=pd.read_csv(ROOT/"phase24/validation_metrics.csv")
        return archive_match(metrics,archived,MODELS,"phase24_validation")
    # Test archives are opened only after the two committed pretesting locks.
    phase20=pd.read_csv(ROOT/"phase20/testing_metrics.csv")
    phase196=pd.read_csv(ROOT/"phase19_6/testing_metrics.csv")
    phase155=pd.concat([pd.read_csv(ROOT/"phase15_5/pooled_metrics.csv"),
                        pd.read_csv(ROOT/"phase15_5/per_patient_metrics.csv")],ignore_index=True)
    phase105=pd.concat([pd.read_csv(ROOT/"phase10_5/forecast_by_seed.csv"),
                        pd.read_csv(ROOT/"phase10_5/patient_by_seed.csv")],ignore_index=True)
    return pd.concat([archive_match(metrics,phase20,FIXED,"phase20_testing"),
                      archive_match(metrics,phase196,("A0","C4","S3"),"phase19_6_testing"),
                      archive_match(metrics,phase155,("A0",),"phase15_5_testing"),
                      archive_match(metrics,phase105,("A0",),"phase10_5_testing")],ignore_index=True)


def physiological_rows(data,name,seed,mode,flags,invalid):
    patients={"all":slice(None),**data.records.groupby("patient_id").indices}
    for patient,ix in patients.items():
        for h,i in HORIZON_INDEX.items():
            values=flags[ix,:i+1]
            yield {"experiment":name,"seed":seed,"scenario":mode,"patient_id":patient,"horizon_min":h,
                   "windows":len(values),"boundaries":values.size,
                   "negative_egp_windows":int(values.any(axis=1).sum()),
                   "negative_egp_boundaries":int(values.sum()),"negative_egp_window_rate":values.any(axis=1).mean(),
                   "negative_egp_boundary_rate":values.mean(),"invalid_source_windows":int(invalid[ix].sum()),
                   "physiology_scope":"active source simulations" if name=="H2" else "frozen F5+S3 simulator" if name==R6 else "individual simulator"}


def paired(metrics):
    keys=["seed","scenario","patient_id","scope","horizon_min"]
    rows=[]
    for name in MODELS[1:]:
        current=metrics[metrics.experiment.eq(name)].set_index(keys)
        for ref in (BASE,F5):
            if name==ref:
                continue
            original=metrics[metrics.experiment.eq(ref)].set_index(keys)
            for idx,row in current.iterrows():
                previous=original.loc[idx]
                rows.append({"experiment":name,"reference":ref,**dict(zip(keys,idx,strict=True)),
                             **phase192.deltas(row,previous),
                             **{f"delta_{event}_precision":100.*(row[f"{event}_precision"]-previous[f"{event}_precision"])
                                for event in ("low","high")}})
    return pd.DataFrame(rows)


def strict_checks(changes,physiology):
    rows=[]
    physical=physiology.query("patient_id=='all' and horizon_min==120").set_index(["experiment","seed","scenario"])
    for (name,ref,seed,mode),table in changes.query("patient_id=='all' and scope=='endpoint'").groupby(
            ["experiment","reference","seed","scenario"]):
        h=table.set_index("horizon_min")
        check=phase192.strict_objective(h.loc[60],h.loc[120])
        check["low60_improved"]=h.at[60,"delta_low_threshold_accuracy"]>0.
        check["mae30_preserved"]=h.at[30,"delta_mae"]<=0.
        check["overall30_preserved"]=h.at[30,"delta_threshold_accuracy"]>=0.
        check["physiological_validity"]=physical.at[(name,seed,mode),"invalid_source_windows"]==0
        check["negative_egp_preserved"]=physical.at[(name,seed,mode),"negative_egp_window_rate"]<=physical.at[(ref,seed,mode),"negative_egp_window_rate"]
        rows.append({"experiment":name,"reference":ref,"seed":seed,"scenario":mode,**check,"objective_met":all(check.values())})
    return pd.DataFrame(rows)


def score_rows(metrics,physiology,guards,plan):
    pooled=metrics.query("patient_id=='all' and scope=='endpoint'")
    rows=[]
    physical=physiology.query("patient_id=='all' and horizon_min==120").set_index(["experiment","seed","scenario"])
    original=guards.set_index(["experiment","seed","scenario"])
    for (name,seed,mode),table in pooled.groupby(["experiment","seed","scenario"]):
        h=table.set_index("horizon_min")
        weights=pd.Series({int(key):value for key,value in plan["horizon_weights"].items()})
        f1=(h.low_f1+h.high_f1)/2.
        component=plan["score_components"]
        score=100.*(weights*(component["balanced_accuracy"]*h.balanced_threshold_accuracy+
                            component["overall_accuracy"]*h.threshold_accuracy+
                            component["mean_event_f1"]*f1)).sum()
        v=physical.loc[(name,seed,mode)]
        a0=physical.loc[(BASE,seed,mode)]
        egp_delta=100.*(v.negative_egp_window_rate-a0.negative_egp_window_rate)
        accepted=True if name==BASE else bool(original.at[(name,seed,mode),"accepted_with_recovery"])
        eligible=accepted and v.invalid_source_windows==0 and egp_delta<=plan["egp_margin_pp"]
        rows.append({"experiment":name,"seed":seed,"scenario":mode,"score":score,
                     "weighted_balanced_accuracy":100.*(weights*h.balanced_threshold_accuracy).sum(),
                     "weighted_overall_accuracy":100.*(weights*h.threshold_accuracy).sum(),
                     "weighted_event_f1":100.*(weights*f1).sum(),"weighted_mae":(weights*h.mae).sum(),
                     "accepted_with_recovery":accepted,"baseline_not_guardrail_tested":name==BASE,
                     "negative_egp_delta_pp":egp_delta,"invalid_source_windows":int(v.invalid_source_windows),
                     "eligible":eligible})
    return pd.DataFrame(rows)


def rank_scores(scores):
    rank=(scores.groupby("experiment",as_index=False).agg(score=("score","mean"),
          weighted_balanced_accuracy=("weighted_balanced_accuracy","mean"),
          weighted_overall_accuracy=("weighted_overall_accuracy","mean"),
          weighted_event_f1=("weighted_event_f1","mean"),weighted_mae=("weighted_mae","mean"),
          passing_comparisons=("eligible","sum"),comparisons=("eligible","size"),
          eligible=("eligible","all"),negative_egp_delta_pp=("negative_egp_delta_pp","mean"))
          .sort_values(["score","weighted_mae","experiment"],ascending=[False,True,True]))
    return rank


def winners(metrics):
    pooled=metrics.query("patient_id=='all' and scope=='endpoint'")
    rows=[]
    split_values=list(pooled.split.unique())
    groups=[(split,mode,pooled[(pooled.split==split)&(pooled.scenario==mode)])
            for split in split_values for mode in SCENARIOS]
    groups.extend((split,"both",pooled[pooled.split==split]) for split in split_values)
    if len(split_values)>1:
        groups.extend(("both",mode,pooled[pooled.scenario==mode]) for mode in SCENARIOS)
        groups.append(("both","both",pooled))
    for split,mode,table in groups:
        for h in HORIZON_INDEX:
            selected=table[table.horizon_min.eq(h)]
            # Equal cohort/mode/seed weight, deterministic references are copied once per seed.
            means=selected.groupby("experiment")[list(MEASURES)].mean()
            for label in ("overall","low","normal","high"):
                accuracy="threshold_accuracy" if label=="overall" else f"{label}_threshold_accuracy"
                mae="mae" if label=="overall" else f"{label}_mae"
                best_acc=means[accuracy].max()
                best_mae=means[mae].min()
                tied_acc=means[np.isclose(means[accuracy],best_acc,atol=1e-12,rtol=0.)]
                tied_mae=means[np.isclose(means[mae],best_mae,atol=1e-12,rtol=0.)]
                acc_winner=tied_acc.sort_values(mae).index[0]
                mae_winner=tied_mae.sort_values(accuracy,ascending=False).index[0]
                rows.append({"split":split,"scenario":mode,"horizon_min":h,"range":label,
                             "best_accuracy":best_acc,"accuracy_winner":acc_winner,
                             "accuracy_ties":" / ".join(tied_acc.index),"accuracy_winner_mae":means.at[acc_winner,mae],
                             "best_mae":best_mae,"mae_winner":mae_winner,"mae_ties":" / ".join(tied_mae.index),
                             "mae_winner_accuracy":means.at[mae_winner,accuracy]})
    return pd.DataFrame(rows)


def evaluate(split,plan,commit,validation_commit=None):
    if split=="testing" and validation_commit is None:
        raise ValueError("Testing requires the committed validation lock")
    data=reconstruct(split)
    if split=="validation":
        records,cache,_,_=phase24.load_source("validation")
        pd.testing.assert_frame_equal(records[["patient_id","origin","local_index"]],
                                      data.records[["patient_id","origin","local_index"]],check_dtype=False)
        np.testing.assert_array_equal(cache["target"],data.target)
        np.testing.assert_allclose(cache["paths"],data.paths[:,:,:,:6],atol=.003,rtol=0.)
        _,r6,_=frozen_r6(cache)
        np.testing.assert_allclose(r6,data.paths[:,:,:,6],atol=.003,rtol=0.)
    metrics,physiology=[],[]
    for j,name in enumerate(MODELS):
        for s,seed in enumerate(SEEDS):
            for m,mode in enumerate(SCENARIOS):
                path=data.paths[s,m,:,j]
                metrics.extend(with_precision(row) for row in curve_metric_rows(name,seed,mode,path,data.target,data.records))
                physiology.extend(physiological_rows(data,name,seed,mode,data.egp[s,m,:,j],data.invalid[s,m,:,j]))
    metrics=pd.DataFrame(metrics)
    physics=pd.DataFrame(physiology)
    parity=verify_archives(metrics,split)
    pooled=metrics[metrics.patient_id.eq("all")]
    pooled=pooled[~(pooled.experiment.eq(BASE)&pooled.seed.ne(42))]
    guards=phase7_report.acceptance(pooled,candidates=list(MODELS[1:]),a1_reference=data.a1)
    changes=paired(metrics)
    strict=strict_checks(changes,physics)
    scores=score_rows(metrics,physics,guards,plan)
    ranking=rank_scores(scores)
    groups=["experiment","scenario","patient_id","scope","horizon_min"]
    aggregate=aggregate_across_seeds(metrics,groups,MEASURES)
    paired_mean=aggregate_across_seeds(changes,["experiment","reference","scenario","patient_id","scope","horizon_min"],
                                      [key for key in changes if key.startswith("delta_")])
    equal=metrics[metrics.patient_id.ne("all")].groupby(["experiment","scenario","seed","scope","horizon_min"])[list(MEASURES)].mean().reset_index()
    tables={"metrics":metrics,"mean_sd":aggregate,"equal_patient":equal,"physiology":physics,
            "runtime":data.runtime,"archive_reproduction":parity,"changes":changes,"change_mean_sd":paired_mean,
            "guardrails":guards,"strict":strict,"score_by_seed":scores,"ranking":ranking,
            "winners":winners(metrics.assign(split=split))}
    filenames={}
    for name,table in tables.items():
        file=RESULTS/f"{split}_{name}.csv"
        table.assign(split=split).to_csv(file,index=False)
        filenames[file.name]=sha256(file)
    file=RESULTS/f"{split}_audit.json"
    write_json(file,{**data.audit,"plan_commit":commit,"validation_lock_commit":validation_commit,
                     "expected_dataset_sha256":EXPECTED_DATASET_SHA,"actual_dataset_sha256":AUTHORIZED_DATASET_SHA,
                     "archived_references_reproduced":True,
                     "identical_windows_all_models":True,"R6_120_exact_F5":True,"H2_120_exact_A0":True})
    filenames[file.name]=sha256(file)
    if split=="validation":
        write_json(VALIDATION_LOCK,{"plan_sha256":sha256(PLAN),"plan_commit":commit,"files":filenames,
                                   "validation_top_score":ranking.iloc[0].experiment,
                                   "validation_eligible_ranking":ranking[ranking.eligible].experiment.tolist()})
    print(f"Completed {split} {len(data.records)} windows; archive references reproduced.",flush=True)


def incremental_r6(metrics,ranking):
    subset=metrics.query("patient_id=='all' and scope=='endpoint' and horizon_min==60")
    key=["split","seed","scenario"]
    candidate=subset[subset.experiment.eq(R6)].set_index(key)
    parent=subset[subset.experiment.eq(F5)].set_index(key)
    score=ranking.set_index("experiment").score
    changes={name:float((candidate[name]-parent[name]).mean()) for name in
             ("low_threshold_accuracy","normal_threshold_accuracy","high_threshold_accuracy","threshold_accuracy",
              "mae","low_recall","high_recall","low_false_positive_rate","high_false_positive_rate")}
    criteria={"combined_score_improved":bool(score.loc[R6]>score.loc[F5]),
              "low_accuracy_preserved":changes["low_threshold_accuracy"]>=0.,
              "high_accuracy_preserved":changes["high_threshold_accuracy"]>=0.,
              "normal_accuracy_preserved":changes["normal_threshold_accuracy"]>=0.,
              "overall_accuracy_preserved":changes["threshold_accuracy"]>=0.,
              "mae_preserved":changes["mae"]<=0.,
              "low_recall_preserved":changes["low_recall"]>=0.,
              "high_recall_preserved":changes["high_recall"]>=0.,
              "false_low_rate_preserved":changes["low_false_positive_rate"]<=0.,
              "false_high_rate_preserved":changes["high_false_positive_rate"]<=0.}
    return {**criteria,"justified":all(criteria.values()),"mean_60m_raw_deltas":changes,
            "combined_score_delta":float(score.loc[R6]-score.loc[F5])}


def summarize(plan,commit):
    phase11.checked_commit(VALIDATION_LOCK)
    metrics=pd.concat([pd.read_csv(RESULTS/f"{split}_metrics.csv") for split in ("validation","testing")])
    scores=pd.concat([pd.read_csv(RESULTS/f"{split}_score_by_seed.csv") for split in ("validation","testing")])
    rank=rank_scores(scores)
    r6=incremental_r6(metrics,rank)
    eligible=rank[rank.eligible].copy()
    if not r6["justified"]:
        eligible=eligible[eligible.experiment.ne(R6)]
    recommended=eligible.iloc[0].experiment if len(eligible) else BASE
    deltas=pd.concat([pd.read_csv(RESULTS/f"{split}_change_mean_sd.csv") for split in ("validation","testing")])
    pooled=deltas.query("reference=='A0' and patient_id=='all'")
    keys=["experiment","scenario","scope","horizon_min"]
    names=[name for name in pooled if name.startswith("delta_") and name.endswith("_mean")]
    first,second=(pooled[pooled.split.eq(split)].set_index(keys)[names].sort_index() for split in ("validation","testing"))
    transfer=first.add_prefix("validation_").join(second.add_prefix("testing_")).join((second-first).add_prefix("transfer_")).reset_index()
    rank.to_csv(RESULTS/"combined_ranking.csv",index=False)
    winners(metrics).to_csv(RESULTS/"all_horizon_range_winners.csv",index=False)
    transfer.to_csv(RESULTS/"validation_to_testing_transfer.csv",index=False)
    write_json(RESULTS/"final_selection.json",{"plan_commit":commit,
        "best_overall_score":rank.iloc[0].experiment,"recommended_graduation_research_model":recommended,
        "eligible_ranked_models":eligible.experiment.tolist(),"R6_incremental_justification":r6,
        "exploratory_retest":True,"production_model":BASE})
    print(f"Final pooled score winner {rank.iloc[0].experiment}; project recommendation {recommended}.",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("validation","testing","summarize"))
    args=parser.parse_args()
    plan,commit=verify_plan()
    RESULTS.mkdir(exist_ok=True)
    with threadpool_limits(limits=1):
        if args.stage=="validation":
            if (WORK/"testing_started.json").exists():
                raise ValueError("Validation lock must precede testing")
            evaluate("validation",plan,commit)
        elif args.stage=="testing":
            evaluate("testing",plan,commit,begin_testing(commit))
        else:
            summarize(plan,commit)


if __name__=="__main__":
    main()
