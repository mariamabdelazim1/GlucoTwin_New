"""Build hash-verified uncertainty indicators from the original completed history."""
from __future__ import annotations

from types import SimpleNamespace
from time import perf_counter

import numpy as np

import run_phase14 as phase14
import run_phase24 as phase24
from adaptive_selection import MODELS
from common import OUTPUTS,verify_research_assets,read_json,sha256,write_json
from phase25_forecasts import frozen_r6
from prediction_uncertainty import HORIZONS,POSITIONS,METHODS,history_error_features
from run_phase3 import SEEDS

WORK=OUTPUTS/"phase26"
NAMES={
    METHODS[0]:[f"{name}_{period}" for period in ("24h","7d")
                for name in ("mae","bias","error_sd","miss_fraction","false_low_fraction","false_high_fraction",
                             "r6_gain","completed_count")]+["last_absolute_error","last_completed_age_hours"],
    METHODS[1]:["model_std","model_range","ensemble_std","f4_seed_std","f5_seed_std","r6_seed_std",
                "r6_vs_model_mean","mean_model_path_std"],
    METHODS[2]:["origin_glucose","slope5","slope15","slope30","acceleration15",
                "abs_slope5","abs_slope15","abs_slope30","abs_acceleration",
                "glucose_sd30","delta_sd30","glucose_sd60","delta_sd60","glucose_sd120","delta_sd120"],
    METHODS[3]:["carbs60","carbs120","bolus60","bolus_iob","basal_iob","cob40","cob80",
                "minutes_since_meal","last_meal_g","minutes_since_bolus","last_bolus_u"],
}
NAMES[METHODS[4]]=[name for method in METHODS[:4] for name in NAMES[method]]+[
    "clock_sin","clock_cos","proxy_glucose","proxy_change","r6_increment","abs_r6_increment"]


def volatility(records):
    """Exact trailing CGM variability through the observed origin only."""
    split=records.split.iloc[0]
    if split not in ("development","validation") or set(records.split)!={split}:
        raise ValueError("Unauthorized volatility cohort")
    final,_=verify_research_assets()
    data=phase14.load_split(final,split)
    result=np.empty((len(records),6),dtype=np.float32)
    for patient,indices in records.groupby("patient_id").indices.items():
        g=data.frame.loc[data.frame.patient_id.eq(patient)].reset_index(drop=True)
        positions=records.iloc[indices].local_index.to_numpy(dtype=int)
        np.testing.assert_array_equal(g.timestamp.to_numpy()[positions],records.iloc[indices].origin.to_numpy())
        values=g.cgm_mg_dl.to_numpy(dtype=np.float32)
        np.testing.assert_array_equal(values[positions],records.iloc[indices].origin_glucose_mg_dl.to_numpy(dtype=np.float32))
        for k,steps in enumerate((6,12,24)):
            history=values[positions[:,None]-np.arange(steps,-1,-1)[None,:]]
            result[indices,2*k]=history.std(axis=1)
            result[indices,2*k+1]=np.diff(history,axis=1).std(axis=1)
    return result


def build_features(records,arrays,parent,r6):
    """All indicators are causal and shared between diagnostic forecast modes."""
    n=len(records)
    historical=arrays["features"][0,:,:12]
    trend=historical[:,1:5]
    u3=np.column_stack((arrays["origin"],trend,np.abs(trend),volatility(records)))
    u4=np.column_stack((historical[:,5:12],
                       np.minimum(records.minutes_since_last_meal.to_numpy(),1440.),
                       records.last_meal_size_g.to_numpy(),
                       np.minimum(records.minutes_since_last_bolus.to_numpy(),1440.),
                       records.last_bolus_size_u.to_numpy()))
    clock=2.*np.pi*(records.origin.dt.hour.to_numpy()+records.origin.dt.minute.to_numpy()/60.)/24.
    proxy=arrays["paths"][:,1]  # seed, window, model, time
    spread=proxy.std(axis=2)
    features={name:np.empty((len(SEEDS),n,3,len(NAMES[name])),dtype=np.float32) for name in METHODS[:5]}
    for h,(minutes,i) in enumerate(zip(HORIZONS,POSITIONS,strict=True)):
        values=proxy[:,:,:,i]
        ensemble=values.transpose(1,0,2).reshape(n,-1).std(axis=1)
        f4=values[:,:,MODELS.index("F4+S3")].std(axis=0)
        f5=values[:,:,MODELS.index("F5+S3")].std(axis=0)
        r6_seed=r6[:,1,:,i].std(axis=0)
        for s in range(len(SEEDS)):
            completed=history_error_features(records,r6[s,1,:,i],parent[s,1,:,i],arrays["target"][:,i],minutes)
            current=values[s]
            disagreement=np.column_stack((current.std(axis=1),np.ptp(current,axis=1),ensemble,f4,f5,r6_seed,
                                           r6[s,1,:,i]-current.mean(axis=1),spread[s].mean(axis=1)))
            tail=np.column_stack((np.sin(clock),np.cos(clock),r6[s,1,:,i],r6[s,1,:,i]-arrays["origin"],
                                  r6[s,1,:,i]-parent[s,1,:,i],np.abs(r6[s,1,:,i]-parent[s,1,:,i])))
            for name,feature in zip(METHODS[:4],(completed,disagreement,u3,u4),strict=True):
                features[name][s,:,h]=feature
            features[METHODS[4]][s,:,h]=np.column_stack((completed,disagreement,u3,u4,tail))
    if any(not np.isfinite(value).all() for value in features.values()):
        raise ValueError("Invalid uncertainty indicators")
    return features


def prepare(split,plan_sha):
    if split not in ("development","validation"):
        raise ValueError("Phase 26 prohibits testing access")
    records,arrays,cache,a1=phase24.load_source(split)
    parent,r6,r6_commit=frozen_r6(arrays)
    identity={"split":split,"source":cache["identity"],"source_files":cache["files"],
              "r6_lock_commit":r6_commit,"phase26_plan_sha256":plan_sha}
    file=WORK/f"{split}_features.npz"
    metadata=WORK/f"{split}_features.json"
    if metadata.exists():
        meta=read_json(metadata)
        if meta["identity"]!=identity or meta["sha256"]!=sha256(file):
            raise ValueError("Historical feature cache identity changed")
        with np.load(file,allow_pickle=False) as store:
            features={name:store[name] for name in store.files}
    else:
        WORK.mkdir(parents=True,exist_ok=True)
        start=perf_counter()
        features=build_features(records,arrays,parent,r6)
        np.savez(file,**features)
        meta={"identity":identity,"sha256":sha256(file),"windows":len(records),
              "feature_names":NAMES,"seconds":perf_counter()-start}
        write_json(metadata,meta)
    return SimpleNamespace(records=records,arrays=arrays,features=features,parent=parent,r6=r6,
                          cache=meta,a1=a1,source_cache=cache)
