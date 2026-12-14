"""Shared isolated Phase 3 infrastructure."""
from __future__ import annotations
import hashlib, json, math, platform, random, sys, time
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.utils.data import DataLoader, Subset, TensorDataset

HERE=Path(__file__).resolve();ROOT=HERE.parents[1];PREDICTION=HERE.parents[3];REPO=HERE.parents[5]
RESULTS=ROOT/"results";CHECKPOINTS=ROOT/"checkpoints";LOGS=ROOT/"logs";FIGURES=ROOT/"figures";CACHE=ROOT/"cache"
for directory in [RESULTS,CHECKPOINTS,LOGS,FIGURES,CACHE]:directory.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(PREDICTION));sys.path.insert(0,str(PREDICTION/"research/phase_0_5_baseline/scripts"))
import optimize  # noqa: E402
import evaluate_baseline as phase05  # noqa: E402
from architectures import OriginalFourFeature,TimeAwareGRU  # noqa: E402
from bolus_optimization.physiology import initialize_state,predict_from_state  # noqa: E402

PARAMS=list(optimize.PARAM_NAMES);LOWER=np.asarray(optimize.LOWER,np.float32);UPPER=np.asarray(optimize.UPPER,np.float32);NOMINAL=np.asarray(optimize.NOMINAL,np.float32)
DATASET=PREDICTION/"model_ready_5min.parquet";BASELINE=PREDICTION/"baseline/model.pt"
EXPECTED_CHECKPOINT_SHA="0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac";AUTHORIZED_DATASET_SHA="21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017";EXPECTED_DATASET_SHA="95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d"

def sha256(path):
    digest=hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""):digest.update(block)
    return digest.hexdigest()

def write_json(path,value):Path(path).write_text(json.dumps(value,indent=2,default=str,allow_nan=False)+"\n")
def seed_all(seed):random.seed(seed);np.random.seed(seed);torch.manual_seed(seed);torch.use_deterministic_algorithms(True,warn_only=True)

def load_contract():
    loaded,error=phase05.authorized_load();frame,compatibility=phase05.load_and_validate(loaded,error)
    if sha256(BASELINE)!=EXPECTED_CHECKPOINT_SHA or sha256(DATASET)!=AUTHORIZED_DATASET_SHA:raise ValueError("Authorized Phase 3 source pair changed")
    if loaded.checkpoint["data_sha256"]!=EXPECTED_DATASET_SHA:raise ValueError("Checkpoint dataset provenance changed")
    return loaded,frame,compatibility

def native_model(loaded):
    model=optimize.ParameterGRU(loaded.checkpoint["state_dict"]["mean"],loaded.checkpoint["state_dict"]["scale"]);model.load_state_dict(loaded.checkpoint["state_dict"]);return model

def build_model(kind,loaded):
    native=native_model(loaded)
    return OriginalFourFeature(native) if kind in ("A0","A1") else TimeAwareGRU(native)

def encode_minutes(minutes):
    angle=2*np.pi*np.asarray(minutes,dtype=np.float64)/1440
    return np.stack((np.sin(angle),np.cos(angle)),-1).astype(np.float32)

def clock_sequence(timestamps):
    ts=pd.DatetimeIndex(timestamps)
    if len(ts)!=289:raise ValueError(len(ts))
    # Each source row denotes [t,t+5m); each three-row aggregate denotes [t,t+15m), midpoint t+7.5m.
    aggregate_start=ts[:-1][::3];representative=aggregate_start+pd.Timedelta(minutes=7,seconds=30)
    all_times=representative.append(pd.DatetimeIndex([ts[-1]]));minutes=all_times.hour*60+all_times.minute+all_times.second/60
    return encode_minutes(minutes)

def rotate_clock(clock,offset_minutes):
    angle=2*np.pi*offset_minutes/1440;c,s=np.cos(angle),np.sin(angle);result=clock.copy()
    result[:,0]=clock[:,0]*c+clock[:,1]*s;result[:,1]=clock[:,1]*c-clock[:,0]*s
    return result.astype(np.float32)

def deterministic_offset(dataset,patient,origin,seed=42):
    digest=hashlib.sha256(f"{seed}|{dataset}|{patient}|{pd.Timestamp(origin).isoformat()}".encode()).digest()
    return int.from_bytes(digest[:8],"little")%1440

def build_windows(frame,split,horizon,per_patient,seed,stride=24):
    histories=[];clocks=[];random_clocks=[];futures=[];targets=[];records=[];rng=np.random.default_rng(seed)
    for (dataset,patient),group in frame[frame.split==split].groupby(["dataset","patient_id"],sort=True):
        group=group.reset_index(drop=True);values=group[list(optimize.FEATURES)].to_numpy(np.float32);candidates=[]
        for index in range(288,len(group)-horizon,stride):
            window=group.iloc[index-288:index+horizon+1]
            if not window.source_minute_count.eq(5).all():continue
            candidates.append(index)
        if per_patient and len(candidates)>per_patient:candidates=sorted(rng.choice(candidates,per_patient,replace=False).tolist())
        for index in candidates:
            origin=group.timestamp.iloc[index];history_clock=clock_sequence(group.timestamp.iloc[index-288:index+1]);offset=deterministic_offset(dataset,patient,origin)
            histories.append(values[index-288:index+1]);clocks.append(history_clock);random_clocks.append(rotate_clock(history_clock,offset));futures.append(values[index:index+horizon,1:]);targets.append(values[index+1:index+horizon+1,0])
            records.append({"dataset":dataset,"patient_id":patient,"split":split,"origin":origin,"random_clock_offset_minutes":offset})
    tensors=[torch.from_numpy(np.stack(x)) for x in [histories,clocks,random_clocks,futures,targets]]
    return TensorDataset(*tensors),pd.DataFrame(records)

def inner_split(records):
    patients=sorted(records.patient_id.unique());held=patients[::4][:4];validation=np.flatnonzero(records.patient_id.isin(held));training=np.flatnonzero(~records.patient_id.isin(held));return training,validation,held

def selected_clock(kind,actual,randomized):return randomized if kind=="T2" else actual

def original_loss(prediction,target,theta):
    forecast=.5*((prediction-target)/50).square().mean()+.5*nn.functional.smooth_l1_loss(prediction/50,target/50,beta=1.)
    prior=1e-4*torch.log(theta/torch.as_tensor(NOMINAL,device=theta.device)).square().mean();return forecast,prior

@torch.inference_mode()
def evaluate_loss(model,kind,dataset,indexes):
    model.eval();total=forecast=prior=count=0.
    for history,clock,random_clock,future,target in DataLoader(Subset(dataset,indexes.tolist()),batch_size=256):
        theta=model(history,selected_clock(kind,clock,random_clock));prediction=optimize.simulate(history,future,theta,70.,5);f,p=original_loss(prediction,target,theta);n=len(history);total+=n*(f+p).item();forecast+=n*f.item();prior+=n*p.item();count+=n
    return total/count,forecast/count,prior/count

def train_run(kind,seed,dataset,train_indexes,selection_indexes,loaded,epochs,stage,resume=True):
    run_id=f"{stage}_{kind}_seed{seed}_epochs{epochs}";path=CHECKPOINTS/f"{run_id}.pt"
    if path.exists() and resume:
        payload=torch.load(path,map_location="cpu",weights_only=False);return payload["model"],payload["history"],payload["summary"],path
    seed_all(seed);torch.set_num_threads(1);model=build_model(kind,loaded);optimizer=torch.optim.AdamW(model.parameters(),lr=2.5e-4,weight_decay=1e-5)
    loader=DataLoader(Subset(dataset,train_indexes.tolist()),batch_size=256,shuffle=True,generator=torch.Generator().manual_seed(seed));rows=[];started=time.time();milestones={4,8,12,20};states={}
    for epoch in range(1,epochs+1):
        model.train();sums=np.zeros(3);count=0;gradient_norms=[]
        for history,clock,random_clock,future,target in loader:
            optimizer.zero_grad(set_to_none=True);theta=model(history,selected_clock(kind,clock,random_clock));prediction=optimize.simulate(history,future,theta,70.,5);forecast,prior=original_loss(prediction,target,theta);loss=forecast+prior
            if not torch.isfinite(loss):raise RuntimeError(f"Nonfinite {run_id}")
            loss.backward();gradient_norms.append(float(torch.nn.utils.clip_grad_norm_(model.parameters(),1.0)));optimizer.step();n=len(history);sums+=n*np.array([loss.item(),forecast.item(),prior.item()]);count+=n
        selection=evaluate_loss(model,kind,dataset,selection_indexes) if len(selection_indexes) else (math.nan,math.nan,math.nan)
        clock_norm=float(model.clock_input_weights.norm().detach()) if hasattr(model,"clock_input_weights") else 0.
        row={"run_id":run_id,"stage":stage,"model":kind,"seed":seed,"epoch":epoch,"learning_rate":optimizer.param_groups[0]["lr"],"train_total":sums[0]/count,"train_forecast":sums[1]/count,"train_prior":sums[2]/count,"selection_total":selection[0],"selection_forecast":selection[1],"gradient_norm_mean":np.mean(gradient_norms),"clock_weight_norm":clock_norm,"elapsed_seconds":time.time()-started,"numerical_failures":0}
        rows.append(row)
        if epoch in milestones:states[epoch]={k:v.detach().cpu().clone() for k,v in model.state_dict().items()}
        print(f"{run_id} epoch {epoch}/{epochs} train={row['train_forecast']:.5f} select={row['selection_forecast']:.5f} clock={clock_norm:.5f} grad={row['gradient_norm_mean']:.3f} elapsed={row['elapsed_seconds']:.1f}s",flush=True)
    summary={"run_id":run_id,"model":kind,"seed":seed,"epochs":epochs,"runtime_seconds":time.time()-started,"training_windows":len(train_indexes),"selection_windows":len(selection_indexes),"final_clock_weight_norm":rows[-1]["clock_weight_norm"]}
    torch.save({"model":model,"state_dict":model.state_dict(),"milestone_states":states,"history":rows,"summary":summary,"source_checkpoint_sha256":EXPECTED_CHECKPOINT_SHA},path)
    return model,rows,summary,path

def long_arrays(frame):
    selected=pd.read_csv(PREDICTION/"research/phase_1_sensitivity/results/selected_episodes.csv");selected=selected[selected.split=="validation"].reset_index(drop=True)
    histories=[];clocks=[];random_clocks=[];gh=[];replay=[];future=[];target=[];grouped={(d,p):g.reset_index(drop=True) for (d,p),g in frame.groupby(["dataset","patient_id"])}
    for row in selected.itertuples():
        g=grouped[(row.dataset,row.patient_id)];i=int(row.local_index);timestamps=g.timestamp.iloc[i-288:i+1];clock=clock_sequence(timestamps);offset=deterministic_offset(row.dataset,row.patient_id,row.origin)
        histories.append(g.loc[i-288:i,list(optimize.FEATURES)].to_numpy(np.float32));clocks.append(clock);random_clocks.append(rotate_clock(clock,offset));gh.append(g.cgm_mg_dl.iloc[i-72:i+1].to_numpy(np.float32));replay.append(g.loc[i-72:i-1,["basal_rate_u_per_hour","bolus_u","consumed_carbs_g"]].to_numpy(np.float32));future.append(g.loc[i:i+575,["basal_rate_u_per_hour","bolus_u","consumed_carbs_g"]].to_numpy(np.float32));target.append(g.cgm_mg_dl.iloc[i+1:i+577].to_numpy(np.float32))
    tensors=[torch.from_numpy(np.stack(x)) for x in [histories,clocks,random_clocks,gh,replay,future]]
    return selected,*tensors,np.stack(target)

def model_parameters(model):return sum(p.numel() for p in model.parameters() if p.requires_grad)
