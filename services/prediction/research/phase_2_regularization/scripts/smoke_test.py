#!/usr/bin/env python3
"""Architecture, bound, differentiability, reload, and overfit smoke tests."""
from common import *

def main():
    loaded, frame, _ = load_contract(); dataset, records, _, refs, _ = prepare_references(frame, loaded, 4)
    info, weak, *_ = weak_matrix(records.patient_id.unique()); history, future, target = next(iter(DataLoader(dataset,batch_size=8)))
    rows=[]
    for kind in ["A1","B1","B2","B3","C","D0","D1","D2"]:
        model=build_model(kind,loaded,refs); model.train(); theta,aux=model.forward_with_aux(history)
        prediction=optimize.simulate(history,future,theta,70.,5); loss,_=original_loss(prediction,target,theta); loss.backward()
        gradients=[parameter.grad for parameter in model.parameters() if parameter.requires_grad]
        shared_ok=True
        if kind=="C":
            ratios=theta[:,:3]/model.si_reference; shared_ok=bool(torch.max(torch.abs(ratios-ratios[:,:1]))<1e-6)
        zero_sum=float(aux["residuals"].sum(1).abs().max().detach())
        optimizer=torch.optim.SGD(model.parameters(),lr=1e-4); model.eval()
        with torch.no_grad():
            initial_theta=model(history); initial=float(original_loss(optimize.simulate(history,future,initial_theta,70.,5),target,initial_theta)[0])
        for _ in range(5):
            optimizer.zero_grad(); tuned=model(history); tuned_prediction=optimize.simulate(history,future,tuned,70.,5); tuned_loss,_=original_loss(tuned_prediction,target,tuned); tuned_loss.backward(); optimizer.step()
        with torch.no_grad():
            final_theta=model(history); final=float(original_loss(optimize.simulate(history,future,final_theta,70.,5),target,final_theta)[0])
        model.eval(); before=model(history).detach().clone(); temporary=CACHE/f"smoke_{kind}.pt"; torch.save(model.state_dict(),temporary)
        clone=build_model(kind,loaded,refs); clone.load_state_dict(torch.load(temporary,map_location="cpu",weights_only=True)); clone.eval(); after=clone(history).detach(); temporary.unlink()
        boundary=build_model(kind,loaded,refs); final_head=boundary.native.head[-1] if hasattr(boundary,"native") else boundary.head
        extreme_ok=True
        with torch.no_grad():
            final_head.weight.zero_()
            for value in [-100.,100.]:
                final_head.bias.fill_(value); extreme=boundary(history)
                extreme_ok &= bool(torch.isfinite(extreme).all() and ((extreme>=torch.tensor(LOWER)*(1-1e-5))&(extreme<=torch.tensor(UPPER)*(1+1e-5))).all())
        rows.append({"model":kind,"shape_ok":list(theta.shape)==[8,7],"finite_parameters":bool(torch.isfinite(theta).all()),
                     "bounds_ok":bool(((theta>=torch.tensor(LOWER))&(theta<=torch.tensor(UPPER))).all()),"finite_prediction":bool(torch.isfinite(prediction).all()),
                     "finite_all_gradients":all(g is not None and torch.isfinite(g).all() for g in gradients),"shared_relationship_ok":shared_ok,
                     "zero_sum_residual_max":zero_sum,"reload_max_abs":float((before-after).abs().max()),"loss":float(loss.detach()),
                     "controlled_initial_loss":initial,"controlled_final_loss":final,"controlled_loss_reduced":final<initial,"extreme_logits_bounds_ok":extreme_ok})
    # Finite-difference cross-check through one native output bias.
    model=build_model("A1",loaded,refs); model.eval(); parameter=model.native.head[-1].bias; index=0; eps=1e-3
    parameter.requires_grad_(True); pred=optimize.simulate(history[:1],future[:1],model(history[:1]),70.,5)[0,-1]; pred.backward(); auto=float(parameter.grad[index])
    with torch.no_grad():
        original=float(parameter[index]); parameter[index]=original+eps; plus=float(optimize.simulate(history[:1],future[:1],model(history[:1]),70.,5)[0,-1]); parameter[index]=original-eps; minus=float(optimize.simulate(history[:1],future[:1],model(history[:1]),70.,5)[0,-1]); parameter[index]=original
    finite=(plus-minus)/(2*eps)
    result=pd.DataFrame(rows); result["passed"]=result.shape_ok&result.finite_parameters&result.bounds_ok&result.finite_prediction&result.finite_all_gradients&result.shared_relationship_ok&(result.zero_sum_residual_max<1e-6)&(result.reload_max_abs<1e-7)&result.controlled_loss_reduced&result.extreme_logits_bounds_ok
    result.to_csv(RESULTS/"gradient_checks.csv",index=False)
    summary={"status":"passed" if result.passed.all() and abs(auto-finite)/max(abs(auto),1e-6)<.03 else "failed","models":rows,"finite_difference":{"autograd":auto,"central_difference":finite,"relative_error":abs(auto-finite)/max(abs(auto),1e-6)}}
    write_json(LOGS/"smoke_test.json",summary); print(json.dumps(summary,indent=2))
    if summary["status"]!="passed": raise SystemExit(1)
if __name__=="__main__": main()
