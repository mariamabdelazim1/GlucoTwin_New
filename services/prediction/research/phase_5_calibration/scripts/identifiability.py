#!/usr/bin/env python3
from common import *
HOURS=[2,4,6,12,24,48]
def simulate(gh,replay,future,theta):
    with torch.inference_mode(): state=initialize_state(gh,replay,theta,70.,5); return predict_from_state(state.state,theta,future,70.,5).glucose_mg_dl.numpy()
def analyze(matrix,kind,hours):
    flat=matrix.reshape(-1,7); scaled=flat/(10*np.sqrt(len(flat))); singular=np.linalg.svd(scaled,compute_uv=False); ratio=singular/singular[0]; probability=singular**2/np.sum(singular**2); information=scaled.T@scaled; diagonal=np.diag(1/np.sqrt(np.maximum(np.diag(information),1e-24))); vif=np.diag(np.linalg.pinv(diagonal@information@diagonal))
    return {"model":kind,"horizon_hours":hours,"coordinate_space":"seven_physical_log_parameters","numerical_rank_1e_2":int((ratio>1e-2).sum()),"numerical_rank_1e_3":int((ratio>1e-3).sum()),"entropy_effective_rank":np.exp(-np.sum(probability*np.log(np.clip(probability,1e-24,None)))),"condition_number":singular[0]/max(singular[-1],1e-12),"maximum_vif":vif.max(),"mean_vif":vif.mean(),"minimum_relative_singular":ratio[-1],"matrix_rows":len(flat),"normalization":"trajectory Jacobian/(10 mg/dL*sqrt(rows))"}
def main():
    loaded,frame,_=load_contract(); model=build_model(loaded).eval(); selected,histories,gh,replay,future,target=long_arrays(frame); groups=patient_groups(frame); keep=[i for i,row in selected.iterrows() if pd.Timestamp(row.origin)>=pd.Timestamp(groups[(row.dataset,row.patient_id)].timestamp.iloc[0])+pd.Timedelta(days=8,hours=2)]; selected=selected.iloc[keep].reset_index(drop=True); histories=histories[keep];gh=gh[keep];replay=replay[keep];future=future[keep]; base=frozen_theta(model,histories); corrections=pd.read_csv(RESULTS/"parameter_corrections.csv"); corrections["origin"]=pd.to_datetime(corrections.origin); specs={"A0":base}
    for kind in ["P1","P2","P5"]:
        values=[]
        for i,row in selected.iterrows():
            candidates=corrections[(corrections.model==kind)&(corrections.patient_id==row.patient_id)]; before=candidates[candidates.origin<=pd.Timestamp(row.origin)]; chosen=(before if len(before) else candidates).iloc[-1 if len(before) else 0]
            if kind=="P5": values.append(torch.tensor([getattr(chosen,"theta_"+p) for p in PARAMS],dtype=torch.float32))
            else: values.append(apply_correction(base[i:i+1],kind,torch.tensor([getattr(chosen,"delta_"+p) for p in MODEL_PARAMETERS[kind]],dtype=torch.float32))[0])
        specs[kind]=torch.stack(values)
    rows=[]; similarity=[]; responses=[]
    for kind,theta in specs.items():
        baseline=simulate(gh,replay,future,theta); sensitivities=[]; epsilon=.01; denominator=math.log(1+epsilon)-math.log(1-epsilon)
        for j in range(7):
            plus=theta.clone();minus=theta.clone();plus[:,j]=torch.minimum(theta[:,j]*(1+epsilon),torch.tensor(float(UPPER[j])));minus[:,j]=torch.maximum(theta[:,j]*(1-epsilon),torch.tensor(float(LOWER[j])));sensitivities.append((simulate(gh,replay,future,plus)-simulate(gh,replay,future,minus))/denominator)
        sensitivity=np.stack(sensitivities,-1)
        for hours in HOURS:
            matrix=sensitivity[:,:hours*12];rows.append(analyze(matrix,kind,hours)); vectors=matrix.reshape(-1,7);norms=np.linalg.norm(vectors,axis=0);cos=vectors.T@vectors/np.maximum(norms[:,None]*norms[None,:],1e-12)
            for i,a in enumerate(PARAMS):
                for j,b in enumerate(PARAMS): similarity.append({"model":kind,"horizon_hours":hours,"parameter_1":a,"parameter_2":b,"cosine_similarity":cos[i,j]})
        state=initialize_state(gh,replay,theta,70.,5).state
        for stimulus,column in [("basal_plus_10_percent",0),("bolus_plus_10_percent",1),("carbohydrate_plus_10_percent",2)]:
            changed=future.clone();changed[:,:,column]*=1.1
            with torch.inference_mode(): delta=predict_from_state(state,theta,changed,70.,5).glucose_mg_dl.numpy()-baseline
            endpoint=delta[:,23];responses.append({"model":kind,"stimulus":stimulus,"mean_120min_response_mg_dl":endpoint.mean(),"expected_direction_fraction":np.mean(endpoint<0) if column<2 else np.mean(endpoint>0),"nonfinite":int((~np.isfinite(delta)).sum())})
        print("identifiability",kind,flush=True)
    pd.DataFrame(rows).to_csv(RESULTS/"identifiability_metrics.csv",index=False);pd.DataFrame(similarity).to_csv(RESULTS/"sensitivity_similarity.csv",index=False);pd.DataFrame(responses).to_csv(RESULTS/"simulator_response_checks.csv",index=False)
if __name__=="__main__":main()
