"""Screen and lock horizon blends, then evaluate both original Padova cohorts."""
from __future__ import annotations

import argparse
from unittest.mock import patch

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import run_phase5_5 as phase55
import run_phase6 as phase6
import run_phase7 as phase7
import run_phase8 as phase8
import run_phase10 as phase10
import run_phase10_5 as padova
import run_phase11 as phase11
import run_phase14 as phase14
import run_phase19_2 as phase192
import run_phase19_3 as phase193
import run_phase19_6 as phase196
from common import AUTHORIZED_DATASET_SHA, EXPECTED_DATASET_SHA, HORIZON_INDEX, REPO, ROOT, read_json, sha256, write_json
from horizon_blending import SOURCES, combine, smoothness, weights
from phase6_reporting import curve_metric_rows, metric_row
from run_phase3 import SCENARIOS, SEEDS
from timing_metric_rows import trajectory_rows
from timing_state_diagnostics import forecast_batch, replay_batch

PLAN = ROOT / "phase20_plan.json"
RESULTS = ROOT / "phase20"
LOCK = RESULTS / "evaluation_lock.json"
REFERENCES = ("A0", "P15-G5", "C4", "S3")
VARIANTS = ("H1", "H2", "H3")


def verify():
    commit = phase11.checked_commit(PLAN)
    plan = read_json(PLAN)
    for name, digest in plan["files"].items():
        if sha256(REPO / name) != digest or padova.git("show", f"{commit}:{name}") != (REPO / name).read_bytes():
            raise ValueError(f"Phase 20 locked source changed: {name}")
    phase19_lock, _, _, s3_plan, s3_rule, cplan, prior, c4_lock = phase196.verify_lock()
    if phase19_lock["s3"] != plan["s3"] or phase19_lock["c4"] != plan["c4"]:
        raise ValueError("Reference settings changed")
    return plan, commit, phase19_lock, s3_plan, s3_rule, cplan, prior, c4_lock


def prepare(split, phase19_lock, s3_plan, s3_rule, cplan, prior, c4_lock):
    if split == "testing":
        data, windows, identity = phase196.load_test(prior[4], prior[5], phase19_lock)
        earlier, *rest = prior
        adapted = ({**earlier, "windows": {**earlier["windows"], "validation": identity["window_count"]}}, *rest)

        def read_role(final, role):
            if final is not data.final or role != "validation":
                raise ValueError("Unexpected cohort access")
            return data

        def read_windows(reference, loaded):
            if reference is not prior[5] or loaded is not data:
                raise ValueError("Unexpected window access")
            return windows, identity

        with patch.object(phase14, "load_split", read_role), patch.object(phase55, "load_validation", read_windows):
            prepared = phase193.prepare("validation", cplan, adapted, c4_lock)
        if prepared.data is not data or prepared.windows is not windows:
            raise ValueError("Verified testing cohort was replaced")
    else:
        prepared = phase193.prepare(split, cplan, prior, c4_lock)
    ix = np.arange(len(prepared.records))
    s3, _, _, _ = phase193.estimate(prepared, s3_rule, s3_plan, ix)
    paths, _, negative, _ = phase193.predict(prepared, s3, ix, report=True)
    prepared.refs["S3"] = {mode: value[1] for mode, value in paths.items()}
    prepared.s3_states = s3
    prepared.negative["S3"] = negative
    prepared.origin = prepared.history[:, -1, 0]
    return prepared


def source_paths(prepared, mode):
    return {name: prepared.refs[name][mode] for name in SOURCES}


def develop(plan, *frozen):
    prepared = prepare("development", *frozen)
    assignments = phase8.patient_folds(prepared.data.frame, read_json(phase8.CONFIG))
    pd.testing.assert_frame_equal(assignments, pd.read_csv(phase8.RESULTS / "fold_assignments.csv"), check_dtype=False)
    masks = {int(fold): np.flatnonzero(prepared.records.patient_id.isin(group.patient_id))
             for fold, group in assignments.groupby("fold")}
    origin, actual = prepared.origin, prepared.target
    increments = np.abs(np.diff(np.column_stack((origin, actual)), axis=1))
    jump_limit = float(np.quantile(increments, plan["large_step_quantile"]))
    rows = []
    for kind in plan["recipes"]:
        for mode in SCENARIOS:
            paths = source_paths(prepared, mode)
            prediction = combine(origin, paths, kind)
            for fold, ix in masks.items():
                controls = {key: path[ix] for key, path in paths.items()}
                diagnostic = smoothness(origin[ix], prediction[ix], actual[ix], controls, jump_limit)
                rows.append({
                    "recipe": kind, "scenario": mode, "fold": fold,
                    "trajectory_mae": metric_row(prediction[ix], actual[ix])["mae"], **diagnostic,
                })
    table = pd.DataFrame(rows)
    # Every recipe has identical endpoints. Rank nonlinear choices using whole-path
    # errors and a penalty for excess curvature compared with the observed path.
    table["score"] = table.trajectory_mae + plan["acceleration_penalty"] * table.acceleration_mae_mg_dl_min2
    ranks = table.groupby("recipe", as_index=False)[["score","trajectory_mae","acceleration_mae_mg_dl_min2",
        "outside_parent_envelope_fraction"]].mean().sort_values(["score","recipe"])
    chosen = ranks[ranks.recipe.isin(plan["nonlinear"])].iloc[0].recipe
    RESULTS.mkdir(exist_ok=True)
    table.to_csv(RESULTS / "development_screen.csv", index=False)
    ranks.to_csv(RESULTS / "development_ranking.csv", index=False)
    assignments.to_csv(RESULTS / "development_folds.csv", index=False)
    write_json(LOCK, {
        "plan_sha256": sha256(PLAN), "rules": {"H1": "endpoints", "H2": "linear", "H3": chosen},
        "large_step_mg_dl": jump_limit, "development_windows": len(actual),
        "evidence": {name: sha256(RESULTS / f"{name}.csv") for name in
                     ("development_screen","development_ranking","development_folds")},
    })
    print(f"Locked H3={chosen}; development 99.9th percentile observed five-minute step {jump_limit:.2f} mg/dL.", flush=True)


def verify_archive(metrics, split):
    path = (phase193.RESULTS / "validation_metrics.csv" if split == "validation"
            else phase196.RESULTS / "testing_metrics.csv")
    archived = pd.read_csv(path)
    keys = ["experiment","scenario","patient_id","scope","horizon_min"]
    fields = ["n", *phase192.MEASURES]
    current, prior = (table[table.experiment.isin(REFERENCES)].set_index(keys)[fields].sort_index()
                      for table in (metrics, archived))
    pd.testing.assert_frame_equal(current, prior, rtol=1e-6, atol=1e-7, check_dtype=False)


def strict_checks(pooled):
    rows = []
    for ref in ("A0","P15-G5"):
        for mode in SCENARIOS:
            group = pooled.query("scenario==@mode and scope=='endpoint'").set_index(["experiment","horizon_min"])
            for name in VARIANTS:
                changed = {h: phase192.deltas(group.loc[(name,h)], group.loc[(ref,h)]) for h in HORIZON_INDEX}
                checks = phase192.strict_objective(changed[60], changed[120])
                checks["low60_improved"] = changed[60]["delta_low_threshold_accuracy"] > 0.
                checks["mae30_preserved"] = changed[30]["delta_mae"] <= 0.
                checks["overall30_preserved"] = changed[30]["delta_threshold_accuracy"] >= 0.
                rows.append({"experiment": name,"reference": ref,"scenario": mode,**checks,"objective_met":all(checks.values())})
    return pd.DataFrame(rows)


def evaluate(split, plan, commit, lock, lock_commit, *frozen):
    prepared = prepare(split, *frozen)
    actual, origin, records = prepared.target, prepared.origin, prepared.records
    n = len(records)
    expected = plan["windows"][split]
    if n != expected:
        raise ValueError("The matched cohort size changed")
    groups = {"all": np.arange(n), **records.groupby("patient_id").indices}
    metrics, smooth, validity, cohorts = [], [], [], []
    settings = prepared.reference.phase3["evaluation"]
    for mode in SCENARIOS:
        sources = source_paths(prepared, mode)
        forecasts = {key: prepared.refs[key][mode] for key in REFERENCES}
        forecasts.update({name: combine(origin, sources, kind) for name,kind in lock["rules"].items()})
        # The three contributing source models use identical insulin dynamics.
        # Inspect source states and EGP independently; fused predictions have no unique latent state.
        physical = {}
        for name in REFERENCES:
            theta = (prepared.theta["A0"] if name=="A0" else prepared.theta[phase192.G2] if name=="P15-G5" else prepared.c4_theta)
            state = prepared.s3_states if name=="S3" else replay_batch(prepared.replay,theta)[0]
            trace = forecast_batch(state, prepared.futures[mode], theta)
            physical[name] = ((trace[:,:,7]>1.).sum(axis=1),
                              (state[:,1:]<0.).any(axis=1)|(trace[:,:,1:]<0.).any(axis=(1,2))
                              | (~np.isfinite(trace)).any(axis=(1,2)))
        for name in REFERENCES[1:]:
            np.testing.assert_array_equal(physical[name][0], physical["A0"][0])
        inherited_invalid = np.logical_or.reduce([physical[name][1] for name in SOURCES])
        for name,path in forecasts.items():
            metrics.extend(curve_metric_rows(name,42,mode,path,actual,records))
            cohorts.extend(trajectory_rows(name,mode,path,actual,prepared.futures[SCENARIOS[0]],records,settings))
            negative, invalid = physical.get(name,(physical["A0"][0],inherited_invalid))
            for patient,ix in groups.items():
                diagnostic = smoothness(origin[ix],path[ix],actual[ix],{key:v[ix] for key,v in sources.items()},
                                        lock["large_step_mg_dl"])
                smooth.append({"experiment":name,"scenario":mode,"patient_id":patient,**diagnostic})
            for result in phase7.validity_rows(name,42,mode,path,negative,records.groupby("patient_id").indices):
                ix = groups[result["patient_id"]]
                validity.append({**result,"invalid_source_state_windows":int(invalid[ix].sum()),
                                 "physiology_scope":"source components only" if name in VARIANTS else "individual simulator"})
    metrics = pd.DataFrame(metrics)
    verify_archive(metrics,split)
    pooled = metrics[metrics.patient_id.eq("all")]
    a1 = []
    for seed in SEEDS:
        theta = phase10.a1_parameters(prepared.data.final,seed,torch.from_numpy(prepared.history))
        for mode,controls in prepared.futures.items():
            prediction = phase6.native_forecast(prepared.replay,controls,theta)
            a1.extend(row for row in curve_metric_rows("A1",seed,mode,prediction,actual,records) if row["patient_id"]=="all")
    measures = list(phase192.MEASURES)
    equal = (metrics[~metrics.patient_id.eq("all")].groupby(["experiment","scenario","scope","horizon_min"])[measures].mean().reset_index())
    outputs = {
        "metrics": metrics, "equal_patient": equal, "smoothness": pd.DataFrame(smooth), "physiology": pd.DataFrame(validity),
        "cohorts": pd.DataFrame(cohorts), "changes": phase196.paired_changes(metrics,["A0","P15-G5"]),
        "guardrails": phase11.guarded_acceptance(pooled,pd.DataFrame(a1)),
        "strict_objective": strict_checks(pooled),
    }
    for name,table in outputs.items():
        table.assign(split=split).to_csv(RESULTS / f"{split}_{name}.csv",index=False)
    write_json(RESULTS / f"{split}_audit.json", {
        **prepared.data.compatibility, **prepared.identity, "split": split, "window_count": n,
        "plan_commit": commit, "lock_commit": lock_commit, "lock_sha256":sha256(LOCK),
        "expected_dataset_sha256": EXPECTED_DATASET_SHA, "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
        "archived_references_reproduced": True, "exploratory_retest": split=="testing",
    })
    print(f"Evaluated {split}: {n:,} matched windows in both modes.",flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("develop","evaluate"))
    args=parser.parse_args()
    plan,commit,*frozen=verify()
    with threadpool_limits(limits=1):
        if args.stage=="develop":
            if LOCK.exists():
                raise ValueError("Phase 20 evaluation already locked")
            develop(plan,*frozen)
        else:
            lock_commit=phase11.checked_commit(LOCK)
            lock=read_json(LOCK)
            if (lock["plan_sha256"]!=sha256(PLAN) or
                any(sha256(RESULTS / f"{name}.csv")!=digest for name,digest in lock["evidence"].items())):
                raise ValueError("Phase 20 locked settings changed")
            for split in ("validation","testing"):
                evaluate(split,plan,commit,lock,lock_commit,*frozen)


if __name__=="__main__":
    main()
