#!/usr/bin/env python3
import sys
from pathlib import Path
import pandas as pd

HERE=Path(__file__).resolve(); ROOT=HERE.parents[1]; PREDICTION=HERE.parents[3]; PHASE5=ROOT.parent/"phase_5_calibration"
for path in [PREDICTION,PHASE5/"scripts"]: sys.path.insert(0,str(path))
from common import historical_episodes,load_contract,long_arrays,patient_groups  # noqa: E402
from evaluate import matched_validation  # noqa: E402

def main():
    _,frame,_=load_contract(); _,records,groups=matched_validation(frame); selected,*_=long_arrays(frame); rows=[]
    for (dataset,patient),part in records.groupby(["dataset","patient_id"],sort=True):
        cutoff=pd.Timestamp(part.origin.min()); group=groups[(dataset,patient)]; built=historical_episodes(group,cutoff,7,24,28); indexes=built[1]; timestamps=pd.to_datetime(group.timestamp); latest=max(timestamps.iloc[i+24] for i in indexes)
        start=pd.Timestamp(group.timestamp.iloc[0]); eligible_open=selected[(selected.dataset==dataset)&(selected.patient_id==patient)&(pd.to_datetime(selected.origin)>=start+pd.Timedelta(days=8,hours=2))]; earliest_open=pd.to_datetime(eligible_open.origin).min()
        row={"patient_id":patient,"profile_cutoff":cutoff,"latest_profile_target":latest,"earliest_forecast_origin":pd.to_datetime(part.origin).min(),"earliest_open_origin":earliest_open,"profile_targets_not_future":latest<=cutoff,"forecast_not_retroactive":pd.to_datetime(part.origin).min()>=cutoff,"open_not_retroactive":earliest_open>=cutoff,"future_cgm_updates":False}; rows.append(row)
    table=pd.DataFrame(rows)
    if not table[["profile_targets_not_future","forecast_not_retroactive","open_not_retroactive"]].all().all(): raise AssertionError(table)
    table.to_csv(ROOT/"results/temporal_integrity.csv",index=False); print(table.to_string(index=False))
if __name__=="__main__": main()
