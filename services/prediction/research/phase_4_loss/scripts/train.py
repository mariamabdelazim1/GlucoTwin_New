#!/usr/bin/env python3
from common import *

def point_metrics(model,dataset,indexes):
    subset=Subset(dataset,indexes.tolist()); predictions=[]; targets=[]
    with torch.inference_mode():
        for history,future,target in DataLoader(subset,batch_size=256):
            theta=model(history); predictions.append(optimize.simulate(history,future,theta,70.,5).numpy()); targets.append(target.numpy())
    prediction=np.concatenate(predictions); target=np.concatenate(targets); result={}
    for minutes in [30,60,120]:
        i=minutes//5-1; p=prediction[:,i]; y=target[:,i]; truth=y<70; called=p<70; tp=int((truth&called).sum()); fp=int((~truth&called).sum()); fn=int((truth&~called).sum()); denom=2*tp+fp+fn
        result.update({f"mae_{minutes}":float(np.abs(p-y).mean()),f"bias_{minutes}":float((p-y).mean()),f"recall_{minutes}":tp/(tp+fn) if tp+fn else np.nan,f"precision_{minutes}":tp/(tp+fp) if tp+fp else (0. if tp+fn else np.nan),f"f1_{minutes}":2*tp/denom if denom else np.nan})
    return result

def main():
    loaded,frame,_=load_contract(); dataset,records=build_windows(frame,"development",24,128,42); train_idx,selection_idx,held=inner_split(records); target=dataset.tensors[2][train_idx]
    def normalized(config):
        config=dict(config); strength=float(config.get("low_strength",0))
        if strength: config["low_normalizer"]=float((1+strength*torch.sigmoid((70-target)/5)+2*strength*torch.sigmoid((54-target)/4)).mean())
        return config
    history=[]; screen=[]
    candidates=[("A1",{})]+[("L1",{"horizon_strength":x}) for x in [.25,.5,1.0]]+[("L2",normalized({"low_strength":x})) for x in [.25,.5,1.0]]+[("L3",{"asym_strength":x}) for x in [.05,.1,.25]]
    for kind,config in candidates:
        model,rows,summary,path=train_run(kind,config,42,dataset,train_idx,selection_idx,loaded,2,"component_screen"); history+=rows; screen.append({**summary,**point_metrics(model,dataset,selection_idx),"checkpoint":str(path.relative_to(REPO)),"checkpoint_sha256":sha256(path)})
    table=pd.DataFrame(screen); baseline=table[table.model=="A1"].iloc[0]
    l1=table[table.model=="L1"].sort_values("mae_120").iloc[0]
    def choose(kind):
        choices=table[table.model==kind].copy(); choices=choices[(choices.mae_120<=baseline.mae_120+.5)&(choices.bias_120>=baseline.bias_120-2)]
        choices["event_score"]=choices[["f1_30","f1_60","f1_120"]].mean(axis=1); return choices.sort_values(["event_score","mae_120"],ascending=[False,True]).iloc[0]
    l2=choose("L2"); l3=choose("L3")
    configs={"A1":{},"L1":l1.config,"L2":l2.config,"L3":l3.config}; configs={k:(json.loads(v) if isinstance(v,str) else v) for k,v in configs.items()}; configs["L4"]={**configs["L1"],**configs["L2"]}; configs["L5"]={**configs["L4"],**configs["L3"]}
    for kind in ["L4","L5"]:
        model,rows,summary,path=train_run(kind,configs[kind],42,dataset,train_idx,selection_idx,loaded,2,"combination_screen"); history+=rows; screen.append({**summary,**point_metrics(model,dataset,selection_idx),"checkpoint":str(path.relative_to(REPO)),"checkpoint_sha256":sha256(path)})
    pd.DataFrame(screen).to_csv(RESULTS/"coefficient_screen.csv",index=False)
    budget=[]
    for kind in ["A1","L1","L2","L3","L4","L5"]:
        model,rows,summary,path=train_run(kind,configs[kind],42,dataset,train_idx,selection_idx,loaded,20,"budget_screen"); history+=rows; payload=torch.load(path,map_location="cpu",weights_only=False)
        for epochs in [4,8,12,20]:
            probe=build_model(loaded); probe.load_state_dict(payload["milestone_states"][epochs]); probe.eval(); row=next(x for x in rows if x["epoch"]==epochs); budget.append({"model":kind,"epochs":epochs,"selection_base":row["selection_base"],**point_metrics(probe,dataset,selection_idx)})
    budget_table=pd.DataFrame(budget); means=budget_table.groupby("epochs").selection_base.mean(); best=means.min(); selected_epochs=int(means[means<=best+.0005].index.min()); budget_table["mean_selection_base"]=budget_table.epochs.map(means); budget_table["selected"]=budget_table.epochs.eq(selected_epochs); budget_table.to_csv(RESULTS/"budget_search.csv",index=False)
    locked={"locked_before_validation":True,"selection_source":"patient-disjoint development only","inner_training_patients":13,"inner_training_windows":len(train_idx),"inner_selection_patients":held,"inner_selection_windows":len(selection_idx),"component_configs":configs,"selected_epochs":selected_epochs,"candidate_epochs":[4,8,12,20],"budget_mean_selection_base":means.to_dict(),"final_models":["A1","L1","L2","L3","L4","L5"],"final_seeds":[42,123,456],"thresholds":{"hypoglycemia_recall_or_f1_absolute_improvement":.05,"precision_deterioration":.05,"false_alerts_per_patient_day_increase":.25,"mae_120_deterioration_mg_dl":.5,"open_loop_deterioration_mg_dl":1.0,"bias_floor_change_mg_dl":-2.0},"test_prohibited":True}; write_json(RESULTS/"locked_selection.json",locked)
    all_idx=np.arange(len(dataset)); empty=np.array([],dtype=int); runs=[]
    for kind in locked["final_models"]:
        for seed in locked["final_seeds"]:
            model,rows,summary,path=train_run(kind,configs[kind],seed,dataset,all_idx,empty,loaded,selected_epochs,"final"); history+=rows; runs.append({**summary,"checkpoint":str(path.relative_to(REPO)),"checkpoint_sha256":sha256(path)})
    pd.DataFrame(history).to_csv(RESULTS/"training_history.csv",index=False); pd.DataFrame([{**x,"config":json.dumps(x["config"],sort_keys=True)} for x in runs]).to_csv(RESULTS/"final_runs.csv",index=False); write_json(RESULTS/"training_summary.json",{"locked_selection":locked,"runs":runs,"development_patients":17,"training_windows":len(dataset),"validation_used":False,"test_used":False,"total_runtime_seconds":sum(pd.DataFrame(history).groupby("run_id").elapsed_seconds.max())}); print(json.dumps(locked,indent=2))
if __name__=="__main__": main()
