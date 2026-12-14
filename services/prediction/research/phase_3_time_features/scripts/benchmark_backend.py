#!/usr/bin/env python3
"""Small representative Phase 3 forward/simulation backend benchmark."""
from common import *


def main():
    loaded, frame, _ = load_contract(); dataset, _ = build_windows(frame, "validation", 48, 256, 42)
    history, clock, _, future, _ = [x[:256] for x in dataset.tensors]
    rows = []
    for backend in ["cpu", "mps"]:
        if backend == "mps" and not torch.backends.mps.is_available(): continue
        device = torch.device(backend); model = build_model("T1", loaded).to(device)
        tensors = [x.to(device) for x in [history, clock, future]]
        try:
            with torch.inference_mode():
                for _ in range(2):
                    theta = model(tensors[0], tensors[1]); optimize.simulate(tensors[0], tensors[2], theta, 70., 5)
                if backend == "mps": torch.mps.synchronize()
                started = time.perf_counter()
                for _ in range(10):
                    theta = model(tensors[0], tensors[1]); result = optimize.simulate(tensors[0], tensors[2], theta, 70., 5)
                if backend == "mps": torch.mps.synchronize()
            rows.append({"backend": backend, "batch_size": 256, "repetitions": 10,
                         "seconds": time.perf_counter()-started, "finite": bool(torch.isfinite(result).all())})
        except Exception as error:
            rows.append({"backend": backend, "batch_size": 256, "repetitions": 10,
                         "seconds": np.nan, "finite": False, "error": repr(error)})
    table = pd.DataFrame(rows); table.to_csv(RESULTS / "backend_benchmark.csv", index=False); print(table.to_string(index=False))


if __name__ == "__main__": main()
