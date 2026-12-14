"""Shared isolated Phase 4 loss-experiment infrastructure."""
from __future__ import annotations
import hashlib, json, math, platform, random, sys, time
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.utils.data import DataLoader, Subset, TensorDataset

HERE=Path(__file__).resolve(); ROOT=HERE.parents[1]; PREDICTION=HERE.parents[3]; REPO=HERE.parents[5]
RESULTS=ROOT/"results"; CHECKPOINTS=ROOT/"checkpoints"; LOGS=ROOT/"logs"; FIGURES=ROOT/"figures"; CACHE=ROOT/"cache"
for directory in [RESULTS,CHECKPOINTS,LOGS,FIGURES,CACHE]: directory.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(PREDICTION)); sys.path.insert(0,str(PREDICTION/"research/phase_0_5_baseline/scripts"))
import optimize  # noqa: E402
import evaluate_baseline as phase05  # noqa: E402
from bolus_optimization.physiology import initialize_state,predict_from_state  # noqa: E402

PARAMS=list(optimize.PARAM_NAMES); LOWER=np.asarray(optimize.LOWER,np.float32); UPPER=np.asarray(optimize.UPPER,np.float32); NOMINAL=np.asarray(optimize.NOMINAL,np.float32)
DATASET=PREDICTION/"model_ready_5min.parquet"; BASELINE=PREDICTION/"baseline/model.pt"
EXPECTED_CHECKPOINT_SHA="0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac"; AUTHORIZED_DATASET_SHA="21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017"; EXPECTED_DATASET_SHA="95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d"

def sha256(path):
    digest=hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""): digest.update(block)
    return digest.hexdigest()
def write_json(path,value): Path(path).write_text(json.dumps(value,indent=2,default=str,allow_nan=False)+"\n")
def seed_all(seed): random.seed(seed); np.random.seed(seed); torch.manual_seed(seed); torch.use_deterministic_algorithms(True,warn_only=True)
def load_contract():
    loaded,error=phase05.authorized_load()
    if sha256(BASELINE)!=EXPECTED_CHECKPOINT_SHA or sha256(DATASET)!=AUTHORIZED_DATASET_SHA: raise ValueError("Authorized Phase 4 source pair changed")
    if loaded.checkpoint["data_sha256"]!=EXPECTED_DATASET_SHA: raise ValueError("Checkpoint dataset provenance changed")
    # Phase 4 explicitly prohibits loading test patients. PyArrow applies this
    # predicate while reading, rather than loading the full parquet then filtering.
    frame=pd.read_parquet(DATASET,filters=[("split","in",["development","validation"])])
    frame["timestamp"]=pd.to_datetime(frame["timestamp"]); frame["cgm_measurement_timestamp"]=pd.to_datetime(frame["cgm_measurement_timestamp"])
    required=["dataset","patient_id","split","timestamp",*optimize.FEATURES,"consumed_carbs_g","source_minute_count","cgm_measurement_timestamp"]
    if sorted(frame.split.unique())!=["development","validation"]: raise ValueError("Unexpected loaded splits")
    if frame[required].isna().any().any() or not np.isfinite(frame[list(optimize.FEATURES)+["consumed_carbs_g"]].to_numpy()).all(): raise ValueError("Missing/nonfinite development-validation values")
    if (frame[["basal_rate_u_per_hour","bolus_u","carbs_g","consumed_carbs_g"]]<0).any().any() or (frame.cgm_mg_dl<=0).any(): raise ValueError("Invalid values")
    frame=frame.sort_values(["dataset","patient_id","timestamp"]).reset_index(drop=True)
    if frame.duplicated(["dataset","patient_id","timestamp"]).any(): raise ValueError("Duplicate timestamps")
    if (frame.groupby(["dataset","patient_id"]).timestamp.diff().dropna()!=pd.Timedelta(minutes=5)).any(): raise ValueError("Non-five-minute gap")
    observed={(r.dataset,r.patient_id):r.split for r in frame[["dataset","patient_id","split"]].drop_duplicates().itertuples()}; expected={key:value for key,value in phase05.checkpoint_split_map(loaded.checkpoint).items() if value in ("development","validation")}
    if observed!=expected: raise ValueError("Development-validation split mismatch")
    compatibility={"status":"compatible_for_declared_benchmark_under_authorized_hash_override","strict_production_check_result":"rejected_as_expected","strict_error":error,"override_scope":"dataset file hash only","loaded_splits":["development","validation"],"test_rows_loaded":False,"loaded_rows":len(frame),"patient_counts":frame.groupby("split").patient_id.nunique().to_dict(),"duplicate_patient_timestamps":0,"non_five_minute_gaps":0,"partial_source_intervals":int((frame.source_minute_count!=5).sum()),"feature_order":list(optimize.FEATURES)}
    return loaded,frame,compatibility
def build_model(loaded):
    model=optimize.ParameterGRU(loaded.checkpoint["state_dict"]["mean"],loaded.checkpoint["state_dict"]["scale"]); model.load_state_dict(loaded.checkpoint["state_dict"]); return model

def build_windows(frame,split,horizon,per_patient,seed,stride=24):
    histories=[]; futures=[]; targets=[]; records=[]; rng=np.random.default_rng(seed)
    for (dataset,patient),group in frame[frame.split==split].groupby(["dataset","patient_id"],sort=True):
        group=group.reset_index(drop=True); values=group[list(optimize.FEATURES)].to_numpy(np.float32); candidates=[]
        for index in range(288,len(group)-horizon,stride):
            if group.source_minute_count.iloc[index-288:index+horizon+1].eq(5).all(): candidates.append(index)
        if per_patient and len(candidates)>per_patient: candidates=sorted(rng.choice(candidates,per_patient,replace=False).tolist())
        for index in candidates:
            histories.append(values[index-288:index+1]); futures.append(values[index:index+horizon,1:]); targets.append(values[index+1:index+horizon+1,0]); records.append({"dataset":dataset,"patient_id":patient,"split":split,"origin":group.timestamp.iloc[index],"local_index":index})
    return TensorDataset(*[torch.from_numpy(np.stack(x)) for x in [histories,futures,targets]]),pd.DataFrame(records)
def inner_split(records):
    patients=sorted(records.patient_id.unique()); held=patients[::4][:4]; return np.flatnonzero(~records.patient_id.isin(held)),np.flatnonzero(records.patient_id.isin(held)),held

def component_losses(prediction,target,theta,config):
    z=(prediction-target)/50.; squared=.5*z.square(); huber=.5*nn.functional.smooth_l1_loss(prediction/50.,target/50.,beta=1.,reduction="none"); per_step=squared+huber
    horizon_strength=float(config.get("horizon_strength",0)); weights=torch.ones(prediction.shape[1],device=prediction.device)
    if horizon_strength:
        for step,multiplier in [(5,1.),(11,1.5),(17,2.),(23,2.5)]: weights[step]+=horizon_strength*multiplier
    weights=weights/weights.mean(); horizon=(per_step*weights).mean()
    low_strength=float(config.get("low_strength",0)); low_weight=1+low_strength*torch.sigmoid((70-target)/5)+2*low_strength*torch.sigmoid((54-target)/4)
    normalizer=float(config.get("low_normalizer",1.)); hypo=(per_step*low_weight/normalizer).mean()
    asym_strength=float(config.get("asym_strength",0)); low_gate=torch.sigmoid((70-target)/5); dangerous=(nn.functional.softplus((prediction-target)/10)*10/50).square(); asym=(low_gate*dangerous).mean()
    forecast=hypo if low_strength else horizon
    if low_strength and horizon_strength: forecast=(per_step*weights*low_weight/normalizer).mean()
    total_forecast=forecast+asym_strength*asym
    prior=1e-4*torch.log(theta/torch.as_tensor(NOMINAL,device=theta.device)).square().mean()
    return total_forecast,prior,{"base":per_step.mean(),"horizon":horizon,"hypo":hypo,"asym":asym}

@torch.inference_mode()
def evaluate_loss(model,dataset,indexes,config):
    sums=np.zeros(6); count=0
    for history,future,target in DataLoader(Subset(dataset,indexes.tolist()),batch_size=256):
        theta=model(history); prediction=optimize.simulate(history,future,theta,70.,5); forecast,prior,parts=component_losses(prediction,target,theta,config); n=len(history); sums+=n*np.array([forecast.item()+prior.item(),forecast.item(),prior.item(),parts["base"].item(),parts["hypo"].item(),parts["asym"].item()]); count+=n
    return sums/count

def train_run(kind,config,seed,dataset,train_indexes,selection_indexes,loaded,epochs,stage,resume=True):
    signature=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()[:8]; run_id=f"{stage}_{kind}_{signature}_seed{seed}_epochs{epochs}"; path=CHECKPOINTS/f"{run_id}.pt"
    if path.exists() and resume:
        payload=torch.load(path,map_location="cpu",weights_only=False); return payload["model"],payload["history"],payload["summary"],path
    seed_all(seed); torch.set_num_threads(1); model=build_model(loaded); optimizer=torch.optim.AdamW(model.parameters(),lr=2.5e-4,weight_decay=1e-5)
    loader=DataLoader(Subset(dataset,train_indexes.tolist()),batch_size=256,shuffle=True,generator=torch.Generator().manual_seed(seed)); rows=[]; states={}; started=time.time()
    for epoch in range(1,epochs+1):
        model.train(); sums=np.zeros(7); count=0; gradients=[]
        for history,future,target in loader:
            optimizer.zero_grad(set_to_none=True); theta=model(history); prediction=optimize.simulate(history,future,theta,70.,5); forecast,prior,parts=component_losses(prediction,target,theta,config); loss=forecast+prior
            if not torch.isfinite(loss): raise RuntimeError(f"nonfinite {run_id}")
            loss.backward(); gradients.append(float(torch.nn.utils.clip_grad_norm_(model.parameters(),1.0))); optimizer.step(); n=len(history); sums+=n*np.array([loss.item(),forecast.item(),prior.item(),parts["base"].item(),parts["horizon"].item(),parts["hypo"].item(),parts["asym"].item()]); count+=n
        selection=evaluate_loss(model,dataset,selection_indexes,config) if len(selection_indexes) else np.full(6,np.nan)
        row={"run_id":run_id,"stage":stage,"model":kind,"seed":seed,"epoch":epoch,"config":json.dumps(config,sort_keys=True),"train_total":sums[0]/count,"train_forecast":sums[1]/count,"train_prior":sums[2]/count,"train_base":sums[3]/count,"train_horizon":sums[4]/count,"train_hypo":sums[5]/count,"train_asym":sums[6]/count,"selection_total":selection[0],"selection_forecast":selection[1],"selection_base":selection[3],"selection_hypo":selection[4],"selection_asym":selection[5],"gradient_norm_mean":np.mean(gradients),"elapsed_seconds":time.time()-started,"numerical_failures":0}; rows.append(row)
        if epoch in (4,8,12,20): states[epoch]={key:value.detach().cpu().clone() for key,value in model.state_dict().items()}
        print(f"{run_id} {epoch}/{epochs} base={row['train_base']:.5f} sel={row['selection_base']:.5f} elapsed={row['elapsed_seconds']:.1f}s",flush=True)
    summary={"run_id":run_id,"model":kind,"seed":seed,"epochs":epochs,"config":config,"runtime_seconds":time.time()-started,"training_windows":len(train_indexes),"selection_windows":len(selection_indexes)}
    torch.save({"model":model,"state_dict":model.state_dict(),"milestone_states":states,"history":rows,"summary":summary,"source_checkpoint_sha256":EXPECTED_CHECKPOINT_SHA},path); return model,rows,summary,path

def long_arrays(frame):
    selected=pd.read_csv(PREDICTION/"research/phase_1_sensitivity/results/selected_episodes.csv"); selected=selected[selected.split=="validation"].reset_index(drop=True); grouped={(d,p):g.reset_index(drop=True) for (d,p),g in frame.groupby(["dataset","patient_id"])}
    histories=[]; gh=[]; replay=[]; future=[]; target=[]
    for row in selected.itertuples():
        g=grouped[(row.dataset,row.patient_id)]; i=int(row.local_index); histories.append(g.loc[i-288:i,list(optimize.FEATURES)].to_numpy(np.float32)); gh.append(g.cgm_mg_dl.iloc[i-72:i+1].to_numpy(np.float32)); replay.append(g.loc[i-72:i-1,["basal_rate_u_per_hour","bolus_u","consumed_carbs_g"]].to_numpy(np.float32)); future.append(g.loc[i:i+575,["basal_rate_u_per_hour","bolus_u","consumed_carbs_g"]].to_numpy(np.float32)); target.append(g.cgm_mg_dl.iloc[i+1:i+577].to_numpy(np.float32))
    return selected,*[torch.from_numpy(np.stack(x)) for x in [histories,gh,replay,future]],np.stack(target)
