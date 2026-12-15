#!/usr/bin/env python3
import hashlib,json,sys
from pathlib import Path
import numpy as np

HERE=Path(__file__).resolve(); ROOT=HERE.parents[1]
def weighted(values): return .3*values["deployment_120"]+.3*values["open_24"]+.3*values["open_48"]+.1*values["known_120"]
def offset(key,replicate):
    choices=[180,360,540,720,900,1080,1260]; digest=hashlib.sha256(f"{key}|{replicate}".encode()).hexdigest(); return choices[int(digest[:8],16)%len(choices)]
def main():
    assert abs(weighted({"deployment_120":.1,"open_24":.2,"open_48":.3,"known_120":.4})-.22)<1e-12
    assert abs(weighted({"deployment_120":1,"open_24":1,"open_48":1,"known_120":1})-1)<1e-12
    assert offset("episode",0)==offset("episode",0) and offset("episode",0)!=0
    assert len({offset("episode",i) for i in range(5)})>=2
    patients=np.array([f"p{i:02d}" for i in range(17)]); folds={patient:i%5 for i,patient in enumerate(sorted(patients))}
    assert len(folds)==17 and sorted(set(folds.values()))==[0,1,2,3,4]
    assert max(list(folds.values()).count(i) for i in range(5))<=4
    gains=np.array([1.,1.,1.,-1.]); assert (gains>0).mean()==.75
    contribution=gains.clip(min=0).max()/gains.clip(min=0).sum(); assert abs(contribution-1/3)<1e-12
    output={"passed":True,"checks":8,"score_example":.22,"fold_sizes":{str(i):list(folds.values()).count(i) for i in range(5)},"deterministic_offsets":[offset("episode",i) for i in range(5)]}
    (ROOT/"results").mkdir(parents=True,exist_ok=True); (ROOT/"results/regression_test_results.json").write_text(json.dumps(output,indent=2)+"\n"); print(json.dumps(output,indent=2))
if __name__=="__main__": main()
