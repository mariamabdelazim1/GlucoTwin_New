#!/usr/bin/env python3
import json,platform
from pathlib import Path
import numpy as np
import pandas as pd
import torch

HERE=Path(__file__).resolve(); ROOT=HERE.parents[1]; RESULTS=ROOT/"results"
def main():
    forecast=pd.read_csv(RESULTS/"forecasting_metrics.csv"); opened=pd.read_csv(RESULTS/"open_loop_metrics.csv"); profiles=pd.read_csv(RESULTS/"learned_profiles.csv"); stability=pd.read_csv(RESULTS/"numerical_stability.csv"); temporal=pd.read_csv(RESULTS/"temporal_integrity.csv")
    tests=json.loads((RESULTS/"regression_test_results.json").read_text()); counts=json.loads((RESULTS/"evaluation_counts.json").read_text()); references=json.loads((RESULTS/"reference_reproduction.json").read_text()); acceptance=json.loads((RESULTS/"acceptance_criteria.json").read_text()); locked=json.loads((RESULTS/"locked_selection.json").read_text())
    models=["A0","P2_fixed","V1","V2","V3","V4"]
    profile_values=profiles[[f"{kind}_{i}" for kind in ["si","egp"] for i in range(4)]].to_numpy()
    checks={"six_forecast_models":sorted(forecast.model.unique())==sorted(models),"six_open_models":sorted(opened.model.unique())==sorted(models),"development_patients_17":counts["development_patients"]==17,"validation_patients_6":counts["validation_patients"]==6,"forecast_origins_288":counts["forecast_origins"]==288,"open_episodes_42":counts["open_loop_episodes"]==42,"test_not_loaded":counts["test_rows_loaded"] is False,"future_cgm_absent":counts["future_cgm_updates"] is False,"temporal_integrity":bool(temporal[["profile_targets_not_future","forecast_not_retroactive","open_not_retroactive"]].all().all()),"references_within_0_001":max(x["absolute_difference"] for x in references.values())<.001,"unity_tests_pass":tests["passed"] and tests["checks"]==11,"profiles_finite":np.isfinite(profile_values).all(),"profiles_bounded":((profile_values>=.8)&(profile_values<=1.2)).all(),"profiles_mean_one":all(abs(row[[f"si_{i}" for i in range(4)]].mean()-1)<1e-6 and abs(row[[f"egp_{i}" for i in range(4)]].mean()-1)<1e-6 for _,row in profiles.iterrows()),"zero_saturation":bool((stability.physiological_bound_saturation==0).all()),"finite_predictions":bool(stability.finite.all()),"selection_locked_v1_r2":locked["family"]=="V1" and locked["configuration"]["name"]=="R2","predeclared_rejection":acceptance["all_acceptance_criteria_pass"] is False}
    checks={k:bool(v) for k,v in checks.items()}; payload={"passed":all(checks.values()),"checks":checks,"environment":{"python":platform.python_version(),"torch":torch.__version__,"numpy":np.__version__,"pandas":pd.__version__,"platform":platform.platform()}}
    (RESULTS/"artifact_validation.json").write_text(json.dumps(payload,indent=2)+"\n")
    if not payload["passed"]: raise AssertionError(payload)
    print(json.dumps(payload,indent=2))
if __name__=="__main__": main()
