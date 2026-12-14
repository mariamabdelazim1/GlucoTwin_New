#!/usr/bin/env python3
"""Corrected numerical-rank and entropy-effective-rank analysis."""
from common import *
HOURS=[2,4,6,12,24,48]

def simulate(gh,replay,future,theta):
    with torch.inference_mode():
        state=initialize_state(gh,replay,theta,70.,5); return predict_from_state(state.state,theta,future,70.,5).glucose_mg_dl.numpy()
def analyze(matrix,model,hours):
    flat=matrix.reshape(-1,matrix.shape[-1]); scaled=flat/(10*np.sqrt(len(flat))); singular=np.linalg.svd(scaled,compute_uv=False); ratios=singular/max(singular[0],1e-12); probabilities=singular**2/max(np.sum(singular**2),1e-24); entropy=float(np.exp(-np.sum(probabilities*np.log(np.clip(probabilities,1e-24,None))))); info=scaled.T@scaled; diagonal=np.diag(1/np.sqrt(np.maximum(np.diag(info),1e-24))); correlation=diagonal@info@diagonal; vif=np.diag(np.linalg.pinv(correlation))
    return {"model":model,"seed":0 if model=="A0" else 42,"horizon_hours":hours,"coordinate_space":"seven_physical_log_parameters","coordinate_count":7,"numerical_rank_1e_2":int((ratios>1e-2).sum()),"numerical_rank_1e_3":int((ratios>1e-3).sum()),"entropy_effective_rank":entropy,"condition_number":float(singular[0]/max(singular[-1],1e-12)),"minimum_relative_singular":float(ratios[-1]),"mean_vif":float(vif.mean()),"maximum_vif":float(vif.max()),"matrix_rows":len(flat),"normalization":"trajectory Jacobian / (10 mg/dL * sqrt(matrix rows))"}
def main():
    loaded,frame,_=load_contract(); selected,histories,gh,replay,future,target=long_arrays(frame); runs=pd.read_csv(RESULTS/"final_runs.csv"); specs=[("A0",build_model(loaded))]
    for kind in ["A1","L1","L2","L3","L4","L5"]:
        row=runs[(runs.model==kind)&(runs.seed==42)].iloc[0]; specs.append((kind,torch.load(REPO/row.checkpoint,map_location="cpu",weights_only=False)["model"]))
    metrics=[]; similarities=[]; responses=[]
    for name,model in specs:
        model.eval()
        with torch.inference_mode(): theta=model(histories)
        base=simulate(gh,replay,future,theta); sensitivity=[]; eps=.01; denominator=math.log(1+eps)-math.log(1-eps)
        for j in range(7):
            plus=theta.clone(); minus=theta.clone(); plus[:,j]=torch.minimum(theta[:,j]*(1+eps),torch.tensor(float(UPPER[j]))); minus[:,j]=torch.maximum(theta[:,j]*(1-eps),torch.tensor(float(LOWER[j]))); sensitivity.append((simulate(gh,replay,future,plus)-simulate(gh,replay,future,minus))/denominator)
        sensitivity=np.stack(sensitivity,-1)
        for hours in HOURS:
            matrix=sensitivity[:,:hours*12]; metrics.append(analyze(matrix,name,hours)); vectors=matrix.reshape(-1,7); norms=np.linalg.norm(vectors,axis=0); cosine=vectors.T@vectors/np.maximum(norms[:,None]*norms[None,:],1e-12)
            for i,a in enumerate(PARAMS):
                for j,b in enumerate(PARAMS): similarities.append({"model":name,"seed":0 if name=="A0" else 42,"horizon_hours":hours,"parameter_1":a,"parameter_2":b,"cosine_similarity":cosine[i,j]})
        state=initialize_state(gh,replay,theta,70.,5).state
        for stimulus,column in [("basal_plus_10_percent",0),("bolus_plus_10_percent",1),("carbohydrate_plus_10_percent",2)]:
            changed=future.clone(); changed[:,:,column]*=1.1
            with torch.inference_mode(): delta=predict_from_state(state,theta,changed,70.,5).glucose_mg_dl.numpy()-base
            endpoint=delta[:,23]; responses.append({"model":name,"stimulus":stimulus,"mean_120min_response_mg_dl":endpoint.mean(),"expected_direction_fraction":np.mean(endpoint<0) if column<2 else np.mean(endpoint>0),"nonfinite":int((~np.isfinite(delta)).sum())})
        print("identifiability",name,flush=True)
    pd.DataFrame(metrics).to_csv(RESULTS/"identifiability_metrics.csv",index=False); pd.DataFrame(similarities).to_csv(RESULTS/"sensitivity_similarity.csv",index=False); pd.DataFrame(responses).to_csv(RESULTS/"simulator_response_checks.csv",index=False)
if __name__=="__main__": main()
