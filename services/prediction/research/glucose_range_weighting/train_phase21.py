"""Matched five-epoch pretrained GRU experiments and development-only selection."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
from math import ceil
from unittest.mock import patch

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import run_experiment as training
import run_phase11 as phase11
import train_phase19_4 as phase194
from common import OUTPUTS, REPO, ROOT, build_model, optimize, read_json, sha256, verify_research_assets, write_json
from parameter_features import FeatureEncoder, PhysiologyObjective, fit_normalization
from run_phase3 import SEEDS
from run_phase4 import configure_torch
from run_phase19_2 import deltas

PLAN = ROOT / "phase21_plan.json"
RESULTS = ROOT / "phase21"
WORK = OUTPUTS / "phase21"
CHECKPOINTS = WORK / "checkpoints"
PENALTY = RESULTS / "penalty_lock.json"
LOCK = RESULTS / "validation_lock.json"
STANDALONE = ("F1", "F2", "F3", "F4")
MODELS = (*STANDALONE, "F5")
MULTIPLIERS = {"low": 1., "normal": 1., "high": 1.}


class PretrainedFactory:
    def __init__(self, recipe, normalization, identity):
        self.recipe = recipe
        self.normalization = normalization
        self.signature = {**identity, "recipe": recipe, "normalization": normalization,
                          "initialization": "frozen_A0_weights_zero_new_connections"}

    def __call__(self, final):
        model = build_model(final)
        if not self.recipe["extras"]:
            return model
        return FeatureEncoder(model, self.recipe["extras"], self.normalization)


def initial_parity(final, factory, histories):
    original = build_model(final).eval()
    new = factory(final).eval()
    expanded = new.core if isinstance(new, FeatureEncoder) else new
    base = original.state_dict()
    for name, value in expanded.state_dict().items():
        if name == "gru.weight_ih_l0":
            torch.testing.assert_close(value[:, :base[name].shape[1]], base[name], atol=0., rtol=0.)
            assert not torch.count_nonzero(value[:, base[name].shape[1]:])
        else:
            torch.testing.assert_close(value, base[name], atol=0., rtol=0.)
    with torch.inference_mode():
        old, fresh = original(histories), new(histories)
        torch.testing.assert_close(old, fresh, atol=1e-4, rtol=1e-6)
        return float(torch.max(torch.abs(old-fresh)))


def verify_plan():
    commit = phase11.checked_commit(PLAN)
    plan = read_json(PLAN)
    for name,digest in plan["files"].items():
        if sha256(REPO / name) != digest:
            raise ValueError(f"Frozen Phase 21 input changed: {name}")
    return plan,commit


def recipe_for(name, plan):
    if name in STANDALONE:
        return plan["recipes"][name]
    phase11.checked_commit(PENALTY)
    lock = read_json(PENALTY)
    if lock["plan_sha256"] != sha256(PLAN) or sha256(RESULTS / "development_standalone_ranking.csv") != lock["ranking_sha256"]:
        raise ValueError("F5 selection differs from the committed development evidence")
    return {**plan["recipes"][lock["parent"]], "physiology_loss": True}


def checkpoint(scope,name,seed):
    return CHECKPOINTS / scope / f"{name}_seed{seed}_best.pt"


def result_path(scope,name,seed):
    return WORK / scope / f"{name}_seed{seed}.json"


def fit(plan, scope, names, seeds):
    final, _ = verify_research_assets()
    data, frame, windows, heldout = phase194.check_train_scope(final, scope)
    original=read_json(training.CONFIG_PATH)
    configure_torch(original)
    if (final.checkpoint["config"]["finetune_max_epochs"] != plan["original_max_epochs"]
            or final.checkpoint["best_epoch"] != plan["original_selected_epoch"]
            or not 1 <= plan["epochs"] <= plan["original_max_epochs"]
            or original["learning_rate"] != plan["learning_rate"]):
        raise ValueError("Verified A0 budget and matched training protocol changed")
    fit_count=len(windows.records)
    budget=plan["epochs"]*ceil(fit_count/original["batch_size"])
    out=WORK / scope
    out.mkdir(parents=True,exist_ok=True)
    norms={}
    identity={"plan_sha256":sha256(PLAN),"scope":scope,"fit_patients":sorted(windows.records.patient_id.unique()),
              "heldout_patients":[] if heldout is None else sorted(heldout.records.patient_id.unique()),
              "training_windows":fit_count,"prior_A0_exposure":True}
    baseline_path=out/"frozen_A0.json"
    if heldout is not None and not baseline_path.exists():
        baseline=phase194.fold_outcomes("A0",42,build_model(final),heldout)
        # A concurrent seed worker may generate this same deterministic table.
        tmp=out/f"frozen_A0_seed{seeds[0]}.tmp"
        write_json(tmp,{"plan_sha256":sha256(PLAN),"metrics":baseline})
        tmp.replace(baseline_path)
    for name in names:
        recipe=recipe_for(name,plan)
        extras=tuple(recipe["extras"])
        if extras not in norms:
            normalization=fit_normalization(frame,windows,extras)
            normalization["mean"]=final.checkpoint["state_dict"]["mean"].tolist()
            normalization["scale"]=final.checkpoint["state_dict"]["scale"].tolist()
            norms[extras]=normalization
        factory=PretrainedFactory(recipe,norms[extras],identity)
        parity=initial_parity(final,factory,windows.dataset.tensors[0][:64])
        for seed in seeds:
            path=result_path(scope,name,seed)
            model_path=checkpoint(scope,name,seed)
            if path.exists():
                existing=read_json(path)
                if existing["factory_signature"]!=factory.signature or existing["checkpoint_sha256"]!=sha256(model_path):
                    raise ValueError(f"Changed local result for {scope} {name} seed {seed}")
                continue
            objective,capture=None,nullcontext()
            if recipe["physiology_loss"]:
                objective=PhysiologyObjective(optimize.advance,MULTIPLIERS,plan["physiology_loss"])
                capture=patch.object(optimize,"advance",objective.record)
            with capture:
                model,history,summary=training.train_one(
                    name,MULTIPLIERS,seed,data,windows,None,fixed_epochs=plan["epochs"],
                    checkpoint_dir=CHECKPOINTS/scope,objective=objective,model_factory=factory,
                )
            last=torch.load(model_path.with_name(model_path.name.replace("_best.pt","_last.pt")),
                            map_location="cpu",weights_only=True)
            updates={int(state["step"].item()) for state in last["optimizer"]["state"].values()}
            if summary["optimizer_updates"]!=budget or summary["selection_windows"] or updates!={budget}:
                raise ValueError("Matched optimizer update check failed")
            metrics=[] if heldout is None else phase194.fold_outcomes(name,seed,model,heldout)
            payload={"factory_signature":factory.signature,"checkpoint_sha256":sha256(model_path),
                     "fitting":summary,"history":history,"initial_parameter_max_difference":parity,
                     "development_metrics":pd.DataFrame(metrics).to_dict("records")}
            temporary=path.with_suffix(".tmp")
            write_json(temporary,payload)
            temporary.replace(path)
            print(f"{scope} {name} seed {seed} finished {budget} updates.",flush=True)


def load_result(scope,name,seed):
    result=read_json(result_path(scope,name,seed))
    if (result["factory_signature"]["plan_sha256"]!=sha256(PLAN)
            or result["checkpoint_sha256"]!=sha256(checkpoint(scope,name,seed))):
        raise ValueError(f"Invalid local checkpoint provenance {scope} {name} {seed}")
    return result


def rank(plan,names):
    scope=plan["selection_scope"]
    frozen=read_json(WORK/scope/"frozen_A0.json")
    if frozen["plan_sha256"]!=sha256(PLAN):
        raise ValueError("Frozen holdout evidence changed")
    baseline=pd.DataFrame(frozen["metrics"]).set_index(["scenario","scope","horizon_min"])
    evidence,metrics=[],list(frozen["metrics"])
    for name in names:
        for seed in SEEDS:
            rows=load_result(scope,name,seed)["development_metrics"]
            metrics.extend(rows)
            table=pd.DataFrame(rows).set_index(["scenario","scope","horizon_min"])
            for mode in table.index.get_level_values(0).unique():
                change={h:deltas(table.loc[(mode,"endpoint",h)],baseline.loc[(mode,"endpoint",h)]) for h in (60,120)}
                failures=sum(change[h][key]<limit if direction=="min" else change[h][key]>limit
                             for h,key,direction,limit in plan["selection_margins"])
                failures+=int(table.loc[(mode,"trajectory",120),"nonpositive_predictions"]>0)
                egp=100*(table.loc[(mode,"trajectory",120),"negative_egp_window_rate"]
                         -baseline.loc[(mode,"trajectory",120),"negative_egp_window_rate"])
                evidence.append({"experiment":name,"seed":seed,"scenario":mode,"margin_misses":failures,
                    "mean_low_high_gain":.5*(change[60]["delta_low_threshold_accuracy"]+change[60]["delta_high_threshold_accuracy"]),
                    "negative_egp_delta_pp":egp,
                    **{f"{key}_{h}":value for h,fields in change.items() for key,value in fields.items()}})
    rows=pd.DataFrame(evidence)
    columns=["margin_misses","mean_low_high_gain","delta_mae_60","delta_mae_120","negative_egp_delta_pp"]
    order=(rows.groupby("experiment",as_index=False)[columns].mean()
           .sort_values([*columns,"experiment"],ascending=[True,False,True,True,True,True]))
    return pd.DataFrame(metrics),rows,order


def select_penalty(plan):
    if PENALTY.exists():
        raise ValueError("F5 already locked")
    _,rows,ranks=rank(plan,STANDALONE)
    rows.to_csv(RESULTS/"development_standalone_changes.csv",index=False)
    ranks.to_csv(RESULTS/"development_standalone_ranking.csv",index=False)
    write_json(PENALTY,{"plan_sha256":sha256(PLAN),"parent":ranks.iloc[0].experiment,
                        "ranking_sha256":sha256(RESULTS/"development_standalone_ranking.csv")})
    print(f"F5 parent: {ranks.iloc[0].experiment}",flush=True)


def lock_validation(plan):
    if LOCK.exists():
        raise ValueError("Validation already locked")
    phase11.checked_commit(PENALTY)
    metrics,changes,ranked=rank(plan,MODELS)
    tables={"development_metrics":metrics,"development_changes":changes,"development_ranking":ranked}
    runs,curves,models=[],[],{}
    for scope in (plan["selection_scope"],"full"):
        for name in MODELS:
            for seed in SEEDS:
                result=load_result(scope,name,seed)
                summary=result["fitting"]
                runs.append({"scope":scope,"experiment":name,"seed":seed,"fit_windows":summary["training_windows"],
                             "fit_patients":len(result["factory_signature"]["fit_patients"]),
                             "heldout_patients":len(result["factory_signature"]["heldout_patients"]),
                             "epochs":summary["actual_epochs"],"optimizer_updates":summary["optimizer_updates"],
                             "training_seconds":sum(row["epoch_seconds"] for row in result["history"]),
                             "max_initial_parameter_delta":result["initial_parameter_max_difference"],
                             "checkpoint_sha256":result["checkpoint_sha256"]})
                curves.extend({**row,"scope":scope} for row in result["history"])
                if scope=="full":
                    models[f"{name}/{seed}"]={"sha256":result["checkpoint_sha256"],"factory":result["factory_signature"]}
    tables.update(training_runs=pd.DataFrame(runs),training_curves=pd.DataFrame(curves))
    for name,table in tables.items():
        table.to_csv(RESULTS/f"{name}.csv",index=False)
    write_json(LOCK,{"plan_sha256":sha256(PLAN),"penalty_lock_sha256":sha256(PENALTY),
                     "pipeline_candidates":ranked.experiment.head(2).tolist(),"checkpoints":models,
                     "evidence":{name:sha256(RESULTS/f"{name}.csv") for name in tables}})
    print(f"Locked validation pipelines: {', '.join(ranked.experiment.head(2))}.",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("fit","penalty","lock"))
    parser.add_argument("--scope",choices=("fold1","full"))
    parser.add_argument("--models",nargs="+",choices=MODELS,default=STANDALONE)
    parser.add_argument("--seeds",nargs="+",type=int,choices=SEEDS,default=SEEDS)
    args=parser.parse_args()
    plan,_=verify_plan()
    RESULTS.mkdir(exist_ok=True)
    with threadpool_limits(limits=1):
        if args.stage=="fit":
            if args.scope is None or LOCK.exists():
                parser.error("Fit needs a valid scope and must precede validation lock")
            fit(plan,args.scope,args.models,args.seeds)
        elif args.stage=="penalty":
            select_penalty(plan)
        else:
            lock_validation(plan)


if __name__=="__main__":
    main()
