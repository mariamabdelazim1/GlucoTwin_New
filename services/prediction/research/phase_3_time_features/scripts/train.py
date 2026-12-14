#!/usr/bin/env python3
from common import *
def main():
    loaded,frame,_=load_contract();dataset,records=build_windows(frame,"development",24,128,42);train_idx,selection_idx,held=inner_split(records);history=[];search=[]
    # One continuous 20-epoch run per model provides matched exact milestone states at 4/8/12/20.
    for kind in ["A1","T1","T2"]:
        model,rows,summary,path=train_run(kind,42,dataset,train_idx,selection_idx,loaded,20,"budget_search");history+=rows
        for budget in [4,8,12,20]:
            row=next(x for x in rows if x["epoch"]==budget);search.append({"model":kind,"seed":42,"budget_epochs":budget,"selection_total":row["selection_total"],"selection_forecast":row["selection_forecast"],"training_windows":len(train_idx),"selection_windows":len(selection_idx),"checkpoint":str(path.relative_to(REPO)),"checkpoint_sha256":sha256(path)})
    search_frame=pd.DataFrame(search);means=search_frame.groupby("budget_epochs").selection_forecast.mean();best=float(means.min());eligible=means[means<=best+.0005];selected_budget=int(eligible.index.min())
    search_frame["mean_across_models"]=search_frame.budget_epochs.map(means);search_frame["selected_common_budget"]=search_frame.budget_epochs.eq(selected_budget);search_frame.to_csv(RESULTS/"budget_search.csv",index=False)
    locked={"locked_before_validation":True,"selection_source":"patient-disjoint development only","inner_training_patients":13,"inner_training_windows":len(train_idx),"inner_selection_patients":held,"inner_selection_windows":len(selection_idx),"candidate_budgets":[4,8,12,20],"budget_rule":"shortest common budget within 0.0005 normalized forecast loss of best mean across A1/T1/T2","mean_selection_forecast_by_budget":means.to_dict(),"selected_epochs":selected_budget,"final_models":["A1","T1","T2"],"final_seeds":[42,123,456],"primary_outcomes":["patient-macro known-input 120-minute endpoint MAE","patient-macro deployment 120-minute endpoint MAE","patient-macro 24-hour trajectory MAE","patient-macro 48-hour trajectory MAE"],"meaningful_thresholds_mg_dl":{"120_minute":0.5,"24_hour":1.0,"48_hour":1.0},"test_prohibited":True}
    write_json(RESULTS/"locked_selection.json",locked)
    all_idx=np.arange(len(dataset));empty=np.array([],dtype=int);runs=[]
    for kind in ["A1","T1","T2"]:
        for seed in [42,123,456]:
            model,rows,summary,path=train_run(kind,seed,dataset,all_idx,empty,loaded,selected_budget,"final");history+=rows;runs.append({**summary,"checkpoint":str(path.relative_to(REPO)),"checkpoint_sha256":sha256(path)})
    pd.DataFrame(history).to_csv(RESULTS/"training_history.csv",index=False);pd.DataFrame(runs).to_csv(RESULTS/"final_runs.csv",index=False)
    write_json(RESULTS/"training_summary.json",{"locked_selection":locked,"runs":runs,"development_patients":17,"training_windows":len(dataset),"validation_used":False,"test_used":False,"total_runtime_seconds":sum(x["runtime_seconds"] for x in runs)+sum(pd.DataFrame(history).query("stage=='budget_search'").groupby('run_id').elapsed_seconds.max())})
    print(json.dumps(locked,indent=2))
if __name__=="__main__":main()
