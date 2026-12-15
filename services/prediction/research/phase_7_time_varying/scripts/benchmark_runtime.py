#!/usr/bin/env python3
import sys,time
from pathlib import Path
import numpy as np
import pandas as pd
import torch

HERE=Path(__file__).resolve(); ROOT=HERE.parents[1]; PREDICTION=HERE.parents[3]; PHASE5=ROOT.parent/"phase_5_calibration"; PHASE51=ROOT.parent/"phase_5_1_confirmation"
for path in [PREDICTION,HERE.parent,PHASE5/"scripts"]: sys.path.insert(0,str(path))
import optimize  # noqa: E402
from common import apply_correction,build_model,frozen_theta,load_contract,long_arrays,patient_groups  # noqa: E402
from evaluate import matched_validation  # noqa: E402
from run_phase7 import profile_rows  # noqa: E402
from temporal import simulate_time_varying  # noqa: E402

def main():
    loaded,frame,_=load_contract(); model=build_model(loaded).eval(); groups=patient_groups(frame); profiles_table=pd.read_csv(ROOT/"results/learned_profiles.csv"); profiles={}
    for patient,row in profiles_table[profiles_table.model=="V1"].set_index("patient_id").iterrows(): profiles[patient]={"si_profile":row[[f"si_{i}" for i in range(4)]].to_numpy(np.float32),"egp_profile":row[[f"egp_{i}" for i in range(4)]].to_numpy(np.float32)}
    p2_table=pd.read_csv(PHASE51/"results/calibration_confirmation.csv").set_index("patient_id")
    def corrected(base,records): return torch.stack([apply_correction(base[i:i+1],"P2",torch.tensor(p2_table.loc[row.patient_id,["delta_tmax_i","delta_tmax_g","delta_egp0"]].to_numpy(np.float32)))[0] for i,row in records.iterrows()])
    dataset,records,_=matched_validation(frame); histories,future,_=dataset.tensors; theta=corrected(frozen_theta(model,histories),records)
    start=time.perf_counter(); simulate_time_varying(optimize,histories[:,-73:,0],histories[:,-73:-1,1:],future,theta,pd.to_datetime(records.origin),profile_rows(records,profiles,"si_profile"),profile_rows(records,profiles,"egp_profile")); forecast_seconds=time.perf_counter()-start
    selected,long_h,long_gh,long_replay,long_future,_=long_arrays(frame); keep=[]
    for i,row in selected.iterrows():
        if pd.Timestamp(row.origin)>=pd.Timestamp(groups[(row.dataset,row.patient_id)].timestamp.iloc[0])+pd.Timedelta(days=8,hours=2): keep.append(i)
    selected=selected.iloc[keep].reset_index(drop=True); theta=corrected(frozen_theta(model,long_h[keep]),selected)
    start=time.perf_counter(); simulate_time_varying(optimize,long_gh[keep],long_replay[keep],long_future[keep],theta,pd.to_datetime(selected.origin),profile_rows(selected,profiles,"si_profile"),profile_rows(selected,profiles,"egp_profile")); open_seconds=time.perf_counter()-start
    runtime=profiles_table.groupby("model").runtime_seconds.agg(["sum","mean"]).reset_index().rename(columns={"sum":"calibration_total_seconds","mean":"calibration_seconds_per_patient"}); runtime[["forecast_288_seconds","forecast_seconds_per_origin","open_42_seconds","open_seconds_per_episode"]]=np.nan; mask=runtime.model=="V1"; runtime.loc[mask,["forecast_288_seconds","forecast_seconds_per_origin","open_42_seconds","open_seconds_per_episode"]]=[forecast_seconds,forecast_seconds/288,open_seconds,open_seconds/42]
    runtime.to_csv(ROOT/"results/runtime.csv",index=False); print(runtime.to_string(index=False))
if __name__=="__main__": main()
