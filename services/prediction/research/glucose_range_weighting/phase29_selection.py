"""Lock the single Phase 29 research checkpoint using archived validation only."""
from __future__ import annotations

import pandas as pd

import run_phase11 as phase11
import train_phase21 as phase21
import run_phase24 as phase24
import run_phase27 as phase27
from common import ROOT, EXPECTED_CHECKPOINT_SHA, read_json, sha256, write_json

SEED=123
R6="P24-R6"
OUT=ROOT/"phase29"
LOCK=OUT/"selection_lock.json"


def build_lock():
    _,plan_commit=phase27.verify_plan()
    scores_path=ROOT/"phase27/validation_score_by_seed.csv"
    metrics_path=ROOT/"phase27/validation_metrics.csv"
    for path in (scores_path,metrics_path,phase27.VALIDATION_LOCK,phase21.LOCK,phase24.LOCK):
        phase11.checked_commit(path)
    checkpoint=phase21.checkpoint("full","F5",SEED)
    identity=read_json(phase21.LOCK)["checkpoints"][f"F5/{SEED}"]
    assert sha256(checkpoint)==identity["sha256"]
    scores=pd.read_csv(scores_path)
    candidate=scores[scores.experiment.eq(R6)]
    selected=candidate[candidate.seed.eq(SEED)]
    if len(selected)!=2 or not selected.eligible.all():
        raise ValueError("Seed 123 failed the original validation eligibility conditions")
    metrics=pd.read_csv(metrics_path)
    evidence=[]
    for row in selected.itertuples(index=False):
        ranking=candidate[candidate.scenario.eq(row.scenario)].sort_values("score",ascending=False).reset_index(drop=True)
        rank=int(ranking.index[ranking.seed.eq(SEED)][0])+1
        if rank!=1:
            raise ValueError("Seed 123 is not the highest Phase 27 validation composite for this mode")
        endpoints=metrics.query("scenario==@row.scenario and scope=='endpoint' and horizon_min==60 and patient_id=='all' and seed==@SEED and experiment in ['A0',@R6]")
        values=endpoints.set_index("experiment")
        fields=["mae","low_threshold_accuracy","normal_threshold_accuracy","high_threshold_accuracy","threshold_accuracy","low_recall","high_recall"]
        evidence.append({"scenario":row.scenario,"composite_score":row.score,"validation_rank_among_r6_seeds":rank,
                         "eligible":bool(row.eligible),"windows":int(values.loc[R6,"n"]),"metrics_at_60":values[fields].to_dict("index")})
    OUT.mkdir(exist_ok=True)
    paths={"phase27/validation_score_by_seed.csv":scores_path,"phase27/validation_metrics.csv":metrics_path,
           "phase27/validation_selection_lock.json":phase27.VALIDATION_LOCK,"phase21/validation_lock.json":phase21.LOCK,
           "phase24/validation_lock.json":phase24.LOCK}
    payload={"research_model":R6,"seed":SEED,"encoder":"F5+S3 with C4, G5 and frozen P24-R6 readout",
             "f5_checkpoint_sha256":identity["sha256"],"a0_checkpoint_sha256":EXPECTED_CHECKPOINT_SHA,
             "phase27_plan_commit":plan_commit,"validation_only_selection":evidence,
             "source_sha256":{key:sha256(path) for key,path in paths.items()},
             "selection_reason":"Seed 123 has rank 1 in both original Phase 27 validation modes and passed eligibility in both. Single frozen checkpoint requested; no tuning or seed averaging.",
             "previous_testing_exposure_disclosed":True}
    if LOCK.exists():
        if read_json(LOCK)!=payload:
            raise ValueError("Phase 29 selection already locked with different evidence")
    else:
        write_json(LOCK,payload)
    print(LOCK)


def verify_lock():
    commit=phase11.checked_commit(LOCK)
    lock=read_json(LOCK)
    if lock["seed"]!=SEED or lock["research_model"]!=R6:
        raise ValueError("Phase 29 must use R6 seed 123 exclusively")
    for path,digest in lock["source_sha256"].items():
        if sha256(ROOT/path)!=digest:
            raise ValueError(f"Locked source changed: {path}")
    if sha256(phase21.checkpoint("full","F5",SEED))!=lock["f5_checkpoint_sha256"]:
        raise ValueError("Selected F5 seed 123 checkpoint changed")
    return lock,commit


if __name__=="__main__":
    build_lock()
