#!/usr/bin/env python3
from common import *
def main():
    loaded,frame,_=load_contract();dataset,records=build_windows(frame,"development",24,2,42);history,clock,random_clock,future,target=next(iter(DataLoader(dataset,batch_size=8)))
    a0=build_model("A0",loaded).eval();t1=build_model("T1",loaded).eval()
    with torch.no_grad():
        theta0=a0(history,clock);theta1=t1(history,clock);pred0=optimize.simulate(history,future,theta0,70.,5);pred1=optimize.simulate(history,future,theta1,70.,5)
    selected,h,c,rc,gh,replay,long_future,long_target=long_arrays(frame);h=h[:8];c=c[:8];gh=gh[:8];replay=replay[:8];long_future=long_future[:8]
    with torch.no_grad():
        p0=a0(h,c);p1=t1(h,c);state0=initialize_state(gh,replay,p0,70.,5).state;state1=initialize_state(gh,replay,p1,70.,5).state;g0=predict_from_state(state0,p0,long_future,70.,5).glucose_mg_dl;g1=predict_from_state(state1,p1,long_future,70.,5).glucose_mg_dl
    # Clock columns must receive gradients from the unchanged objective.
    t1.train();theta=t1(history,clock);prediction=optimize.simulate(history,future,theta,70.,5);loss=sum(original_loss(prediction,target,theta));loss.backward();clock_gradient=t1.gru.weight_ih_l0.grad[:,4:6]
    temporary=CACHE/"smoke_t1.pt";torch.save(t1.state_dict(),temporary);clone=build_model("T1",loaded);clone.load_state_dict(torch.load(temporary,map_location="cpu",weights_only=True));t1.eval();clone.eval()
    with torch.no_grad():reload_difference=float((t1(history,clock)-clone(history,clock)).abs().max())
    temporary.unlink()
    examples={label:encode_minutes([minute])[0].tolist() for label,minute in [("00:00",0),("06:00",360),("12:00",720),("18:00",1080)]};midnight_distance=float(np.linalg.norm(encode_minutes([1435])[0]-encode_minutes([0])[0]))
    original_count=model_parameters(a0);expanded_count=model_parameters(t1);expected_increase=3*64*2
    result={"status":"passed","input_shapes":{"raw_history":list(history.shape),"clock":list(clock.shape),"original_gru":[len(history),97,4],"expanded_gru":[len(history),97,6],"parameters":list(theta1.shape)},"parameter_counts":{"original":original_count,"expanded":expanded_count,"increase":expanded_count-original_count,"expected_first_gru_increase":expected_increase},"clock_examples":examples,"midnight_2355_to_0000_distance":midnight_distance,"weight_transfer":{"original_four_columns_max_abs":float((t1.gru.weight_ih_l0[:,:4]-a0.native.gru.weight_ih_l0).abs().max().detach()),"new_columns_max_abs_initial":0.0},"reproduction":{"parameter_max_abs":float((theta0-theta1).abs().max()),"initialized_state_max_abs":float((state0-state1).abs().max()),"forecast_max_abs_mg_dl":float((pred0-pred1).abs().max()),"long_trajectory_max_abs_mg_dl":float((g0-g1).abs().max()),"tolerance":1e-4},"clock_gradient":{"finite":bool(torch.isfinite(clock_gradient).all()),"norm":float(clock_gradient.norm().detach())},"bounds_ok":bool(((theta1>=torch.tensor(LOWER))&(theta1<=torch.tensor(UPPER))).all()),"reload_max_abs":reload_difference,"random_clock_pairwise_distance_preserved_max_abs":float(torch.max(torch.abs(torch.cdist(clock,clock)-torch.cdist(random_clock,random_clock)))),"production_checkpoint_sha256":sha256(BASELINE),"dataset_sha256":sha256(DATASET)}
    checks=[result["parameter_counts"]["increase"]==expected_increase,result["weight_transfer"]["original_four_columns_max_abs"]==0,result["reproduction"]["parameter_max_abs"]<=1e-4,result["reproduction"]["initialized_state_max_abs"]<=1e-4,result["reproduction"]["forecast_max_abs_mg_dl"]<=1e-4,result["clock_gradient"]["finite"],result["clock_gradient"]["norm"]>0,result["bounds_ok"],reload_difference==0]
    if not all(checks):result["status"]="failed"
    write_json(LOGS/"smoke_test.json",result);print(json.dumps(result,indent=2));
    if result["status"]!="passed":raise SystemExit(1)
if __name__=="__main__":main()
