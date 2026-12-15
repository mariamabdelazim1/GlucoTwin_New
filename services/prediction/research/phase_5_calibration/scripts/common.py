"""Shared Phase 5 persistent patient-calibration infrastructure."""
from __future__ import annotations
import hashlib, importlib.util, json, math, platform, random, sys, time
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from torch.utils.data import DataLoader, TensorDataset

HERE=Path(__file__).resolve(); ROOT=HERE.parents[1]; PREDICTION=HERE.parents[3]; REPO=HERE.parents[5]
RESULTS=ROOT/"results"; CACHE=ROOT/"cache"; FIGURES=ROOT/"figures"; LOGS=ROOT/"logs"
for directory in [RESULTS,CACHE,FIGURES,LOGS]: directory.mkdir(parents=True,exist_ok=True)
spec=importlib.util.spec_from_file_location("phase4_common",PREDICTION/"research/phase_4_loss/scripts/common.py"); p4=importlib.util.module_from_spec(spec); sys.modules["phase4_common"]=p4; spec.loader.exec_module(p4)
optimize=p4.optimize; initialize_state=p4.initialize_state; predict_from_state=p4.predict_from_state
PARAMS=p4.PARAMS; LOWER=p4.LOWER; UPPER=p4.UPPER; NOMINAL=p4.NOMINAL; DATASET=p4.DATASET; BASELINE=p4.BASELINE
EXPECTED_CHECKPOINT_SHA=p4.EXPECTED_CHECKPOINT_SHA; AUTHORIZED_DATASET_SHA=p4.AUTHORIZED_DATASET_SHA
load_contract=p4.load_contract; build_model=p4.build_model; build_windows=p4.build_windows; inner_split=p4.inner_split; long_arrays=p4.long_arrays; sha256=p4.sha256; write_json=p4.write_json
MODEL_PARAMETERS={"P1":["tmax_i","tmax_g"],"P2":["tmax_i","tmax_g","egp0"],"P3":["shared_si","tmax_i","tmax_g"],"P4":PARAMS,"P5":PARAMS}

def patient_groups(frame): return {(d,p):g.reset_index(drop=True) for (d,p),g in frame.groupby(["dataset","patient_id"],sort=True)}
def correction_vector(kind,delta):
    zero=delta.new_zeros(())
    if kind=="P1": return torch.stack([zero,zero,zero,delta[0],delta[1],zero,zero])
    if kind=="P2": return torch.stack([zero,zero,zero,delta[0],delta[1],delta[2],zero])
    if kind=="P3": return torch.stack([delta[0],delta[0],delta[0],delta[1],delta[2],zero,zero])
    if kind=="P4": return delta
    raise ValueError(kind)
def apply_correction(theta,kind,delta):
    full=correction_vector(kind,delta); return torch.clamp(theta*torch.exp(full),torch.as_tensor(LOWER,device=theta.device),torch.as_tensor(UPPER,device=theta.device))

def historical_episodes(group,cutoff,days,steps=24,max_episodes=28):
    cutoff=pd.Timestamp(cutoff); timestamps=pd.to_datetime(group.timestamp); cutoff_index=int(timestamps.searchsorted(cutoff,side="right")-1); earliest=cutoff-pd.Timedelta(days=days); candidates=[]
    for i in range(288,cutoff_index-steps+1,12):
        if timestamps.iloc[i]<earliest or timestamps.iloc[i+steps]>cutoff: continue
        if group.source_minute_count.iloc[i-288:i+steps+1].eq(5).all(): candidates.append(i)
    if len(candidates)>max_episodes:
        positions=np.linspace(0,len(candidates)-1,max_episodes,dtype=int); candidates=[candidates[int(j)] for j in positions]
    if any(timestamps.iloc[i+steps]>cutoff for i in candidates):
        raise AssertionError("calibration target extends beyond the simulation origin")
    arrays=[[],[],[],[],[]]
    for i in candidates:
        arrays[0].append(group.loc[i-288:i,list(optimize.FEATURES)].to_numpy(np.float32)); arrays[1].append(group.cgm_mg_dl.iloc[i-72:i+1].to_numpy(np.float32)); arrays[2].append(group.loc[i-72:i-1,["basal_rate_u_per_hour","bolus_u","consumed_carbs_g"]].to_numpy(np.float32)); arrays[3].append(group.loc[i:i+steps-1,["basal_rate_u_per_hour","bolus_u","consumed_carbs_g"]].to_numpy(np.float32)); arrays[4].append(group.cgm_mg_dl.iloc[i+1:i+steps+1].to_numpy(np.float32))
    if not candidates: return None
    return tuple(torch.from_numpy(np.stack(x)) for x in arrays),candidates

def frozen_theta(model,histories):
    with torch.no_grad(): return model(histories).detach().clone()
def calibrated_prediction(theta,gh,replay,future):
    # Autograd-compatible equivalent of the inherited six-hour replay: initialize
    # from basal equilibrium, replay 72 consumed-input intervals, and realign Q1
    # to every observed CGM boundary while carrying all other states forward.
    # Recompute the replay for every candidate correction. The replay state is a
    # stop-gradient boundary for efficiency; gradients still traverse the entire
    # uncorrected historical-prediction rollout after that recomputed state.
    with torch.no_grad():
        replay_theta=theta.detach(); si1,si2,si3,tmax_i,_,_,_=replay_theta.unbind(-1); basal_m_u_min=replay[:,0,0]*1000/60; insulin=basal_m_u_min/(.138*.12*70); x1,x2,x3=si1*insulin,si2*insulin,si3*insulin; q1=gh[:,0]/18.01559*(.16*70); zero=torch.zeros_like(q1)
        state=torch.stack((q1,x1*q1/(.066+x2),basal_m_u_min*tmax_i,basal_m_u_min*tmax_i,insulin,x1,x2,x3,zero,zero),-1)
        for interval in range(72):
            state=optimize.advance(state,replay_theta,replay[:,interval],70.,5); observed=gh[:,interval+1]/18.01559*(.16*70); state=torch.cat((observed[:,None],state[:,1:]),-1)
    predictions=[]
    for interval in range(future.shape[1]):
        state=optimize.advance(state,theta,future[:,interval],70.,5); predictions.append(state[:,0]/(.16*70)*18.01559)
    return torch.stack(predictions,1)

def calibration_objective(base,kind,delta,gh,replay,future,target,lambda_c,lambda_p,steps):
    """Evaluate one correction vector without mutating it."""
    theta=apply_correction(base,kind,delta); prediction=calibrated_prediction(theta,gh,replay,future); endpoint_indexes=[5,11,23] if steps<=24 else [23,47,71]; endpoint=torch.stack([prediction[:,j]-target[:,j] for j in endpoint_indexes],1)/50
    glucose=.5*endpoint.square().mean()+.5*torch.nn.functional.smooth_l1_loss(endpoint,torch.zeros_like(endpoint),beta=1.); correction=lambda_c*delta.square().mean(); population=lambda_p*torch.log(theta/torch.as_tensor(NOMINAL)).square().mean(); return glucose+correction+population,glucose,population,prediction

def is_strict_finite_improvement(value,best_value):
    """Return true only for a finite improvement outside numerical tie tolerance."""
    tolerance=max(1e-10,1e-8*abs(best_value)); return math.isfinite(value) and value<best_value-tolerance

def calibrate(model,group,cutoff,kind,days,lambda_c,lambda_p=.001,steps=24,max_iterations=30,lr=.05,max_episodes=28):
    started=time.perf_counter(); built=historical_episodes(group,cutoff,days,steps,max_episodes)
    dimensions=len(MODEL_PARAMETERS[kind]) if kind!="P5" else 7
    if built is None: return {"success":False,"reason":"insufficient_history","delta":np.zeros(dimensions),"runtime_seconds":time.perf_counter()-started,"episodes":0,"iterations":0}
    (histories,gh,replay,future,target),indexes=built; model.eval(); base=frozen_theta(model,histories)
    if kind=="P5":
        median=torch.median(base,dim=0).values; theta=median.expand_as(base)
        with torch.no_grad(): prediction=calibrated_prediction(theta,gh,replay,future); indexes_eval=[5,11,23] if steps<=24 else [23,47,71]; historical_mae=float(torch.stack([(prediction[:,j]-target[:,j]).abs() for j in indexes_eval],1).mean())
        return {"success":True,"reason":"median","delta":np.zeros(7),"median":median.numpy(),"runtime_seconds":time.perf_counter()-started,"episodes":len(histories),"iterations":0,"initial_loss":np.nan,"final_loss":np.nan,"historical_mae_mg_dl":historical_mae,"population_penalty":float(torch.log(median/torch.as_tensor(NOMINAL)).square().mean()),"bound_saturation":0.0}
    delta=torch.zeros(dimensions,requires_grad=True); optimizer=torch.optim.Adam([delta],lr=lr); stable=0; evaluated=[]; updates_completed=0; stop_reason="max_iterations"
    with torch.no_grad(): initial,initial_glucose,initial_population,_=calibration_objective(base,kind,delta.detach(),gh,replay,future,target,lambda_c,lambda_p,steps)
    if not torch.isfinite(initial): return {"success":False,"reason":"nonfinite_initial_loss","delta":np.zeros(dimensions),"runtime_seconds":time.perf_counter()-started,"episodes":len(histories),"iterations":0}
    best=(float(initial),delta.detach().clone(),0,float(initial_glucose),float(initial_population)); evaluated.append({"iteration":0,"loss":float(initial),"delta":delta.detach().tolist()})
    for update in range(1,max_iterations+1):
        optimizer.zero_grad(set_to_none=True); loss,_,_,_=calibration_objective(base,kind,delta,gh,replay,future,target,lambda_c,lambda_p,steps)
        if not torch.isfinite(loss): stop_reason="nonfinite_loss_retained_best"; break
        loss.backward(); grad=float(torch.nn.utils.clip_grad_norm_([delta],5.))
        if not math.isfinite(grad): stop_reason="nonfinite_gradient_retained_best"; break
        optimizer.step(); delta.data.clamp_(-math.log(2),math.log(2)); updates_completed=update
        with torch.no_grad(): evaluated_loss,glucose,population,_=calibration_objective(base,kind,delta.detach(),gh,replay,future,target,lambda_c,lambda_p,steps)
        if not torch.isfinite(evaluated_loss): stop_reason="nonfinite_post_update_retained_best"; break
        value=float(evaluated_loss); evaluated.append({"iteration":update,"loss":value,"delta":delta.detach().tolist()})
        # Numerical ties retain the earlier candidate, including the initial zero.
        if is_strict_finite_improvement(value,best[0]): best=(value,delta.detach().clone(),update,float(glucose),float(population))
        if abs(evaluated[-2]["loss"]-value)<=1e-5*max(1,abs(evaluated[-2]["loss"])): stable+=1
        else: stable=0
        if stable>=5: stop_reason="converged"; break
    best_loss,best_delta,best_iteration,glucose_loss,population_penalty=best
    with torch.no_grad(): recomputed,recomputed_glucose,recomputed_population,final_prediction=calibration_objective(base,kind,best_delta,gh,replay,future,target,lambda_c,lambda_p,steps)
    recomputed_loss=float(recomputed); reproduction_error=abs(recomputed_loss-best_loss); tolerance=max(1e-7,1e-6*abs(best_loss))
    if not math.isfinite(recomputed_loss) or reproduction_error>tolerance: return {"success":False,"reason":"best_loss_reproduction_failed","delta":np.zeros(dimensions),"runtime_seconds":time.perf_counter()-started,"episodes":len(histories),"iterations":best_iteration,"reproduction_error":reproduction_error}
    theta=apply_correction(base,kind,best_delta); fraction=(torch.log(theta)-torch.log(torch.as_tensor(LOWER)))/(torch.log(torch.as_tensor(UPPER))-torch.log(torch.as_tensor(LOWER))); saturation=float(((fraction<=.01)|(fraction>=.99)).float().mean()); indexes_eval=[5,11,23] if steps<=24 else [23,47,71]; historical_mae=float(torch.stack([(final_prediction[:,j]-target[:,j]).abs() for j in indexes_eval],1).mean())
    return {"success":True,"reason":stop_reason,"delta":best_delta.numpy(),"runtime_seconds":time.perf_counter()-started,"episodes":len(histories),"iterations":best_iteration,"updates_completed":updates_completed,"initial_loss":float(initial),"final_loss":best_loss,"recomputed_best_loss":recomputed_loss,"best_loss_reproduction_error":reproduction_error,"zero_retained":best_iteration==0,"glucose_loss":float(recomputed_glucose),"historical_mae_mg_dl":historical_mae,"population_penalty":float(recomputed_population),"bound_saturation":saturation,"history":[row["loss"] for row in evaluated],"evaluated_candidates":evaluated}

def corrected_theta(base,kind,result):
    if not result.get("success",False): return base
    if kind=="P5": return torch.as_tensor(result["median"],dtype=base.dtype).expand_as(base)
    return apply_correction(base,kind,torch.as_tensor(result["delta"],dtype=base.dtype))

def metrics(error):
    error=np.asarray(error); return {"mae_mg_dl":float(np.abs(error).mean()),"rmse_mg_dl":float(np.sqrt(np.mean(error**2))),"bias_mg_dl":float(error.mean())}
