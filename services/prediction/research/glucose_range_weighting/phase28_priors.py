"""Recorded-only personalization evidence frozen at each daily episode start.

Current trend and meal context can change along a simulated arm, but the
historical response ledger is never updated from counterfactual trajectories.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

import run_phase19_2 as phase192
import run_phase19_3 as phase193
from carb_calibration import TG
from common import optimize, read_json
from gated_residual import combine_gates, gate_feedback, low_guard, trend_gate
from residual_correction import Correction, component_correction
from run_phase3 import SCENARIOS


def contexts(announced, first_row):
    """C4's last-meal size category at each boundary, calculated forward only."""
    result = np.zeros((len(announced), announced.shape[1]), dtype=np.int8)
    last = np.full(len(announced), -1000, dtype=int)
    previous = last.copy()
    size = np.zeros(len(announced))
    for j in range(announced.shape[1]):
        new = announced[:, j] > 0.
        previous[new] = last[new]
        last[new] = j
        size[new] = announced[new, j]
        valid = ((j-last <= 24) & (first_row+last >= 288) & (last-previous >= 18) & (size >= 15.))
        result[:, j] = np.where(valid, 1+np.searchsorted([45.,75.],size,side="right"),0)
    return result


def residual_profiles(records, residual, queries, recipe, settings):
    """Exact R4 historical mean and shrinkage in each trend at episode cutoff."""
    values = np.zeros((len(queries),3,24))
    support = np.zeros((len(queries),3), dtype=int)
    threshold = recipe["trend_threshold"]
    slope=records.recent_slope_mg_dl_min.to_numpy()
    trend=np.select([slope <= -threshold, slope > threshold],[0,2],default=1)
    for patient, ix in queries.groupby("patient_id").indices.items():
        old=np.flatnonzero(records.patient_id.eq(patient).to_numpy())
        now=queries.start_timestamp.iloc[ix].to_numpy(dtype="datetime64[ns]")
        for category in range(3):
            pos=old[trend[old]==category]
            completed=records.origin.iloc[pos].to_numpy(dtype="datetime64[ns]")+np.timedelta64(120,"m")
            right=np.searchsorted(completed,now,side="right")
            left=np.searchsorted(completed,now-np.timedelta64(recipe["days"],"D"),side="left")
            counts=right-left
            eligible=counts>=settings["minimum_completed"]
            pre=np.vstack([np.zeros(24),np.cumsum(residual[pos],axis=0)])
            values[ix[eligible],category]=np.clip((pre[right[eligible]]-pre[left[eligible]])/(counts[eligible,None]+settings["support_prior"]),-recipe["cap"],recipe["cap"])
            support[ix[eligible],category]=counts[eligible]
    return values,support


def build_priors(episodes, frozen):
    _, _, _, cplan, prior, c4_lock = frozen
    previous, _, gateplan, residualplan, *_ = prior
    g2_multiplier=np.ones(len(episodes))
    c4_multiplier=np.ones((len(episodes),4))
    offsets=np.zeros((len(episodes),3,24))
    support=np.zeros((len(episodes),3),int)
    feedback_values=np.zeros((len(episodes),2))
    feedback_support=np.zeros((len(episodes),2),int)
    rule=previous["r4_rule"]
    recipe=residualplan["recipes"][rule["recipe"]]
    hist=gateplan["history"]
    gate_rules={r["rule_id"]:r for r in gateplan["rules"]}
    g1,g2=[gate_rules[k] for k in previous["gate_rule"]["components"]]
    c4_rule=c4_lock["settings"]["C4"][0]
    for split in ("development","validation"):
        prepared=phase193.prepare(split,cplan,prior,c4_lock)
        ix=np.flatnonzero(episodes.split.eq(split))
        queries=episodes.iloc[ix].reset_index(drop=True)
        mapping=prepared.records.reset_index().set_index(["patient_id","origin"])
        lookup=pd.MultiIndex.from_frame(queries[["patient_id","start_timestamp"]])
        found=mapping.reindex(lookup)["index"]
        if found.isna().any():
            raise ValueError("Original daily episode origin absent from forecast archive")
        source=found.to_numpy(int)
        assert np.all(prepared.history[source,-1,2] == 0.)
        g2_multiplier[ix]=prepared.theta[phase192.G2][source,TG]/prepared.theta[phase192.A0][source,TG]
        c4_multiplier[ix]=g2_multiplier[ix,None]
        settings={**read_json(phase192.phase7.CONFIG),**cplan["profile"]["context"]}
        labels=settings["bins"]["size"]["labels"]
        origins=prepared.records.iloc[source].reset_index(drop=True)
        repeated=pd.concat([origins]*len(labels),ignore_index=True)
        # Evaluate every possible current meal-size context at the same
        # historical cutoff, using the exact original meal-response losses.
        original_context=phase192.meal_context
        def forced_size(frame, requested, cfg):
            result=original_context(frame,requested,cfg)
            if requested is repeated:
                result["size"]=np.repeat(labels,len(origins))
            return result
        with patch.object(phase192,"meal_context",forced_size):
            profile,_=phase192.historical_profiles(prepared.data,SimpleNamespace(records=repeated),prepared.reference,settings,cplan["profile"])
        p=profile[c4_rule["days"]]
        assert (np.isnat(p.latest_response_end) | (p.latest_response_end<=repeated.origin.to_numpy(dtype="datetime64[ns]"))).all()
        raw=prepared.theta[phase192.A0][source,TG]
        base=prepared.theta[phase192.G2][source,TG]
        for col in range(len(labels)):
            sl=slice(col*len(ix),(col+1)*len(ix))
            count=p.count[sl]
            shift=np.where(count>=settings["minimum_meals"],p.log_factor[sl]-np.log(base/raw),0.)
            scale=count/(count+cplan["profile"]["support_prior"])
            c4_multiplier[ix,col+1]=np.clip(base*np.exp(c4_rule["blend"]*np.clip(scale*shift,-.35,.35)),optimize.LOWER[TG],optimize.UPPER[TG])/raw
        causal=prepared.refs[phase192.G2][SCENARIOS[1]]
        residual=prepared.target.astype(float)-causal
        offsets[ix],support[ix]=residual_profiles(prepared.records,residual,queries,recipe,residualplan["residual"])
        correction=component_correction(prepared.records,residual,"R4",recipe,residualplan["residual"])
        slope=prepared.records.recent_slope_mg_dl_min.to_numpy()[source]
        group=np.select([slope<=-recipe["trend_threshold"],slope>recipe["trend_threshold"]],[0,2],default=1)
        np.testing.assert_allclose(offsets[ix,group],correction.values[source],atol=1.e-9,rtol=0.)
        np.testing.assert_array_equal(support[ix,group],correction.support[source])
        for col,factors in enumerate((low_guard(prepared.records,causal,correction,g1["low_floor"]),trend_gate(prepared.records,correction,g2["rate"],g2["strength_floor"]))):
            evidence=gate_feedback(prepared.records,causal,residual,correction,factors,hist)
            assert (np.isnat(evidence.latest_release[source]) | (evidence.latest_release[source]<=origins.origin.to_numpy(dtype="datetime64[ns]"))).all()
            feedback_values[ix,col]=evidence.values[source,0]
            feedback_support[ix,col]=evidence.support[source]
        print(f"Frozen completed meal and residual evidence at all {len(ix)} {split} daily origins",flush=True)
    return dict(g2=g2_multiplier,c4=c4_multiplier,offset=offsets,support=support,feedback_values=feedback_values,feedback_support=feedback_support)


def gated_offsets(priors, episode_indexes, recent, proxy, gateplan, residualplan):
    """Apply unchanged Phase 15 low/trend gates to current causal candidate paths."""
    m,k,_=proxy.shape
    threshold=residualplan["recipes"][gateplan["frozen_residual_rules"][0]["recipe"]]["trend_threshold"]
    slope=(recent[:,-1,0]-recent[:,-4,0])/15.
    group=np.select([slope<=-threshold,slope>threshold],[0,2],default=1)
    rows=np.repeat(episode_indexes,k)
    values=np.repeat(priors["offset"][episode_indexes,group],k,axis=0)
    counts=np.repeat(priors["support"][episode_indexes,group],k)
    origin=np.repeat(recent[:,-1,0],k)
    slope=np.repeat(slope,k)
    records=pd.DataFrame({"origin_glucose_mg_dl":origin,"recent_slope_mg_dl_min":slope})
    release=np.full(len(rows),np.datetime64("NaT","ns"))
    correction=Correction(values,counts,release)
    locked=read_json(phase192.phase19.phase15.LOCK)["rules"]["P15-G5"]
    rules={r["rule_id"]:r for r in gateplan["rules"]}
    g1,g2=[rules[key] for key in locked["components"]]
    flat=proxy.reshape(-1,24)
    valid=np.isfinite(flat).all(axis=1)&(flat>0.).all(axis=1)
    first=low_guard(records,flat,correction,g1["low_floor"])
    second=trend_gate(records,correction,g2["rate"],g2["strength_floor"])
    feedback=[Correction(priors["feedback_values"][rows,i,None],priors["feedback_support"][rows,i],release) for i in range(2)]
    factors=combine_gates(first,second,feedback,gateplan["history"],hard_guard=first)
    factors[~valid]=0.
    return (values*factors).reshape(m,k,24)
