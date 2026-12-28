"""Offline Phase 30 evaluation using the packaged R6 encoder and causal priors.

This entry point intentionally has NO dependency on the HTTP forecast handler
or on clinical dosing. It calls the unchanged Phase 28.1 simulation algorithm.
"""
from __future__ import annotations

from dataclasses import asdict
import sys
from time import perf_counter

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

from common import DATASET, ROOT, OUTPUTS, build_windows, sha256, read_json, write_json
from carb_calibration import TG
from adaptive_calibration import origin_known_controls
from phase28_priors import residual_profiles
import run_phase28 as original
import run_phase28_1 as phase281

sys.path.insert(0, str(ROOT.parents[1]))
from r6_model import R6Model, LOWER, UPPER

RESULTS = ROOT / "phase30"
WORK = OUTPUTS / "phase30"
ARMS = ("R6-123_recorded", "R6-123_optimized")


def matched_population(frame):
    clean = frame.loc[frame.source_minute_count.eq(5)].reset_index(drop=True)
    definitions = [d for d in original.build_episode_definitions(clean) if d.eligible]
    records = pd.DataFrame([asdict(d) for d in definitions])
    archived = pd.read_csv(ROOT / "phase29/bolus_metrics_by_episode.csv")
    archive_ids = archived[archived.arm.eq("Actual")].episode_id.to_numpy()
    records = records[records.episode_id.isin(archive_ids)].reset_index(drop=True)
    np.testing.assert_array_equal(records.episode_id, archive_ids)
    assert len(records) == 3949 and records.patient_id.nunique() == 23
    groups = {key: g[original.COLS].to_numpy(dtype=np.float32, copy=True)
              for key, g in clean.groupby(["dataset", "patient_id"])}
    previous, events = [], []
    for d in records.itertuples(index=False):
        rows = groups[(d.dataset, d.patient_id)]
        i = d.patient_start_row
        previous.append(rows[i-288:i+1].copy())
        events.append(rows[i:i+288, 1:].copy())
    return records, np.stack(previous), np.stack(events)


def priors(model, frame, episodes):
    n = len(episodes)
    result = dict(g2=np.ones(n), c4=np.ones((n,4)), offset=np.zeros((n,3,24)), support=np.zeros((n,3), int),
                  feedback_values=np.zeros((n,2)), feedback_support=np.zeros((n,2), int))
    recipe = model.residual_plan["recipes"]["short"]
    settings = model.residual_plan["residual"]
    for split in ("development", "validation"):
        patients = frame[frame.split.eq(split)]
        bundle = build_windows(patients, split, stride=24)
        history, known, target = (x.numpy() for x in bundle.dataset.tensors)
        replay = np.ascontiguousarray(history[:, -73:])
        records = bundle.records
        proxy = origin_known_controls(known)
        evidence = model.evidence(patients, records, history, replay, proxy, target, include_sizes=True)
        ix = np.flatnonzero(episodes.split.eq(split))
        queries = episodes.iloc[ix].reset_index(drop=True)
        mapping = records.reset_index().set_index(["patient_id","origin"])
        source = mapping.reindex(pd.MultiIndex.from_frame(queries[["patient_id","start_timestamp"]]))["index"].to_numpy(int)
        raw = evidence.a0[source,TG]
        base = evidence.g2[source,TG]
        result["g2"][ix] = base/raw
        result["c4"][ix] = result["g2"][ix,None]
        profile_plan = model.c4_plan["profile"]
        for col, label in enumerate(profile_plan["context"]["bins"]["size"]["labels"]):
            p = evidence.size_profiles.get(label)
            if p is None:
                continue
            count = p.count[source]
            shift = np.where(count >= profile_plan["context"]["minimum_meals"], p.log_factor[source] - np.log(base/raw), 0.)
            scale = count/(count+profile_plan["support_prior"])
            result["c4"][ix,col+1] = np.clip(base*np.exp(model.c4_rule["blend"]*np.clip(scale*shift,-.35,.35)), LOWER[TG], UPPER[TG])/raw
        residual = target.astype(float) - model.native(replay, proxy, evidence.g2)
        result["offset"][ix], result["support"][ix] = residual_profiles(records, residual, queries, recipe, settings)
        for col, f in enumerate(evidence.feedback):
            result["feedback_values"][ix,col] = f.values[source,0]
            result["feedback_support"][ix,col] = f.support[source]
        print(f"Packaged R6 priors prepared for {len(ix)} {split} episode starts", flush=True)
    return result


def evaluate():
    ref = read_json(ROOT / "phase29/bolus_audit.json")
    if sha256(DATASET) != read_json(ROOT / "phase29/forecast_audit.json")["dataset_sha256"]:
        raise ValueError("Phase 30 simulation requires the exact authorized Phase 29 dataset")
    model = R6Model()
    frame = pd.read_parquet(DATASET, filters=[("split","in",["development","validation"])])
    frame = frame.sort_values(["dataset","patient_id","timestamp"]).reset_index(drop=True)
    frame["timestamp"] = pd.to_datetime(frame.timestamp)
    records, previous, events = matched_population(frame)
    # Use canonical policy; archived effective_configuration.json was only an
    # additional audit source. The saved Phase 29 policy hash must match.
    policy = original.load_migrated_configuration(original.PREDICTION / "bolus_optimization/migrated_selected_configuration.json")
    if policy.sha256 != ref["original_optimizer_policy_hash"]:
        raise ValueError("Bolus policy differs from Phase 29")
    doses = np.array([d.bolus_u for d in original.generate_bolus_candidates(policy.search)], dtype=np.float32)
    np.testing.assert_array_equal(doses, np.arange(41)*.5)
    assert policy.scoring.insulin_weight == 0.
    start = perf_counter()
    evidence = priors(model, frame, records)
    WORK.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(exist_ok=True)
    for name in ARMS:
        original.run_arm(name, records, previous, events, model.final.model, model.encoder, policy, doses,
                         evidence, model.s3_plan, model.s3_rule, model.rule, model.gate_plan, model.residual_plan,
                         model_kind="R6", recorded_arm=name.endswith("_recorded"), own_outcome=True, work=WORK)
    # Actual CGM is read only by the evaluator after both model simulations.
    clean = frame.loc[frame.source_minute_count.eq(5)]
    grouped = {key: g.reset_index(drop=True) for key,g in clean.groupby(["dataset","patient_id"])}
    actual = np.full((len(records),288),np.nan)
    for i,row in enumerate(records.itertuples(index=False)):
        patient = grouped[(row.dataset,row.patient_id)]
        start_ix = row.patient_start_row
        observed = patient.cgm_mg_dl.iloc[start_ix+1:start_ix+289].to_numpy()
        actual[i,:len(observed)] = observed
    mask = np.isfinite(actual)
    assert mask.sum() == ref["observation_targets"]
    detail = []
    for name in ARMS:
        with np.load(WORK/f"{name}.npz") as data:
            assert (data["fail"] == -1).all() and (data["refresh_count"] == 11).all()
            detail.append(phase281.summaries(records,data["glucose"].astype(float),data["deliveries"],
                np.ones(len(records),bool),mask,name,data["negative"],actual))
    current = pd.concat(detail)
    reference = pd.read_csv(ROOT / "phase29/bolus_metrics_by_episode.csv")
    reference = reference[reference.arm.isin(ARMS)]
    fields = [*phase281.METRICS,"negative_egp_pct","trajectory_mae_mg_dl","trajectory_rmse_mg_dl","trajectory_bias_mg_dl"]
    keys = ["arm","episode_id"]
    a,b = [x.set_index(keys)[fields].sort_index() for x in (current,reference)]
    current_summary = current.groupby(["arm","patient_id"])[fields].mean().groupby("arm").mean()
    baseline = pd.read_csv(ROOT/"phase29/bolus_comparison.csv").set_index("arm").loc[list(ARMS),fields]
    result = current_summary.stack().rename("integrated").to_frame().join(baseline.stack().rename("phase29"))
    result["delta"] = result.integrated-result.phase29
    result.to_csv(RESULTS/"bolus_parity.csv")
    error = float(np.max(np.abs(a.to_numpy()-b.to_numpy())))
    write_json(RESULTS/"bolus_audit.json",{"seed":123,"episodes":len(records),"patients":records.patient_id.nunique(),
        "policy_sha256":policy.sha256,"elapsed_seconds":perf_counter()-start,"max_episode_metric_delta":error,
        "max_summary_metric_delta":float(result.delta.abs().max()),"numeric_failures":0})
    print(result.to_string(), flush=True)
    pd.testing.assert_frame_equal(a,b,atol=1e-7,rtol=1e-6,check_dtype=False)


if __name__ == "__main__":
    torch.set_num_threads(1)
    with threadpool_limits(limits=1):
        evaluate()
