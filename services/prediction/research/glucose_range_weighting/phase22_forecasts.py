"""Cache only verified development or validation forecasts from frozen checkpoints."""
from __future__ import annotations

from time import perf_counter

import numpy as np
import pandas as pd
import torch

import evaluate_phase19_4 as phase194_eval
import evaluate_phase21 as phase21_eval
import run_phase6 as phase6
import run_phase10 as phase10
import run_phase11 as phase11
import run_phase20 as phase20
import train_phase19_4 as phase194
import train_phase21 as phase21
from adaptive_selection import MODELS, historical_indicators, indicators
from common import OUTPUTS, read_json, sha256, write_json
from phase6_reporting import curve_metric_rows
from run_phase3 import SCENARIOS, SEEDS
from timing_state_diagnostics import glucose_from_trace, replay_batch

WORK = OUTPUTS/"phase22"


def verify_sources():
    phase21.verify_plan()
    commit = phase11.checked_commit(phase21.LOCK)
    lock = read_json(phase21.LOCK)
    if set(lock["pipeline_candidates"]) != {"F4", "F5"}:
        raise ValueError("Phase 21 reference selection changed")
    if lock["plan_sha256"] != sha256(phase21.PLAN) or any(
            sha256(phase21.RESULTS/f"{name}.csv") != digest for name,digest in lock["evidence"].items()):
        raise ValueError("Phase 21 locked training evidence changed")
    checkpoint_hashes = {}
    for name in ("F4","F5"):
        for seed in SEEDS:
            digest = sha256(phase21.checkpoint("full",name,seed))
            if digest != lock["checkpoints"][f"{name}/{seed}"]["sha256"]:
                raise ValueError("Frozen fitted checkpoint changed")
            checkpoint_hashes[f"{name}/{seed}"] = digest
    frozen = phase20.verify()[2:]
    return frozen, lock, {"phase21_lock_commit":commit, "phase21_lock_sha256":sha256(phase21.LOCK),
                          "checkpoints":checkpoint_hashes}


def cache_paths(split):
    if split not in ("development","validation"):
        raise ValueError("Phase 22 prohibits loading testing rows")
    return (WORK/f"{split}_paths.npz", WORK/f"{split}_records.parquet",
            WORK/f"{split}_cache.json", WORK/f"{split}_a1.csv")


def load_or_compute(split, plan_sha):
    arrays_file,records_file,metadata_file,a1_file = cache_paths(split)
    frozen,lock,source_identity = verify_sources()
    expected = {"split":split,"phase22_plan_sha256":plan_sha,**source_identity}
    n = 36499 if split=="development" else 10881
    if metadata_file.exists():
        meta=read_json(metadata_file)
        if meta["identity"]!=expected or any(sha256(WORK/path)!=digest for path,digest in meta["files"].items()):
            raise ValueError("Frozen forecast cache identity changed")
        records=pd.read_parquet(records_file)
        with np.load(arrays_file,allow_pickle=False) as store:
            arrays={key:store[key] for key in store.files}
        if len(records)!=n or set(records.split)!={split}:
            raise ValueError("Invalid cached cohort")
        return records,arrays,meta,None if split=="development" else pd.read_csv(a1_file)

    WORK.mkdir(exist_ok=True,parents=True)
    start=perf_counter()
    _,s3_plan,s3_rule,*_=frozen
    prepared=phase20.prepare(split,*frozen)
    if len(prepared.records)!=n or set(prepared.records.split)!={split}:
        raise ValueError("Unexpected forecast window population")
    timings=[{"component":"shared_A0_C4_S3_preparation","seed":42,
              "seconds":perf_counter()-start,"windows":n}]
    paths=np.empty((len(SEEDS),len(SCENARIOS),n,len(MODELS),24),dtype=np.float64)
    egp=np.empty(paths.shape,dtype=bool)
    original_theta=prepared.theta["A0"]
    a0_states=replay_batch(prepared.replay,original_theta)[0]
    for m,mode in enumerate(SCENARIOS):
        a0=prepared.refs["A0"][mode]
        base,negative,bad,_=phase21_eval.trace(prepared,a0_states,original_theta,mode)
        np.testing.assert_allclose(base,a0,rtol=0.,atol=.003)
        if bad.any():
            raise ValueError("Invalid frozen A0 state")
        h2=phase21_eval.h2_path(prepared.origin,prepared.refs["C4"][mode],prepared.refs["S3"][mode],a0)
        for i,name in enumerate(MODELS[:4]):
            paths[:,m,:,i,:] = h2 if name=="H2" else prepared.refs[name][mode]
            egp[:,m,:,i,:] = negative
    histories=torch.from_numpy(prepared.history)
    fallback_rows=[]
    for name in ("F4","F5"):
        index=MODELS.index(name+"+S3")
        for s,seed in enumerate(SEEDS):
            start=perf_counter()
            model=phase21_eval.load_model(prepared,name,seed,lock["checkpoints"][f"{name}/{seed}"])
            theta=phase194.parameters(model,histories)
            adjusted=phase194_eval.personalize(theta,original_theta,prepared.c4_theta)
            anchor,_=replay_batch(prepared.replay,adjusted)
            np.testing.assert_allclose(glucose_from_trace(anchor),prepared.origin,rtol=0.,atol=1e-9)
            filtered,_,fallbacks=phase194_eval.apply_s3(prepared.replay,adjusted,anchor,s3_plan,s3_rule)
            for m,mode in enumerate(SCENARIOS):
                path,negative,bad,_=phase21_eval.trace(prepared,filtered,adjusted,mode,prepared.correction)
                if bad.any():
                    raise ValueError("Invalid fitted S3 physiological state")
                paths[s,m,:,index,:]=path
                egp[s,m,:,index,:]=negative
            timings.append({"component":name+"+S3","seed":seed,"seconds":perf_counter()-start,"windows":n})
            fallback_rows.append({"component":name+"+S3","seed":seed,"fallback_windows":fallbacks})
            print(f"Cached {split} {name}+S3 seed {seed}.",flush=True)
    if not np.isfinite(paths).all() or (paths<=0.).any():
        raise ValueError("Nonpositive or nonfinite frozen forecasts")
    start=perf_counter()
    history_features=historical_indicators(prepared.history)
    features=np.stack([indicators(history_features,paths[s,1]) for s in range(len(SEEDS))])
    timings.append({"component":"causal_features_all_seeds","seed":0,"seconds":perf_counter()-start,"windows":n})
    arrays={"paths":paths,"egp":egp,"features":features,"target":prepared.target,
            "known":prepared.futures[SCENARIOS[0]],"origin":prepared.origin}
    records=prepared.records
    a1=None
    if split=="validation":
        a1=[]
        for seed in SEEDS:
            theta=phase10.a1_parameters(prepared.data.final,seed,histories)
            for mode in SCENARIOS:
                forecast=phase6.native_forecast(prepared.replay,prepared.futures[mode],theta)
                a1.extend(row for row in curve_metric_rows("A1",seed,mode,forecast,prepared.target,records)
                          if row["patient_id"]=="all")
        a1=pd.DataFrame(a1)
        a1.to_csv(a1_file,index=False)
    np.savez(arrays_file,**arrays)
    records.to_parquet(records_file,index=False)
    files=[arrays_file,records_file]+([a1_file] if split=="validation" else [])
    meta={"identity":expected,"files":{file.name:sha256(file) for file in files},
          "timings":timings,"fallbacks":fallback_rows,"dataset_compatibility":prepared.data.compatibility,
          "window_identity":prepared.identity,"testing_rows_loaded":False}
    write_json(metadata_file,meta)
    return records,arrays,meta,a1
