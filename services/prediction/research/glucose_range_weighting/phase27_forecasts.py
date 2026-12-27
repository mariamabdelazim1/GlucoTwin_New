"""Replay seven frozen Phase 27 forecast paths, with shared-core timing."""
from __future__ import annotations

from time import perf_counter
from types import SimpleNamespace

import numpy as np
import pandas as pd
import torch

import evaluate_phase19_4 as e194
import evaluate_phase21 as e21
import rapid_trend_correction as rapid
import run_phase6 as phase6
import run_phase10 as phase10
import run_phase11 as phase11
import run_phase20 as phase20
import run_phase24 as phase24
import train_phase19_4 as t194
from adaptive_selection import historical_indicators
from common import ROOT, build_model, read_json, sha256
from phase6_reporting import curve_metric_rows
from phase22_forecasts import verify_sources
from residual_correction import apply_correction
from run_phase3 import SCENARIOS, SEEDS
from timing_state_diagnostics import forecast_batch, glucose_from_trace, replay_batch

MODELS=("A0","C4","S3","H2","F4+S3","F5+S3","P24-R6")
FIXED=MODELS[:4]


def clock_ms(callback,windows):
    start=perf_counter()
    value=callback()
    return value,(perf_counter()-start)*1000./windows


def trace(prepared,states,theta,mode,offset=None):
    controls=prepared.futures[mode]
    sample=forecast_batch(states[:1],controls[:1],theta[:1])
    if not np.isfinite(sample).all():
        raise ValueError("Invalid forecast warmup")
    def predict():
        path=forecast_batch(states,controls,theta)
        glucose=glucose_from_trace(path)
        if offset is not None:
            glucose=apply_correction(glucose,offset)
        return path,glucose
    (raw,glucose),elapsed=clock_ms(predict,len(theta))
    valid=(np.isfinite(raw).all(axis=(1,2)) & np.isfinite(states).all(axis=1)
           & ~(raw[:,:,1:]<0.).any(axis=(1,2)) & ~(states[:,1:]<0.).any(axis=1)
           & np.isfinite(glucose).all(axis=1)&(glucose>0.).all(axis=1))
    return glucose,raw[:,:,7]>1.,~valid,elapsed


def reconstruct(split):
    """Only the explicitly authorized caller may select the verified testing adapter."""
    if split not in ("validation","testing"):
        raise ValueError("Phase 27 evaluation requires a locked validation or testing split")
    if split=="testing":
        phase11.checked_commit(ROOT/"phase27/validation_selection_lock.json")
    frozen,phase21_lock,checkpoint_identity=verify_sources()
    _,s3_plan,s3_rule,*_=frozen
    r6_commit=phase11.checked_commit(phase24.LOCK)
    r6_lock=read_json(phase24.LOCK)
    if any(sha256(phase24.RESULTS/f"{name}.csv")!=digest for name,digest in r6_lock["evidence"].items()):
        raise ValueError("Frozen R6 selection evidence changed")
    r6_rule=r6_lock["rules"]["P24-R6"]
    started=perf_counter()
    prepared=phase20.prepare(split,*frozen)
    preparation_seconds=perf_counter()-started
    n=len(prepared.records)
    if n!=(10881 if split=="validation" else 12882):
        raise ValueError("Original matched window population changed")
    # The archived explicit testing adapter uses a validation evaluation role.
    # Preserve its verified input identity; label saved outcomes as testing.
    records=prepared.records.copy().assign(split=split)
    if split=="testing" and prepared.data.compatibility.get("testing_rows_loaded") is not True:
        raise ValueError("Missing verified testing adapter")
    if split=="validation" and prepared.data.compatibility.get("testing_rows_loaded",False):
        raise ValueError("Validation opened testing rows")
    if records.patient_id.nunique()!=6:
        raise ValueError("Unexpected patient population")
    histories=torch.from_numpy(prepared.history)
    origin=prepared.origin
    paths=np.empty((len(SEEDS),len(SCENARIOS),n,len(MODELS),24),dtype=np.float64)
    egp=np.empty(paths.shape,dtype=bool)
    invalid=np.zeros(paths.shape[:-1],dtype=bool)
    runtime=[]
    filter_counts=[]

    def time_row(name,seed,mode,encoder,replay,rollout,other=0.,scope="prepared-history core"):
        runtime.append({"experiment":name,"seed":seed,"scenario":mode,"windows":n,
                        "encoder_ms_per_window":encoder,"replay_filter_ms_per_window":replay,
                        "rollout_ms_per_window":rollout,"other_ms_per_window":other,
                        "core_ms_per_window":encoder+replay+rollout+other,"scope":scope})

    # Warm every kernel, then time the same frozen inference stages on matched histories.
    model=build_model(prepared.data.final)
    t194.parameters(model,histories[:1])
    theta,encode_ms=clock_ms(lambda:t194.parameters(model,histories),n)
    np.testing.assert_allclose(theta,prepared.theta["A0"],atol=1e-6,rtol=1e-6)
    replay_batch(prepared.replay[:1],theta[:1])
    (anchor,_),a0_replay=clock_ms(lambda:replay_batch(prepared.replay,theta),n)
    # C4's causal personalization is precomputed by the original protocol.
    c4_theta=prepared.c4_theta
    replay_batch(prepared.replay[:1],c4_theta[:1])
    (c4_anchor,_),c4_replay=clock_ms(lambda:replay_batch(prepared.replay,c4_theta),n)
    np.testing.assert_allclose(glucose_from_trace(c4_anchor),origin,atol=1e-9,rtol=0.)
    s3_states,filter_ms,fallback_count=e194.apply_s3(prepared.replay,c4_theta,c4_anchor,s3_plan,s3_rule)
    filter_counts.append({"experiment":"S3","seed":42,"fallback_windows":fallback_count})
    for m,mode in enumerate(SCENARIOS):
        results={}
        for name,states,params,offset,replay_ms in (
            ("A0",anchor,theta,None,a0_replay),
            ("C4",c4_anchor,c4_theta,prepared.correction,c4_replay),
            ("S3",s3_states,c4_theta,prepared.correction,c4_replay+filter_ms),
        ):
            path,negative,bad,rollout=trace(prepared,states,params,mode,offset)
            np.testing.assert_allclose(path,prepared.refs[name][mode],atol=.003,rtol=0.)
            j=MODELS.index(name)
            # Retain exact archive-compatible frozen path values from preparation.
            paths[:,m,:,j]=prepared.refs[name][mode]
            egp[:,m,:,j]=negative
            invalid[:,m,:,j]=bad
            time_row(name,42,mode,encode_ms,replay_ms,rollout)
            results[name]=rollout
        np.testing.assert_array_equal(egp[0,m,:,0],egp[0,m,:,1])
        np.testing.assert_array_equal(egp[0,m,:,0],egp[0,m,:,2])
        hybrid,blend_ms=clock_ms(lambda:e21.h2_path(origin,paths[0,m,:,1],paths[0,m,:,2],paths[0,m,:,0]),n)
        paths[:,m,:,3]=hybrid
        egp[:,m,:,3]=egp[:,m,:,0]  # same insulin dynamics across active H2 components
        invalid[:,m,:,3]=invalid[:,m,:,:3].any(axis=-1)
        time_row("H2",42,mode,encode_ms,a0_replay+c4_replay+filter_ms,sum(results.values()),blend_ms,
                 "shared A0/C4/S3 core")
    historical,historical_ms=clock_ms(lambda:historical_indicators(prepared.history),n)
    for name in ("F4","F5"):
        j=MODELS.index(name+"+S3")
        for s,seed in enumerate(SEEDS):
            model=e21.load_model(prepared,name,seed,phase21_lock["checkpoints"][f"{name}/{seed}"])
            t194.parameters(model,histories[:1])
            raw,encode=clock_ms(lambda:t194.parameters(model,histories),n)
            adjusted,personalize_ms=clock_ms(lambda:e194.personalize(raw,prepared.theta["A0"],c4_theta),n)
            replay_batch(prepared.replay[:1],adjusted[:1])
            (states,_),replay_ms=clock_ms(lambda:replay_batch(prepared.replay,adjusted),n)
            np.testing.assert_allclose(glucose_from_trace(states),origin,rtol=0.,atol=1e-9)
            filtered,filter_time,fallbacks=e194.apply_s3(prepared.replay,adjusted,states,s3_plan,s3_rule)
            filter_counts.append({"experiment":name+"+S3","seed":seed,"fallback_windows":fallbacks})
            rollout_times=[]
            for m,mode in enumerate(SCENARIOS):
                output,negative,bad,rollout_ms=trace(prepared,filtered,adjusted,mode,prepared.correction)
                paths[s,m,:,j]=output
                egp[s,m,:,j]=negative
                invalid[s,m,:,j]=bad
                rollout_times.append(rollout_ms)
                time_row(name+"+S3",seed,mode,encode,replay_ms+filter_time,rollout_ms,personalize_ms)
            if name=="F5":
                # R6's exact frozen rule uses only the deployment path and history.
                basis,basis_time=clock_ms(lambda:rapid.signals(historical,origin,paths[s,1,:,j]),n)
                for m,mode in enumerate(SCENARIOS):
                    corrected,gate_ms=clock_ms(lambda:rapid.apply_rule(r6_rule,basis,paths[s,m,:,j],origin),n)
                    np.testing.assert_array_equal(corrected[:,-1],paths[s,m,:,j,-1])
                    paths[s,m,:,6]=corrected
                    egp[s,m,:,6]=egp[s,m,:,j]
                    invalid[s,m,:,6]=invalid[s,m,:,j]
                    # The known-input experiment additionally needs the origin-only
                    # deployment trajectory for the shared R6 gate.
                    extra=personalize_ms+historical_ms+basis_time+gate_ms+(rollout_times[1] if m==0 else 0.)
                    time_row("P24-R6",seed,mode,encode,replay_ms+filter_time,rollout_times[m],extra,
                             "F5+S3 core + causal R6")
            print(f"Completed frozen {split} {name}+S3 seed {seed}.",flush=True)
    if not np.isfinite(paths).all() or (paths<=0.).any():
        raise ValueError("Invalid frozen forecast glucose")
    # Reuse the existing A1 seed controls for the original acceptance checks.
    a1=[]
    for seed in SEEDS:
        params=phase10.a1_parameters(prepared.data.final,seed,histories)
        for mode in SCENARIOS:
            prediction=phase6.native_forecast(prepared.replay,prepared.futures[mode],params)
            a1.extend(row for row in curve_metric_rows("A1",seed,mode,prediction,prepared.target,records)
                      if row["patient_id"]=="all")
    audit={"split":split,"window_count":n,"cohort_identity":prepared.identity,
           "checkpoint_identity":checkpoint_identity,"r6_lock_commit":r6_commit,
           "historical_preparation_seconds":preparation_seconds,
           "filter_fallbacks":filter_counts,"tested_rows_loaded":split=="testing",
           "testing_rows_loaded":split=="testing","exploratory_retest":split=="testing"}
    return SimpleNamespace(records=records,paths=paths,egp=egp,invalid=invalid,target=prepared.target,
                           origin=origin,runtime=pd.DataFrame(runtime),a1=pd.DataFrame(a1),audit=audit)
