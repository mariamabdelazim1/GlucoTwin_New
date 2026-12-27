"""Evaluate Phase 21 on the locked original validation cohort, preserving H2's A0 tail."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import evaluate_phase19_4 as phase194_eval
import phase7_reporting as phase7_report
import run_phase6 as phase6
import run_phase7 as phase7
import run_phase10 as phase10
import run_phase11 as phase11
import run_phase19_2 as phase192
import run_phase20 as phase20
import train_phase19_4 as phase194
import train_phase21 as phase21
from common import AUTHORIZED_DATASET_SHA, EXPECTED_DATASET_SHA, HORIZON_INDEX, read_json, sha256, write_json
from horizon_blending import combine, weights
from phase2_reporting import aggregate_across_seeds
from phase6_reporting import curve_metric_rows
from residual_correction import apply_correction
from run_phase3 import SCENARIOS, SEEDS
from timing_metric_rows import meal_windows, peaks
from timing_state_diagnostics import forecast_batch, glucose_from_trace, replay_batch

RESULTS=phase21.RESULTS
REFERENCES=("A0","P15-G5","C4","S3","H2")


def load_model(prepared,name,seed,identity):
    path=phase21.checkpoint("full",name,seed)
    if sha256(path)!=identity["sha256"]:
        raise ValueError(f"Changed locked checkpoint {name}/{seed}")
    artifact=torch.load(path,map_location="cpu",weights_only=True)
    signature=identity["factory"]
    if artifact["training_protocol"]["model_factory"]!=signature:
        raise ValueError("Changed training provenance")
    factory=phase21.PretrainedFactory(signature["recipe"],signature["normalization"],{})
    model=factory(prepared.data.final)
    model.load_state_dict(artifact["state_dict"],strict=True)
    return model


def h2_path(origin, c4, s3, frozen_a0):
    path=combine(origin,{"C4":c4,"S3":s3,"A0":frozen_a0},"linear")
    np.testing.assert_array_equal(path[:,23],frozen_a0[:,23])
    return path


def trace(prepared,origin_states,theta,mode,correction=None):
    n=len(theta)
    forecast_batch(origin_states[:1],prepared.futures[mode][:1],theta[:1])
    trajectory,elapsed=phase194_eval.clock_ms(lambda: forecast_batch(origin_states,prepared.futures[mode],theta),n)
    if not np.isfinite(trajectory).all():
        raise ValueError("Nonfinite trajectory")
    negative=trajectory[:,:,7]>1.
    hidden=(trajectory[:,:,1:]<0.).any(axis=2).sum(axis=1)+(origin_states[:,1:]<0.).any(axis=1)
    raw=glucose_from_trace(trajectory)
    prediction=raw if correction is None else apply_correction(raw,correction)
    return prediction,negative,hidden,elapsed


def h2_validity(a0_negative,candidate_negative,a0_invalid,candidate_invalid):
    mix=weights("linear")
    active_a0=mix[:,2]>0.
    active_candidate=(mix[:,0]+mix[:,1])>0.
    affected=(a0_negative & active_a0[None,:]) | (candidate_negative & active_candidate[None,:])
    return affected.sum(axis=1),np.maximum(a0_invalid,candidate_invalid)


def reference_paths(prepared,report):
    n=len(prepared.records)
    a0_negative,a0_invalid={},{}
    for mode in SCENARIOS:
        a0=prepared.refs["A0"][mode]
        theta=prepared.theta["A0"]
        anchor=replay_batch(prepared.replay,theta)[0]
        predicted,negative,hidden,_=trace(prepared,anchor,theta,mode)
        np.testing.assert_allclose(predicted,a0,atol=.003,rtol=0.)
        a0_negative[mode],a0_invalid[mode]=negative,hidden
        for name in REFERENCES[:-1]:
            if name=="A0":
                values=theta
                states=anchor
            elif name=="P15-G5":
                values=prepared.theta[phase192.G2]
                states=replay_batch(prepared.replay,values)[0]
            else:
                values=prepared.c4_theta
                states=prepared.s3_states if name=="S3" else prepared.anchor
            _,egp,bad,_=trace(prepared,states,values,mode)
            np.testing.assert_array_equal(egp,negative)
            report.add(name,42,"raw" if name=="A0" else "pipeline",mode,prepared.refs[name][mode],egp.sum(axis=1),
                       None,bad)
        hybrid=h2_path(prepared.origin,prepared.refs["C4"][mode],prepared.refs["S3"][mode],a0)
        prepared.refs.setdefault("H2",{})[mode]=hybrid
        report.add("H2",42,"pipeline",mode,hybrid,negative.sum(axis=1),None,hidden)
    for name,theta in (("A0",prepared.theta["A0"]),("C4",prepared.c4_theta),("S3",prepared.c4_theta)):
        report.parameter(name,42,"raw" if name=="A0" else "pipeline",theta)
    return a0_negative,a0_invalid


def evaluate_model(prepared, report, name, seed, model, histories, *, pipeline, s3_plan, s3_rule, base_egp, base_invalid):
    n=len(histories)
    phase194.parameters(model,histories[:1])
    theta,encoder_ms=phase194_eval.clock_ms(lambda: phase194.parameters(model,histories),n)
    report.parameter(name,seed,"raw",theta)
    replay_batch(prepared.replay[:1],theta[:1])
    result,replay_ms=phase194_eval.clock_ms(lambda: replay_batch(prepared.replay,theta),n)
    raw_states,_=result
    np.testing.assert_allclose(glucose_from_trace(raw_states),prepared.origin,rtol=0.,atol=1e-9)
    for mode in SCENARIOS:
        output,negative,hidden,rollout_ms=trace(prepared,raw_states,theta,mode)
        report.add(name,seed,"raw",mode,output,negative.sum(axis=1),(encoder_ms,replay_ms,rollout_ms),hidden)
    if not pipeline:
        return
    adjusted=phase194_eval.personalize(theta,prepared.theta["A0"],prepared.c4_theta)
    report.parameter(f"{name}+C4",seed,"pipeline",adjusted)
    result,adjusted_ms=phase194_eval.clock_ms(lambda: replay_batch(prepared.replay,adjusted),n)
    anchor,_=result
    np.testing.assert_allclose(glucose_from_trace(anchor),prepared.origin,rtol=0.,atol=1e-9)
    filtered,filter_ms,fallbacks=phase194_eval.apply_s3(prepared.replay,adjusted,anchor,s3_plan,s3_rule)
    for mode in SCENARIOS:
        c4,negative,c4_bad,c4_ms=trace(prepared,anchor,adjusted,mode,prepared.correction)
        s3,s3_egp,s3_bad,s3_ms=trace(prepared,filtered,adjusted,mode,prepared.correction)
        np.testing.assert_array_equal(negative,s3_egp)
        report.add(f"{name}+C4",seed,"pipeline",mode,c4,negative.sum(axis=1),(encoder_ms,adjusted_ms,c4_ms),c4_bad)
        report.add(f"{name}+S3",seed,"pipeline",mode,s3,s3_egp.sum(axis=1),(encoder_ms,filter_ms,s3_ms),s3_bad,fallbacks)
        hybrid=h2_path(prepared.origin,c4,s3,prepared.refs["A0"][mode])
        egp,invalid=h2_validity(base_egp[mode],negative,base_invalid[mode],np.maximum(c4_bad,s3_bad))
        report.add(f"{name}+H2",seed,"pipeline",mode,hybrid,egp,
                   None,invalid,fallbacks)
    print(f"Completed C4, S3 and H2 for {name} seed {seed}.",flush=True)


def verify_references(metrics):
    original=pd.read_csv(phase20.RESULTS/"validation_metrics.csv")
    keys=["experiment","scenario","patient_id","scope","horizon_min"]
    fields=["n",*phase192.MEASURES]
    left,right=(tab[tab.experiment.isin(REFERENCES)].set_index(keys)[fields].sort_index() for tab in (metrics,original))
    pd.testing.assert_frame_equal(left,right,rtol=1e-6,atol=1e-7,check_dtype=False)


def paired(metrics, physiology):
    refs=metrics[metrics.experiment.isin(REFERENCES)]
    trained=metrics[~metrics.experiment.isin(REFERENCES)]
    keys=["scenario","patient_id","scope","horizon_min"]
    rows=[]
    for seed in SEEDS:
        current=trained[trained.seed.eq(seed)]
        for name,selection in current.groupby("experiment"):
            data=selection.set_index(keys)
            for ref in (*REFERENCES,"F1"):
                if name==ref:
                    continue
                source=current if ref=="F1" else refs
                base=source[source.experiment.eq(ref)].set_index(keys)
                for index,row in data.iterrows():
                    rows.append({**dict(zip(keys,index,strict=True)),"experiment":name,"reference":ref,"seed":seed,
                                 **phase192.deltas(row,base.loc[index])})
    changes=pd.DataFrame(rows)
    checks=[]
    validity=physiology[physiology.patient_id.eq("all")].set_index(["experiment","seed","scenario"])
    for (name,ref,seed,mode),group in changes.query("patient_id=='all' and scope=='endpoint'").groupby(
            ["experiment","reference","seed","scenario"]):
        h=group.set_index("horizon_min")
        test=phase192.strict_objective(h.loc[60],h.loc[120])
        test["low60_improved"]=h.at[60,"delta_low_threshold_accuracy"]>0.
        reference_seed=42 if ref in REFERENCES else seed
        v=validity.loc[(name,seed,mode)]
        b=validity.loc[(ref,reference_seed,mode)]
        test["egp_preserved"]=v.negative_egp_window_rate<=b.negative_egp_window_rate
        test["physical"]=v.invalid_glucose_windows==0 and v.negative_hidden_state_windows==0
        checks.append({"experiment":name,"reference":ref,"seed":seed,"scenario":mode,**test,"objective_met":all(test.values())})
    return changes,pd.DataFrame(checks)


def guardrails(prepared,metrics,histories):
    a1=[]
    for seed in SEEDS:
        theta=phase10.a1_parameters(prepared.data.final,seed,histories)
        for mode in SCENARIOS:
            forecast=phase6.native_forecast(prepared.replay,prepared.futures[mode],theta)
            a1.extend(row for row in curve_metric_rows("A1",seed,mode,forecast,prepared.target,prepared.records)
                      if row["patient_id"]=="all")
    pooled=metrics[metrics.patient_id.eq("all")]
    frozen=pooled[pooled.experiment.isin(REFERENCES)]
    fits=pooled[~pooled.experiment.isin(REFERENCES)]
    full=pd.concat([frozen,*(frozen[frozen.experiment.ne("A0")].assign(seed=seed) for seed in SEEDS if seed!=42),fits])
    return phase7_report.acceptance(full,candidates=sorted(set(full.experiment)-{"A0"}),a1_reference=pd.DataFrame(a1))


def validate():
    plan,plan_commit=phase21.verify_plan()
    evaluator_commit=phase11.checked_commit(Path(__file__).resolve())
    lock_commit=phase11.checked_commit(phase21.LOCK)
    lock=read_json(phase21.LOCK)
    if (lock["plan_sha256"]!=sha256(phase21.PLAN) or lock["penalty_lock_sha256"]!=sha256(phase21.PENALTY)
            or any(sha256(RESULTS/f"{name}.csv")!=digest for name,digest in lock["evidence"].items())):
        raise ValueError("Validation selection or evidence changed")
    _,_,*frozen=phase20.verify()
    _,s3_plan,s3_rule,*_=frozen
    prepared=phase20.prepare("validation",*frozen)
    if len(prepared.records)!=10881 or set(prepared.records.split)!={"validation"}:
        raise ValueError("Unexpected evaluation population")
    histories=torch.from_numpy(prepared.history)
    result=phase194_eval.Results(prepared)
    negatives,invalid=reference_paths(prepared,result)
    for name in phase21.MODELS:
        for seed in SEEDS:
            model=load_model(prepared,name,seed,lock["checkpoints"][f"{name}/{seed}"])
            evaluate_model(prepared,result,name,seed,model,histories,pipeline=name in lock["pipeline_candidates"],
                           s3_plan=s3_plan,s3_rule=s3_rule,base_egp=negatives,base_invalid=invalid)
    metrics=pd.DataFrame(result.metrics)
    verify_references(metrics)
    physiology=pd.DataFrame(result.validity)
    physiology["physiology_scope"]=np.where(physiology.experiment.str.endswith("H2"),"active source simulations","individual simulator")
    measures=list(dict.fromkeys([*phase192.MEASURES,"bias","balanced_mae","balanced_threshold_accuracy","n"]))
    group=["experiment","stage","scenario","patient_id","scope","horizon_min"]
    aggregate=aggregate_across_seeds(metrics,group,measures)
    equal=(metrics[~metrics.patient_id.eq("all")].groupby(["experiment","stage","scenario","seed","scope","horizon_min"])
           [measures].mean().reset_index())
    changes,strict=paired(metrics,physiology)
    equal_mean=aggregate_across_seeds(equal,["experiment","stage","scenario","scope","horizon_min"],measures)
    change_mean=aggregate_across_seeds(changes,["experiment","reference","scenario","patient_id","scope","horizon_min"],
                                       [column for column in changes if column.startswith("delta_")])
    # Verify the locked H2 endpoint by full per-patient outcome equality as well as exact path values.
    h=metrics[metrics.scope.eq("endpoint")&metrics.horizon_min.eq(120)]
    keys=["scenario","patient_id"]
    base=h[h.experiment.eq("A0")].set_index(keys)[measures].sort_index()
    for name in lock["pipeline_candidates"]:
        for seed in SEEDS:
            selected=h[h.experiment.eq(f"{name}+H2")&h.seed.eq(seed)].set_index(keys)[measures].sort_index()
            pd.testing.assert_frame_equal(selected,base,rtol=0.,atol=0.,check_dtype=False)
    tables={"validation_metrics":metrics,"validation_mean_sd":aggregate,"validation_equal_patient":equal,
            "validation_changes":changes,"validation_change_mean_sd":change_mean,
            "validation_equal_patient_mean_sd":equal_mean,"validation_strict":strict,"validation_guardrails":guardrails(prepared,metrics,histories),
            "validation_cohorts":pd.DataFrame(result.conditions),"validation_peaks":pd.DataFrame(result.peaks),
            "validation_parameters":pd.DataFrame(result.params),"validation_physiology":physiology,"validation_runtime":pd.DataFrame(result.runtime)}
    for name,table in tables.items():
        table.to_csv(RESULTS/f"{name}.csv",index=False)
    write_json(RESULTS/"validation_audit.json",{
        **prepared.data.compatibility,**prepared.identity,"plan_commit":plan_commit,"evaluator_commit":evaluator_commit,
        "selection_commit":lock_commit,"testing_rows_loaded":False,"frozen_references_reproduced":True,
        "expected_dataset_sha256":EXPECTED_DATASET_SHA,"actual_dataset_sha256":AUTHORIZED_DATASET_SHA,
        "a0_checkpoint_sha256":prepared.data.final.checkpoint_sha256,"candidate_checkpoints":
        {name:info["sha256"] for name,info in lock["checkpoints"].items()},
        "H2_exact_frozen_A0_120m":True,"pipeline_candidates":lock["pipeline_candidates"],
    })
    print("Completed matched validation including exact frozen H2 endpoints.",flush=True)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        validate()
