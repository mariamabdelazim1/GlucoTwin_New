#!/usr/bin/env python3
"""Matched physical-space sensitivity and intrinsic-coordinate identifiability."""
from common import *
from evaluate import long_arrays, OPEN_HOURS
from bolus_optimization.physiology import initialize_state, predict_from_state

def representatives(loaded):
    locked=json.loads((RESULTS/"locked_selection.json").read_text()); names=["A1",locked["best_phase2b"],"C",locked["best_d"]]
    yield "A0",native_baseline(loaded)
    runs=pd.read_csv(RESULTS/"final_runs.csv")
    for name in names:
        row=runs[(runs.model==name)&(runs.seed==42)].iloc[0];yield name,torch.load(row.checkpoint,map_location="cpu",weights_only=False)["model"]

def mapping(model_name,model):
    if model_name=="C":
        result=np.zeros((7,5));result[:3,0]=1;result[3:,1:]=np.eye(4);names=list(model.coordinate_names)
    elif model_name.startswith("D"):
        result=np.zeros((7,7));result[:3,0]=1;result[:3,1:3]=model.contrast_basis.numpy();result[3:,3:]=np.eye(4);names=list(model.coordinate_names)
    else:result=np.eye(7);names=["log_"+p for p in PARAMS]
    return result,names

def simulate(gh,replay,future,theta):
    with torch.inference_mode():
        state=initialize_state(gh,replay,theta,70.,5);return predict_from_state(state.state,theta,future,70.,5).glucose_mg_dl.numpy()

def analyze(matrix,model,hours,coordinates):
    scaled=matrix.reshape(-1,matrix.shape[-1])/(10*np.sqrt(matrix.shape[0]*matrix.shape[1]));singular=np.linalg.svd(scaled,compute_uv=False);ratio=singular/singular[0];prob=singular**2/np.sum(singular**2);info=scaled.T@scaled
    condition=singular[0]/max(singular[-1],1e-12);rank=int((ratio>1e-2).sum());entropy=np.exp(-np.sum(prob*np.log(np.clip(prob,1e-24,None))))
    inv=np.linalg.pinv(np.diag(1/np.sqrt(np.maximum(np.diag(info),1e-24)))@info@np.diag(1/np.sqrt(np.maximum(np.diag(info),1e-24))))
    return {"model":model,"horizon_hours":hours,"coordinate_space":coordinates,"coordinate_count":matrix.shape[-1],"numerical_rank_1e_2":rank,"entropy_effective_rank":entropy,"condition_number":condition,"minimum_relative_singular":ratio[-1],"mean_vif":np.diag(inv).mean(),"maximum_vif":np.diag(inv).max()}

def main():
    loaded,frame,_=load_contract();selected,hist,gh,replay,future,target=long_arrays(frame);rows=[];similarity=[];comp=[];responses=[];spectra=[]
    for name,model in representatives(loaded):
        model.eval()
        with torch.inference_mode():theta=model(hist)
        base=simulate(gh,replay,future,theta);physical=[];eps=.01;denom=math.log(1+eps)-math.log(1-eps)
        for j in range(7):
            plus=theta.clone();minus=theta.clone();plus[:,j]*=1+eps;minus[:,j]*=1-eps
            physical.append((simulate(gh,replay,future,plus)-simulate(gh,replay,future,minus))/denom)
        physical=np.stack(physical,-1);transform,coordinate_names=mapping(name,model);intrinsic=physical@transform
        for hours in OPEN_HOURS:
            steps=hours*12;rows.append(analyze(physical[:,:steps],name,hours,"seven_physical_log_parameters"));rows.append(analyze(intrinsic[:,:steps],name,hours,"actual_model_coordinates"))
            scaled=intrinsic[:,:steps].reshape(-1,intrinsic.shape[-1])/(10*np.sqrt(intrinsic.shape[0]*steps));singular=np.linalg.svd(scaled,compute_uv=False)
            for k,value in enumerate(singular):spectra.append({"model":name,"horizon_hours":hours,"coordinate_space":"actual_model_coordinates","singular_index":k+1,"singular_value":value,"relative_singular_value":value/singular[0]})
            vectors=physical[:,:steps].reshape(-1,7);cos=vectors.T@vectors/np.maximum(np.linalg.norm(vectors,axis=0)[:,None]*np.linalg.norm(vectors,axis=0)[None,:],1e-12)
            for i,a in enumerate(PARAMS):
                for j,b in enumerate(PARAMS):similarity.append({"model":name,"horizon_hours":hours,"parameter_1":a,"parameter_2":b,"cosine_similarity":cos[i,j]})
        # Matched compensation on one episode per validation patient.
        indexes=np.array([g.index[0] for _,g in selected.groupby("patient_id")]);pairs=[("si1","si2",.1,-.1),("f01","si3",.1,-.1),("si2","si3",.1,-.1),("f01","si2",-.1,.1),("egp0","si2",.1,.1)]
        for a,b,da,db in pairs:
            changed=theta[indexes].clone();changed[:,PARAMS.index(a)]*=1+da;changed[:,PARAMS.index(b)]*=1+db;prediction=simulate(gh[indexes],replay[indexes],future[indexes],changed)
            intrinsic_feasible=not(name=="C" and (a in PARAMS[:3] or b in PARAMS[:3]) and not ({a,b}<=set(PARAMS[:3]) and da==db))
            comp.append({"model":name,"pair":a+"-"+b,"change_1_percent":da*100,"change_2_percent":db*100,"physical_parameter_space_mean_abs_48h_change":np.abs(prediction-base[indexes]).mean(),"feasible_in_actual_model_coordinates":intrinsic_feasible,"episodes":len(indexes)})
        # Feasible intrinsic-coordinate checks (10% log-coordinate changes).
        for coordinate_index,coordinate in enumerate(coordinate_names[:3]):
            delta_log=np.zeros(len(coordinate_names));delta_log[coordinate_index]=math.log(1.1);factor=np.exp(transform@delta_log)
            changed=theta[indexes]*torch.tensor(factor,dtype=theta.dtype);prediction=simulate(gh[indexes],replay[indexes],future[indexes],changed)
            comp.append({"model":name,"pair":"intrinsic_"+coordinate,"change_1_percent":10.0,"change_2_percent":np.nan,"physical_parameter_space_mean_abs_48h_change":np.abs(prediction-base[indexes]).mean(),"feasible_in_actual_model_coordinates":True,"episodes":len(indexes)})
        # Recorded-input perturbation sanity checks, fixed initialized state and parameters.
        state=initialize_state(gh,replay,theta,70.,5).state
        for stimulus,column,delta in [("basal_insulin_plus_10_percent",0,.10),("bolus_insulin_plus_10_percent",1,.10),("carbohydrate_plus_10_percent",2,.10)]:
            changed=future.clone();changed[:,:,column]*=1+delta
            with torch.inference_mode():response=predict_from_state(state,theta,changed,70.,5).glucose_mg_dl.numpy()-base
            endpoint=response[:,23];expected="negative" if column in (0,1) else "positive"
            responses.append({"model":name,"stimulus":stimulus,"episodes":len(response),"mean_120min_response_mg_dl":endpoint.mean(),"median_120min_response_mg_dl":np.median(endpoint),"expected_direction":expected,"expected_direction_fraction":np.mean(endpoint<0) if column in (0,1) else np.mean(endpoint>0),"mean_absolute_response_mg_dl":np.abs(response[:,:24]).mean(),"nonfinite":int((~np.isfinite(response)).sum())})
        print("identifiability",name,flush=True)
    pd.DataFrame(rows).to_csv(RESULTS/"identifiability_metrics.csv",index=False);pd.DataFrame(spectra).to_csv(RESULTS/"information_spectra.csv",index=False);pd.DataFrame(similarity).to_csv(RESULTS/"sensitivity_similarity.csv",index=False);pd.DataFrame(comp).to_csv(RESULTS/"parameter_compensation.csv",index=False);pd.DataFrame(responses).to_csv(RESULTS/"simulator_response_checks.csv",index=False)
if __name__=="__main__":main()
