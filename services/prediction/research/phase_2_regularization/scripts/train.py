#!/usr/bin/env python3
"""Development-only staged training and hyperparameter selection."""
from __future__ import annotations
from common import *

def main():
    loaded, frame, _ = load_contract(); dataset, records, _, refs, _ = prepare_references(frame, loaded, 128)
    train_idx, inner_idx, inner_patients = split_indices(records); training_patients=records.iloc[train_idx].patient_id.unique()
    info, weak, eigval, eigvec, weights = weak_matrix(training_patients)
    np.savez(RESULTS/"regularization_matrices.npz",information=info,weak_regularizer=weak,eigenvalues=eigval,eigenvectors=eigvec,weights=weights)
    history=[]; summaries=[]; search=[]
    candidates=[("A1",{}),("C",{}),("D0",{})]
    for value in [1e-4,1e-3,1e-2]:
        candidates += [("B1",{"lambda_population":value}),("B2",{"lambda_weak":value}),("D1",{"lambda_residual":value})]
    for kind,config in candidates:
        model,rows,summary,path=train_run(kind,42,dataset,records,train_idx,inner_idx,loaded,refs,weak,config,2,"screen")
        history+=rows;summaries.append(summary);search.append({**summary,"checkpoint":str(path.relative_to(REPO)),"checkpoint_sha256":checkpoint_hash(path)})
    search_frame=pd.DataFrame([{**x,"lambda_population":x["config"].get("lambda_population",0),"lambda_weak":x["config"].get("lambda_weak",0),"lambda_residual":x["config"].get("lambda_residual",0)} for x in search])
    def best(kind):
        choices=search_frame[search_frame.model==kind]; return choices.loc[choices.best_selection_total.idxmin()]
    pop=float(best("B1").lambda_population); weak_lambda=float(best("B2").lambda_weak); residual=float(best("D1").lambda_residual)
    combined={"lambda_population":pop,"lambda_weak":weak_lambda}
    _,rows,summary,path=train_run("B3",42,dataset,records,train_idx,inner_idx,loaded,refs,weak,combined,2,"screen");history+=rows;summaries.append(summary)
    search_frame=pd.concat((search_frame,pd.DataFrame([{**summary,"checkpoint":str(path.relative_to(REPO)),"checkpoint_sha256":checkpoint_hash(path),**combined,"lambda_residual":0}])),ignore_index=True)
    best_b_row=search_frame[search_frame.model.isin(["B1","B2","B3"])].sort_values("best_selection_total").iloc[0]
    best_b=best_b_row.model; best_b_config={key:float(best_b_row.get(key,0)) for key in ["lambda_population","lambda_weak"] if float(best_b_row.get(key,0))>0}
    d2={**best_b_config,"lambda_residual":residual}
    _,rows,summary,path=train_run("D2",42,dataset,records,train_idx,inner_idx,loaded,refs,weak,d2,2,"screen");history+=rows;summaries.append(summary)
    search_frame=pd.concat((search_frame,pd.DataFrame([{**summary,"checkpoint":str(path.relative_to(REPO)),"checkpoint_sha256":checkpoint_hash(path),**d2}])),ignore_index=True)
    best_d_row=search_frame[search_frame.model.isin(["D1","D2"])].sort_values("best_selection_total").iloc[0]
    best_d=best_d_row.model; best_d_config={key:float(best_d_row.get(key,0)) for key in ["lambda_population","lambda_weak","lambda_residual"] if float(best_d_row.get(key,0))>0}
    search_frame.to_csv(RESULTS/"hyperparameter_search.csv",index=False)
    # Lock architecture, lambdas, epochs, and evaluation rules before loading validation outcomes.
    locked={"selection_source":"patient-disjoint inner development only","inner_validation_patients":inner_patients,
            "selected_population_lambda":pop,"selected_weak_lambda":weak_lambda,"selected_residual_lambda":residual,
            "best_phase2b":best_b,"best_phase2b_config":best_b_config,"best_d":best_d,"best_d_config":best_d_config,
            "full_epochs":4,"shortlisted_three_seed_models":["A1",best_b,"C",best_d],"final_seeds":[42,123,456],
            "primary_outcomes":["patient-macro 120-minute forecast MAE","patient-macro 24-hour open-loop trajectory MAE","patient-macro 48-hour open-loop trajectory MAE"],
            "engineering_noninferiority_margin":"development-derived descriptive margin: 1.0 mg/dL at 120 min and 2.0 mg/dL at 24/48 h; not clinically validated",
            "validation_locked":True,"test_prohibited":True}
    write_json(RESULTS/"locked_selection.json",locked)
    # Final training uses all 17 development patients; checkpoint selection is last of four preselected epochs.
    all_idx=np.arange(len(dataset)); empty=np.array([],dtype=int)
    configs={"A1":{},"B1":{"lambda_population":pop},"B2":{"lambda_weak":weak_lambda},"B3":combined,"C":{},"D0":{},"D1":{"lambda_residual":residual},"D2":d2}
    final_runs=[]
    for kind in ["A1","B1","B2","B3","C","D0","D1","D2"]:
        seeds=[42,123,456] if kind in locked["shortlisted_three_seed_models"] else [42]
        for seed in seeds:
            model,rows,summary,path=train_run(kind,seed,dataset,records,all_idx,empty,loaded,refs,weak,configs[kind],4,"final")
            history+=rows;summaries.append(summary);final_runs.append({**summary,"checkpoint":str(path.relative_to(REPO)),"checkpoint_sha256":checkpoint_hash(path)})
    pd.DataFrame(history).to_csv(RESULTS/"training_history.csv",index=False)
    pd.DataFrame([{**x,"config":json.dumps(x["config"])} for x in final_runs]).to_csv(RESULTS/"final_runs.csv",index=False)
    write_json(RESULTS/"training_summary.json",{"locked_selection":locked,"runs":final_runs,"development_patients":17,"training_windows":len(dataset),"validation_used":False,"test_used":False})
    print(json.dumps(locked,indent=2))
if __name__=="__main__": main()
