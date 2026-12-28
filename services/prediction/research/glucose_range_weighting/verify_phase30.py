"""Compare packaged runtime inference against the unrounded Phase 29 archive."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
from time import perf_counter
import json
import sys

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

from common import DATASET, OUTPUTS, ROOT, build_windows, sha256, write_json
from run_phase5_5 import tensor_digest
from adaptive_calibration import origin_known_controls
from phase6_reporting import metric_row

sys.path.insert(0, str(ROOT.parents[1]))
from r6_model import R6Model, FEATURES, MAX_HISTORY_STEPS

RESULTS = ROOT / "phase30"
WORK = OUTPUTS / "phase30"
HORIZONS = (5, 30, 60, 90, 120)


def forecast():
    audit = json.loads((ROOT / "phase29/forecast_audit.json").read_text())
    if sha256(DATASET) != audit["dataset_sha256"]:
        raise ValueError("Phase 30 evaluation requires the exact authorized research dataset")
    model = R6Model()
    frame = pd.read_parquet(DATASET, filters=[("split", "==", "testing")])
    frame = frame.sort_values(["dataset", "patient_id", "timestamp"]).reset_index(drop=True)
    frame["timestamp"] = pd.to_datetime(frame.timestamp)
    assert frame.groupby("patient_id").size().to_dict().keys() == audit["six_hour_per_patient"].keys()
    bundle = build_windows(frame, "testing", stride=24)
    assert len(bundle.records) == 12882
    identity = {"window_count": len(bundle.records),
                "origins_sha256": hashlib.sha256(bundle.records[["dataset","patient_id","origin"]].to_csv(index=False).encode()).hexdigest(),
                **{key: tensor_digest(tensor.numpy()) for key,tensor in zip(
                    ("history_sha256","known_inputs_sha256","targets_sha256"),bundle.dataset.tensors,strict=True)},
                "deployment_inputs_sha256": tensor_digest(origin_known_controls(bundle.dataset.tensors[1].numpy())),
                "patients": bundle.records.groupby("patient_id").size().to_dict(), "testing_rows": len(frame)}
    if identity != audit["cohort_identity"]:
        raise ValueError("Phase 29 testing cohort digest mismatch")
    records = bundle.records.assign(split="validation")
    frame = frame.assign(split="validation")
    history, known, target = (x.numpy() for x in bundle.dataset.tensors)
    replay = np.ascontiguousarray(history[:, -73:])
    proxy = origin_known_controls(known)
    start = perf_counter()
    evidence = model.evidence(frame, records, history, replay, proxy, target)
    values, fallbacks = model.predict(history, replay, proxy, evidence)
    seconds = perf_counter() - start
    # Original Phase 29 six-hour cohort excludes the last two per patient.
    eligible = ~records.index.isin(records.groupby("patient_id").tail(2).index)
    assert int(eligible.sum()) == 12870
    reference = pd.read_csv(ROOT / "phase29/forecast_endpoint_comparison.csv").set_index("horizon_min")
    original = pd.read_csv(ROOT / "phase29/original_12882_short_comparison.csv")
    original = original[(original.patient_id == "all") & original.scope.eq("endpoint")].set_index("horizon_min")
    rows = []
    for cohort, mask, archived in (("six_hour_eligible", eligible, reference), ("original", np.ones(len(records), bool), original)):
        for h in HORIZONS:
            metrics = metric_row(values[mask, h//5-1], target[mask, h//5-1])
            for field in ("mae", "low_threshold_accuracy", "normal_threshold_accuracy", "high_threshold_accuracy", "threshold_accuracy"):
                expected = archived.loc[h, "R6_" + field]
                rows.append({"cohort": cohort, "horizon_min": h, "metric": field, "integrated": metrics[field],
                             "phase29": expected, "difference": metrics[field]-expected})
    result = pd.DataFrame(rows)
    RESULTS.mkdir(exist_ok=True)
    result.to_csv(RESULTS / "forecast_parity.csv", index=False)
    max_delta = result.difference.abs().max()
    print(result.to_string(index=False), flush=True)
    print(f"Integrated forecast batch seconds {seconds:.3f}, max absolute metric delta {max_delta:.9g}", flush=True)
    write_json(RESULTS / "forecast_audit.json", {"windows": len(records), "six_hour_eligible": int(eligible.sum()),
        "seed": 123, "fallbacks": int(fallbacks.sum()), "elapsed_seconds": seconds, "max_metric_delta": max_delta,
        "dataset_sha256": audit["dataset_sha256"], "cohort_identity": identity})
    np.testing.assert_allclose(result.integrated, result.phase29, rtol=1e-6, atol=1e-7)
    # Exercise the actual live path with strictly truncated histories, including
    # origins with maximal history and early fallback. All future targets are
    # absent from the request.
    checks = []
    for patient, indexes in records.groupby("patient_id").indices.items():
        group = frame[frame.patient_id.eq(patient)]
        raw = group[list(FEATURES)].to_numpy(np.float32)
        for row in (indexes[0], indexes[200], indexes[1000], indexes[-1]):
            local = int(records.local_index.iloc[row])
            past = raw[max(0,local-MAX_HISTORY_STEPS):local+1]
            past = np.column_stack((past,past[:,3]))
            origin = pd.Timestamp(records.origin.iloc[row]).tz_localize("UTC").isoformat()
            t = perf_counter()
            predicted, detail = model.forecast(history[row], history[row,:,3], proxy[row], past, origin)
            delta = float(np.max(np.abs(predicted-values[row])))
            checks.append({"patient":patient,"origin":origin,"history_rows":len(past),"latency_ms":(perf_counter()-t)*1000,
                           "max_prediction_delta_mg_dl":delta,**detail})
            np.testing.assert_allclose(predicted,values[row],atol=.003,rtol=0.)
    pd.DataFrame(checks).to_csv(RESULTS/"live_path_parity.csv",index=False)
    print("Live path matched the batch path at 24 truncated patient origins",flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    torch.set_num_threads(1)
    with threadpool_limits(limits=1):
        forecast()


if __name__ == "__main__":
    main()
