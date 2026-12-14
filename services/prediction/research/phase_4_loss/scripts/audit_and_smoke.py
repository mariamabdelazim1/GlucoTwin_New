#!/usr/bin/env python3
from common import *

def main():
    loaded,frame,compatibility=load_contract(); dataset,records=build_windows(frame,"development",24,128,42); train_idx,selection_idx,held=inner_split(records); history,future,target=dataset.tensors
    distributions=[]
    for scope,indexes in [("all_development",np.arange(len(dataset))),("inner_training",train_idx),("inner_selection",selection_idx)]:
        values=target[indexes].numpy()
        for step in [6,12,18,24]:
            y=values[:,step-1]; distributions.append({"scope":scope,"horizon_minutes":step*5,"observations":len(y),"below_54":int((y<54).sum()),"below_70":int((y<70).sum()),"normal_70_180":int(((y>=70)&(y<=180)).sum()),"above_180":int((y>180).sum()),"above_250":int((y>250).sum()),"below_70_percent":100*float((y<70).mean())})
        flat=values.reshape(-1); distributions.append({"scope":scope,"horizon_minutes":0,"observations":len(flat),"below_54":int((flat<54).sum()),"below_70":int((flat<70).sum()),"normal_70_180":int(((flat>=70)&(flat<=180)).sum()),"above_180":int((flat>180).sum()),"above_250":int((flat>250).sum()),"below_70_percent":100*float((flat<70).mean())})
    pd.DataFrame(distributions).to_csv(RESULTS/"target_distribution.csv",index=False)
    model=build_model(loaded).eval(); batch=[x[:32] for x in dataset.tensors]; h,f,y=batch
    theta=model(h); prediction=optimize.simulate(h,f,theta,70.,5)
    zero_configs=[{}, {"horizon_strength":0.0},{"low_strength":0.0,"low_normalizer":1.0},{"asym_strength":0.0},{"horizon_strength":0.0,"low_strength":0.0,"asym_strength":0.0,"low_normalizer":1.0}]
    losses=[component_losses(prediction,y,theta,c)[0] for c in zero_configs]
    equivalence=max(float(abs(x-losses[0]).detach()) for x in losses)
    gradients=[]
    for name,config in [("base",{}),("horizon",{"horizon_strength":.5}),("hypo",{"low_strength":.5,"low_normalizer":1.0}),("asymmetric",{"asym_strength":.1})]:
        probe=build_model(loaded); probe.zero_grad(); t=probe(h); p=optimize.simulate(h,f,t,70.,5); loss=component_losses(p,y,t,config)[0]; loss.backward(); gradients.append({"component":name,"loss":float(loss.detach()),"gradient_norm":float(torch.sqrt(sum((parameter.grad.square().sum() for parameter in probe.parameters() if parameter.grad is not None))).detach()),"finite":all(bool(torch.isfinite(parameter.grad).all()) for parameter in probe.parameters() if parameter.grad is not None)})
    tmp=CACHE/"reload.pt"; torch.save(model.state_dict(),tmp); clone=build_model(loaded); clone.load_state_dict(torch.load(tmp,map_location="cpu",weights_only=True)); clone.eval()
    with torch.inference_mode(): reload_error=float((model(h)-clone(h)).abs().max())
    tmp.unlink(); result={"status":"passed","source_checkpoint_sha256":sha256(BASELINE),"dataset_sha256":sha256(DATASET),"authorized_compatibility":compatibility,"architecture":{"input_shape":[32,97,4],"raw_history_shape":list(h.shape),"outputs":7,"trainable_parameters":sum(x.numel() for x in model.parameters())},"zero_weight_equivalence_max_abs":equivalence,"gradients":gradients,"reload_max_abs":reload_error,"inner_training_windows":len(train_idx),"inner_selection_windows":len(selection_idx),"inner_selection_patients":held,"test_used":False}
    if equivalence>1e-10 or reload_error>0 or not all(x["finite"] and x["gradient_norm"]>0 for x in gradients): result["status"]="failed"
    distribution=pd.DataFrame(distributions).query("scope=='inner_training' and horizon_minutes==0").iloc[0]
    write_json(RESULTS/"smoke_test.json",result); write_json(RESULTS/"loss_audit.json",{"verified_objective":"0.5 mean(((prediction-target)/50)^2) + 0.5 SmoothL1(prediction/50,target/50,beta=1) + 1e-4 mean(log(theta/nominal)^2)","existing_horizon_weighting":"uniform over all 24 five-minute targets; no explicit clinical-horizon weights","forecast_length_steps":24,"forecast_length_minutes":120,"simulator":"differentiable Hovorka RK4, five numerical substeps per five-minute interval","normalization":"glucose errors divided by 50 mg/dL","parameter_prior_preserved":True,"future_glucose_role":"supervised target only","inner_training_below_70_percent":distribution.below_70_percent,"inner_training_normal_70_180_percent":100*distribution.normal_70_180/distribution.observations,"low_examples_are_minority":True,"underrepresented_relative_to_normal_targets":bool(distribution.below_70<distribution.normal_70_180),"test_used":False}); print(json.dumps(result,indent=2,default=str));
    if result["status"]!="passed": raise SystemExit(1)
if __name__=="__main__": main()
