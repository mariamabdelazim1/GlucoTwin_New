"""Frozen F5+S3 physiology, verified R6 increments and completed response probes."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from time import perf_counter

import numpy as np
import pandas as pd
import torch

import evaluate_phase19_4 as e194
import evaluate_phase21 as e21
import rapid_trend_correction as rapid
import run_phase11 as phase11
import run_phase20 as phase20
import run_phase24 as phase24
import train_phase19_4 as t194
from adaptive_selection import MODELS, POSITIONS
from circadian_sensitivity import COMMON, MAX_LOG, eligibility
from common import OUTPUTS, ROOT, optimize, read_json, sha256, write_json
from insulin_dynamics import insulin_change
from phase22_forecasts import verify_sources
from residual_correction import apply_correction
from run_phase3 import SEEDS, SCENARIOS
from timing_metric_rows import meal_windows
from timing_state_diagnostics import forecast_batch, glucose_from_trace, replay_batch

WORK=OUTPUTS/"phase25"
EPS=.08
ENDPOINT_WEIGHTS=np.array([.20,.45,.35])


def frozen_r6(arrays):
    base,basis=phase24.basis_arrays(arrays)
    lock_commit=phase11.checked_commit(phase24.LOCK)
    lock=read_json(phase24.LOCK)
    if any(sha256(phase24.RESULTS/f"{name}.csv")!=digest for name,digest in lock["evidence"].items()):
        raise ValueError("Phase 24 selected development evidence changed")
    rule=lock["rules"]["P24-R6"]
    corrected=np.empty_like(base)
    for s in range(len(SEEDS)):
        signals={name:value[s] for name,value in basis.items()}
        for m in range(len(SCENARIOS)):
            corrected[s,m]=rapid.apply_rule(rule,signals,base[s,m],arrays["origin"])
    return base,corrected,lock_commit


def prepare(split,plan_sha):
    if split not in ("development","validation"):
        raise ValueError("Phase 25 cannot load testing patients")
    records,arrays,source_cache,a1=phase24.load_source(split)
    frozen,phase21_lock,source_identity=verify_sources()
    _,s3_plan,s3_rule,*_=frozen
    base,r6,lock_commit=frozen_r6(arrays)
    n=len(records)
    file=WORK/f"{split}_physiology.npz"
    metadata=WORK/f"{split}_physiology.json"
    identity={"phase25_plan_sha256":plan_sha,"split":split,"source_cache":source_cache["identity"],
              "source_cache_files":source_cache["files"],"phase24_lock_commit":lock_commit,
              "phase24_lock_sha256":sha256(phase24.LOCK),**source_identity}
    if metadata.exists():
        meta=read_json(metadata)
        if meta["identity"]!=identity or meta["sha256"]!=sha256(file):
            raise ValueError("Frozen sensitivity cache identity changed")
        with np.load(file,allow_pickle=False) as store:
            derived={name:store[name] for name in store.files}
    else:
        WORK.mkdir(exist_ok=True,parents=True)
        start=perf_counter()
        prepared=phase20.prepare(split,*frozen)
        keys=["dataset","patient_id","split","origin","local_index"]
        pd.testing.assert_frame_equal(records[keys],prepared.records[keys],check_dtype=False)
        np.testing.assert_array_equal(arrays["target"],prepared.target)
        np.testing.assert_array_equal(arrays["known"],prepared.futures[SCENARIOS[0]])
        theta=[]
        histories=torch.from_numpy(prepared.history)
        for s,seed in enumerate(SEEDS):
            model=e21.load_model(prepared,"F5",seed,phase21_lock["checkpoints"][f"F5/{seed}"])
            raw=t194.parameters(model,histories)
            adjusted=e194.personalize(raw,prepared.theta["A0"],prepared.c4_theta)
            anchor,_=replay_batch(prepared.replay,adjusted)
            filtered,_,_=e194.apply_s3(prepared.replay,adjusted,anchor,s3_plan,s3_rule)
            for m,mode in enumerate(SCENARIOS):
                prediction,negative,invalid,_=e21.trace(prepared,filtered,adjusted,mode,prepared.correction)
                np.testing.assert_allclose(prediction,base[s,m],atol=.003,rtol=0.)
                np.testing.assert_array_equal(negative,arrays["egp"][s,m,:,MODELS.index("F5+S3")])
                if invalid.any():
                    raise ValueError("Invalid frozen F5+S3 simulation")
            theta.append(adjusted)
            print(f"Reconstructed frozen {split} F5+S3 seed {seed}.",flush=True)
        meal_start,meal_selected=meal_windows(prepared.history,arrays["known"])
        derived={"theta":np.stack(theta),"replay":prepared.replay,
                 "futures":np.stack([prepared.futures[mode] for mode in SCENARIOS]),
                 "residual":prepared.correction.values,"meal_start":meal_start,"meal_selected":meal_selected}
        np.savez(file,**derived)
        meta={"identity":identity,"sha256":sha256(file),"seconds":perf_counter()-start,"windows":n}
        write_json(metadata,meta)
    return SimpleNamespace(records=records,arrays=arrays,base=base,r6=r6,r6_delta=r6-base,
                           e=arrays["egp"][:,:,:,MODELS.index("F5+S3")],a1=a1,
                           theta=derived["theta"],replay=derived["replay"],futures=derived["futures"],
                           residual=derived["residual"],meal_start=derived["meal_start"],
                           meal_selected=derived["meal_selected"],s3_plan=s3_plan,s3_rule=s3_rule,
                           cache=meta,source_cache=source_cache)


def simulate_subset(prepared,seed,indices,logs,modes=(0,1)):
    """Apply only bounded si parameters and repeat the unchanged replay and filter."""
    if logs.shape!=(len(indices),3) or (np.abs(logs)>MAX_LOG+1e-9).any() or not np.isfinite(logs).all():
        raise ValueError("Invalid bounded circadian sensitivity logs")
    source=prepared.theta[seed,indices]
    theta=insulin_change(source,sensitivity=logs)
    np.testing.assert_array_equal(theta[:,3:],source[:,3:])
    if (theta<np.asarray(optimize.LOWER)).any() or (theta>np.asarray(optimize.UPPER)).any():
        raise ValueError("Correction exceeded original parameter bounds")
    active=np.any(theta!=source,axis=1)
    fallback=np.zeros(len(indices),dtype=bool)
    paths=prepared.r6[seed][list(modes)][:,indices].copy()
    egp=prepared.e[seed][list(modes)][:,indices].copy()
    if not active.any():
        return paths,egp,theta,active,fallback,0
    chosen=indices[active]
    adjusted=theta[active]
    replay=prepared.replay[chosen]
    anchor,_=replay_batch(replay,adjusted)
    states,_,filter_fallbacks=e194.apply_s3(replay,adjusted,anchor,prepared.s3_plan,prepared.s3_rule)
    np.testing.assert_allclose(glucose_from_trace(states),prepared.arrays["origin"][chosen],rtol=0.,atol=1e-9)
    valid=np.isfinite(states).all(axis=1)&~(states[:,1:]<0.).any(axis=1)
    revised=[]
    flags=[]
    for m in modes:
        trace=forecast_batch(states,prepared.futures[m,chosen],adjusted)
        raw=glucose_from_trace(trace)
        corrected=apply_correction(raw,SimpleNamespace(values=prepared.residual[chosen]))+prepared.r6_delta[seed,m,chosen]
        valid &= (np.isfinite(trace).all(axis=(1,2)) & ~(trace[:,:,1:]<0.).any(axis=(1,2))
                  & np.isfinite(corrected).all(axis=1) & (corrected>0.).all(axis=1))
        revised.append(corrected)
        flags.append(trace[:,:,7]>1.)
    # If physiology becomes numerically invalid in either scenario, the whole
    # window falls back to frozen R6 in both modes.
    active_indices=np.flatnonzero(active)
    ok=active_indices[valid]
    failed=active_indices[~valid]
    for m,(prediction,negative) in enumerate(zip(revised,flags,strict=True)):
        paths[m,ok]=prediction[valid]
        egp[m,ok]=negative[valid]
    fallback[failed]=True
    theta[failed]=source[failed]
    active[failed]=False
    return paths,egp,theta,active,fallback,filter_fallbacks


def response_statistics(prepared,plan_sha):
    split=prepared.records.split.iloc[0]
    file=WORK/f"{split}_response_stats.npz"
    meta_file=WORK/f"{split}_response_stats.json"
    identity={"physiology_sha256":prepared.cache["sha256"],"plan_sha256":plan_sha,"epsilon":EPS}
    if meta_file.exists():
        meta=read_json(meta_file)
        if meta["identity"]!=identity or meta["sha256"]!=sha256(file):
            raise ValueError("Historical response cache changed")
        with np.load(file,allow_pickle=False) as store:
            return {name:store[name] for name in store.files},meta
    start=perf_counter()
    arrays=prepared.arrays
    n=len(prepared.records)
    clean,strict=eligibility(prepared.records,arrays["features"][0,:,:12],arrays["known"])
    ix=np.flatnonzero(clean)
    if not len(ix):
        raise ValueError("No clean completed response windows")
    np.testing.assert_array_equal(prepared.futures[0,ix],prepared.futures[1,ix])
    target=arrays["target"][ix][:,POSITIONS]
    grams=np.zeros((len(ix),3,3))
    rhs=np.zeros((len(ix),3))
    g=np.zeros(len(ix))
    b=np.zeros(len(ix))
    plus_gain=np.zeros(len(ix))
    minus_gain=np.zeros(len(ix))
    valid=np.ones(len(ix),dtype=bool)
    filter_fallbacks=0
    for s,seed in enumerate(SEEDS):
        original=prepared.r6[s,0,ix][:,POSITIONS]
        residual=target-original
        weight=ENDPOINT_WEIGHTS[None,:]*np.minimum(1.,40./np.maximum(np.abs(residual),1e-12))
        residual=np.clip(residual,-40.,40.)
        gradient=[]
        for vector in (*np.eye(3),COMMON):
            predictions=[]
            for direction in (-1.,1.):
                logs=np.broadcast_to(direction*EPS*vector,(len(ix),3))
                paths,_,_,_,fallback,filter_count=simulate_subset(prepared,s,ix,logs,modes=(0,))
                valid &= ~fallback
                filter_fallbacks+=filter_count
                predictions.append(paths[0][:,POSITIONS])
            gradient.append((predictions[1]-predictions[0])/(2.*EPS))
        jac=np.stack(gradient[:3],axis=-1)
        grams+=np.einsum("nha,nh,nhb->nab",jac,weight,jac)/len(SEEDS)
        rhs+=np.einsum("nha,nh,nh->na",jac,weight,residual)/len(SEEDS)
        shared=gradient[-1]
        g+=(shared**2*weight).sum(axis=1)/len(SEEDS)
        b+=(shared*weight*residual).sum(axis=1)/len(SEEDS)
        base_mae=(np.abs(original-target)*ENDPOINT_WEIGHTS).sum(axis=1)
        minus_gain+=(base_mae-(np.abs(predictions[0]-target)*ENDPOINT_WEIGHTS).sum(axis=1))/len(SEEDS)
        plus_gain+=(base_mae-(np.abs(predictions[1]-target)*ENDPOINT_WEIGHTS).sum(axis=1))/len(SEEDS)
        print(f"Completed exact clean response probes for {split} seed {seed}.",flush=True)
    valid &= np.isfinite(grams).all(axis=(1,2)) & np.isfinite(rhs).all(axis=1) & (g>4.)
    stats={"G":np.zeros((n,3,3)),"B":np.zeros((n,3)),"g":np.zeros(n),"b":np.zeros(n),
           "gain_plus":np.zeros(n),"gain_minus":np.zeros(n),"valid":np.zeros(n,dtype=bool),
           "clean":clean,"strict":strict}
    for name,values in (("G",grams),("B",rhs),("g",g),("b",b),("gain_plus",plus_gain),("gain_minus",minus_gain)):
        stats[name][ix]=values
    stats["valid"][ix]=valid
    np.savez(file,**stats)
    meta={"identity":identity,"sha256":sha256(file),"seconds":perf_counter()-start,
          "clean_windows":len(ix),"valid_responses":int(valid.sum()),"probe_filter_fallbacks":filter_fallbacks}
    write_json(meta_file,meta)
    return stats,meta


def predict(prepared,logs):
    n=len(prepared.records)
    if logs.shape!=(n,3):
        raise ValueError("Expected one shared origin-specific log vector per window")
    indices=np.flatnonzero(np.any(logs!=0.,axis=1))
    paths=prepared.r6.copy()
    flags=prepared.e.copy()
    activation=np.zeros((len(SEEDS),n),dtype=bool)
    fallback=np.zeros_like(activation)
    actual_theta=prepared.theta.copy()
    filter_total=0
    if len(indices):
        for s in range(len(SEEDS)):
            path,egp,theta,active,bad,filter_count=simulate_subset(prepared,s,indices,logs[indices])
            paths[s][:,indices]=path
            flags[s][:,indices]=egp
            activation[s,indices]=active
            fallback[s,indices]=bad
            actual_theta[s,indices]=theta
            filter_total+=filter_count
    return paths,flags,activation,fallback,actual_theta,filter_total
