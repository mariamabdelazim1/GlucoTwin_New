#!/usr/bin/env python3
"""Validate compact artifacts and record hashes without exposing checkpoint contents."""
from common import *

def main():
    csvs=sorted(RESULTS.glob("*.csv"));jsons=sorted(list(RESULTS.glob("*.json"))+list(ROOT.glob("*.json"))+list(LOGS.glob("*.json")))
    csv_rows={}
    for path in csvs:
        frame=pd.read_csv(path)
        if frame.empty:raise RuntimeError(f"Empty CSV: {path}")
        csv_rows[path.name]=len(frame)
    for path in jsons:json.loads(path.read_text())
    runs=pd.read_csv(RESULTS/"final_runs.csv");checkpoints=[]
    for row in runs.itertuples():
        path=(REPO/row.checkpoint).resolve() if not Path(row.checkpoint).is_absolute() else Path(row.checkpoint).resolve()
        if not path.is_file():raise FileNotFoundError(path)
        checkpoints.append({"model":row.model,"seed":int(row.seed),"run_id":row.run_id,"sha256":sha256(path),"bytes":path.stat().st_size,"path":str(path.relative_to(REPO))})
    pd.DataFrame(checkpoints).to_csv(RESULTS/"checkpoint_manifest.csv",index=False)
    expected={"A1":3,"B1":1,"B2":3,"B3":1,"C":3,"D0":1,"D1":3,"D2":1}
    observed=runs.groupby("model").seed.nunique().to_dict()
    if observed!=expected:raise RuntimeError(f"Incomplete final runs: {observed}")
    counts=json.loads((RESULTS/"evaluation_counts.json").read_text())
    if counts["test_patients_loaded"]!=0:raise RuntimeError("Test use detected")
    smoke=json.loads((LOGS/"smoke_test.json").read_text())
    if smoke["status"]!="passed":raise RuntimeError("Architecture smoke test did not pass")
    validation={"status":"passed","csv_files":len(csvs)+1,"json_files":len(jsons),"csv_rows":csv_rows,"final_run_counts":observed,
        "figures":len(list(FIGURES.glob("*.png"))),"production_checkpoint_sha256":sha256(BASELINE),"dataset_sha256":sha256(DATASET),
        "production_checkpoint_unchanged":sha256(BASELINE)==EXPECTED_CHECKPOINT_SHA,"authorized_dataset_unchanged":sha256(DATASET)==AUTHORIZED_DATASET_SHA,
        "test_patients_loaded":0,"architecture_smoke_test":smoke["status"],"report_exists":(ROOT/"PHASE_2_REPORT.md").is_file()}
    write_json(RESULTS/"artifact_validation.json",validation);print(json.dumps(validation,indent=2))
if __name__=="__main__":main()
