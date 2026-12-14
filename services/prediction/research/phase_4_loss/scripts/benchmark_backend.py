#!/usr/bin/env python3
from common import *
def main():
    loaded,frame,_=load_contract(); dataset,_=build_windows(frame,"validation",24,64,42); history,future,target=[x[:256] for x in dataset.tensors]; rows=[]
    for backend in ["cpu","mps"]:
        if backend=="mps" and not torch.backends.mps.is_available(): continue
        device=torch.device(backend); model=build_model(loaded).to(device); h,f,y=[x.to(device) for x in [history,future,target]]
        try:
            for _ in range(2): theta=model(h); prediction=optimize.simulate(h,f,theta,70.,5); component_losses(prediction,y,theta,{"low_strength":.25,"low_normalizer":1.064,"asym_strength":.25})[0]
            if backend=="mps": torch.mps.synchronize()
            started=time.perf_counter()
            for _ in range(10): theta=model(h); prediction=optimize.simulate(h,f,theta,70.,5); component_losses(prediction,y,theta,{"low_strength":.25,"low_normalizer":1.064,"asym_strength":.25})[0]
            if backend=="mps": torch.mps.synchronize()
            rows.append({"backend":backend,"batch_size":len(h),"repetitions":10,"seconds":time.perf_counter()-started,"finite":bool(torch.isfinite(prediction).all())})
        except Exception as error: rows.append({"backend":backend,"batch_size":len(h),"repetitions":10,"seconds":np.nan,"finite":False,"error":repr(error)})
    table=pd.DataFrame(rows); table.to_csv(RESULTS/"backend_benchmark.csv",index=False); print(table.to_string(index=False))
if __name__=="__main__": main()
