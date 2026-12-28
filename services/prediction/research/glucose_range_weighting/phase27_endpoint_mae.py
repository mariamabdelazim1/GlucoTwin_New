"""Recover frozen A0/R6 deployment-proxy endpoint MAEs at five horizons."""
from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import evaluate_phase19_4 as e194
import evaluate_phase21 as e21
import rapid_trend_correction as rapid
import run_phase11 as phase11
import run_phase20 as phase20
import run_phase24 as phase24
import run_phase27 as phase27
import train_phase19_4 as t194
from adaptive_calibration import origin_known_controls
from adaptive_selection import historical_indicators
from common import ROOT, read_json, sha256, write_json
from phase22_forecasts import verify_sources
from phase27_forecasts import trace
from run_phase3 import SCENARIOS, SEEDS
from timing_state_diagnostics import glucose_from_trace, replay_batch

HORIZONS = (5, 30, 60, 90, 120)
MODE = SCENARIOS[1]
RESULTS = ROOT / "phase27"
R6 = "P24-R6"


def endpoint_mae(prediction, target):
    """Score the single future observation at each requested time, in float64."""
    prediction = np.asarray(prediction, dtype=np.float64)
    target = np.asarray(target, dtype=np.float64)
    if (prediction.ndim != 2 or prediction.shape != target.shape or
            prediction.shape[1] != 24 or not len(prediction)):
        raise ValueError("Expected matched nonempty 24-step future trajectories")
    if not np.isfinite(prediction).all() or not np.isfinite(target).all():
        raise ValueError("Nonfinite prediction or target")
    positions = np.asarray(HORIZONS) // 5 - 1
    return np.abs(prediction[:, positions] - target[:, positions]).mean(axis=0)


def locked_sources():
    """Verify the original Phase 27 plan and validation lock before test access."""
    _, plan_commit = phase27.verify_plan()
    validation_commit = phase11.checked_commit(phase27.VALIDATION_LOCK)
    lock = read_json(phase27.VALIDATION_LOCK)
    if (lock["plan_sha256"] != sha256(phase27.PLAN) or lock["plan_commit"] != plan_commit or
            any(sha256(RESULTS / name) != digest for name, digest in lock["files"].items())):
        raise ValueError("The original pretesting validation lock changed")
    archive_commit = phase11.checked_commit(RESULTS / "testing_metrics.csv")
    phase11.checked_commit(RESULTS / "testing_audit.json")
    archive = read_json(RESULTS / "testing_audit.json")
    if archive["plan_commit"] != plan_commit or archive["validation_lock_commit"] != validation_commit:
        raise ValueError("The recorded Phase 27 testing provenance changed")
    return archive, archive_commit


def replay_proxy(*, return_states=False, seeds=SEEDS):
    archive, archive_commit = locked_sources()
    frozen, phase21_lock, identities = verify_sources()
    _, s3_plan, s3_rule, *_ = frozen
    r6_commit = phase11.checked_commit(phase24.LOCK)
    lock = read_json(phase24.LOCK)
    if (any(sha256(phase24.RESULTS/f"{name}.csv") != digest for name,digest in lock["evidence"].items()) or
            identities != archive["checkpoint_identity"] or r6_commit != archive["r6_lock_commit"]):
        raise ValueError("Frozen checkpoint or R6 rule differs from Phase 27")
    # Original shared preparation verifies the held-basal/no-new-events tensor,
    # the exact six test patients and every history, origin and target digest.
    # The existing preparation also computes shared references used by the
    # historical calibration. Only the deployment-proxy endpoints are scored.
    prepared = phase20.prepare("testing", *frozen)
    if (prepared.identity != archive["cohort_identity"] or len(prepared.records) != 12882 or
            prepared.data.compatibility.get("testing_rows_loaded") is not True):
        raise ValueError("Original matched Phase 27 testing cohort changed")
    np.testing.assert_array_equal(prepared.futures[MODE],origin_known_controls(prepared.futures[SCENARIOS[0]]))
    assert (prepared.futures[MODE][:, 1:, 1:] == 0.).all()
    assert prepared.records.patient_id.nunique() == 6
    histories = torch.from_numpy(prepared.history)
    origin = prepared.origin
    historical = historical_indicators(prepared.history)
    # Phase 27 retained these exact reference path values after its additional
    # raw simulator parity check, so retain the same numeric representation.
    a0 = prepared.refs["A0"][MODE].astype(np.float64)
    anchor, _ = replay_batch(prepared.replay, prepared.theta["A0"])
    a0_check, _, bad, _ = trace(prepared,anchor,prepared.theta["A0"],MODE)
    np.testing.assert_allclose(a0_check,a0,atol=.003,rtol=0.)
    if bad.any():
        raise ValueError("Invalid A0 state")
    origin_states = {"A0": (anchor, prepared.theta["A0"])} if return_states else None
    r6 = []
    for seed in seeds:
        model = e21.load_model(prepared,"F5",seed,phase21_lock["checkpoints"][f"F5/{seed}"])
        raw = t194.parameters(model,histories)
        adjusted = e194.personalize(raw,prepared.theta["A0"],prepared.c4_theta)
        states, _ = replay_batch(prepared.replay,adjusted)
        np.testing.assert_allclose(glucose_from_trace(states),origin,rtol=0.,atol=1e-9)
        filtered, _, fallbacks = e194.apply_s3(prepared.replay,adjusted,states,s3_plan,s3_rule)
        base, _, bad, _ = trace(prepared,filtered,adjusted,MODE,prepared.correction)
        base = base.astype(np.float64)
        if bad.any() or fallbacks:
            raise ValueError("Frozen Phase 27 F5+S3 physiology did not reproduce")
        basis = rapid.signals(historical,origin,base)
        corrected = rapid.apply_rule(lock["rules"][R6],basis,base,origin)
        np.testing.assert_array_equal(corrected[:,-1],base[:,-1])
        r6.append(corrected)
        if return_states:
            origin_states[seed] = (filtered, adjusted)
        print(f"Replayed frozen deployment-proxy seed {seed} on 12,882 windows.",flush=True)
    result = (prepared, a0, np.stack(r6), archive, archive_commit)
    return (*result, origin_states) if return_states else result


def verify_archive(by_patient):
    archived = pd.read_csv(RESULTS/"testing_metrics.csv")
    selected = archived[(archived.scenario==MODE)&(archived.scope=="endpoint")&
                        archived.experiment.isin(("A0",R6))]
    keys = ["experiment","seed","patient_id","horizon_min"]
    actual = by_patient[by_patient.horizon_min.isin((30,60,120))].set_index(keys)
    expected = selected.set_index(keys)
    pd.testing.assert_frame_equal(actual[["n","mae"]].sort_index(),
                                  expected[["n","mae"]].sort_index(),rtol=1.e-6,atol=1.e-7,check_dtype=False)
    return float((actual.mae-expected.mae).abs().max())


def main():
    prepared,a0,r6,archive,archive_commit = replay_proxy()
    target = prepared.target
    patients = {"all":slice(None),**prepared.records.groupby("patient_id").indices}
    rows = []
    for seed,prediction in zip(SEEDS,r6,strict=True):
        for experiment,path in (("A0",a0),(R6,prediction)):
            for patient,ix in patients.items():
                for horizon,mae in zip(HORIZONS,endpoint_mae(path[ix],target[ix]),strict=True):
                    rows.append({"experiment":experiment,"seed":seed,"scenario":MODE,"patient_id":patient,
                                 "horizon_min":horizon,"n":len(target[ix]),"mae":mae})
    detail = pd.DataFrame(rows)
    max_diff = verify_archive(detail)
    pooled = detail[detail.patient_id.eq("all")]
    mean = pooled.groupby(["experiment","horizon_min"])["mae"].mean().unstack(0)
    sd = pooled.groupby(["experiment","horizon_min"])["mae"].std(ddof=1).unstack(0)
    table = pd.DataFrame({"A0_mae_mg_dl":mean["A0"],"R6_mean_mae_mg_dl":mean[R6],"R6_sd_mg_dl":sd[R6]})
    table["mae_reduction_mg_dl"] = table.A0_mae_mg_dl-table.R6_mean_mae_mg_dl
    table["percentage_improvement"] = 100.*table.mae_reduction_mg_dl/table.A0_mae_mg_dl
    table["windows"] = len(target)
    for h,field,expected in ((60,"A0_mae_mg_dl",17.56),(60,"R6_mean_mae_mg_dl",16.76),(120,"A0_mae_mg_dl",25.22)):
        if round(table.loc[h,field],2) != expected:
            raise ValueError(f"Historical rounded MAE differs at {h} minutes: {table.loc[h,field]}")
    table.to_csv(RESULTS/"deployment_endpoint_mae.csv",float_format="%.3f")
    detail.to_csv(RESULTS/"deployment_endpoint_mae_by_seed_patient.csv",index=False)
    write_json(RESULTS/"deployment_endpoint_mae_audit.json",{
        "evaluated_utc":datetime.now(timezone.utc).isoformat(),"scenario":MODE,"horizons_min":list(HORIZONS),
        "seeds":list(SEEDS),"original_testing_metrics_commit":archive_commit,
        "cohort_identity":archive["cohort_identity"],"checkpoint_identity":archive["checkpoint_identity"],
        "r6_lock_commit":archive["r6_lock_commit"],"original_plan_commit":archive["plan_commit"],
        "validation_lock_commit":archive["validation_lock_commit"],"dataset_sha256":archive["actual_dataset_sha256"],
        "expected_dataset_sha256":archive["expected_dataset_sha256"],"max_abs_archived_endpoint_mae_difference":max_diff,
        "full_30_60_120_endpoint_reproduction":True,"exploratory_retest":True,"no_retraining_or_tuning":True,
        "forecast_source":"recomputed from frozen Phase 27 components; original testing path arrays unavailable"})
    lines=["# Phase 27 — Deployment-proxy endpoint MAE at five horizons","",
           "Frozen A0 and Phase 24 R6 were replayed using the exact Phase 27 testing adapter. All 12,882 windows (2,147 per patient) from the six original Padova testing patients match the archived patient, origin, history, deployment-input and target identities. No saved Phase 27 per-window testing forecasts were present, so the original frozen components were rerun. No model was trained, tuned or changed. Only deployment-proxy metrics are evaluated: no new meals or boluses after the origin, origin-known events retained, and basal held at its origin value. Historical personalization uses only completed responses and the R6 confidence gate sees the origin-causal proxy trajectory. This is an exploratory supplementary retest on previously exposed patients.","",
           "| Horizon | A0 MAE (mg/dL) | R6 mean ± SD (mg/dL) | MAE reduction (mg/dL) | Improvement |","|---|---:|---:|---:|---:|"]
    for h,row in table.iterrows():
        lines.append(f"| {h} min | {row.A0_mae_mg_dl:.3f} | {row.R6_mean_mae_mg_dl:.3f} ± {row.R6_sd_mg_dl:.3f} | {row.mae_reduction_mg_dl:.3f} | {row.percentage_improvement:.3f}% |")
    lines += ["","MAE is computed at the single future boundary (indices 0, 5, 11, 17 and 23). R6 is the mean of the three per-seed endpoint MAEs; SD is the sample standard deviation (seeds 42, 123 and 2026). A0 is deterministic. Reduction is A0 minus mean R6 MAE, and percentage improvement divides this difference by unrounded A0 MAE. A negative reduction indicates higher R6 error.","",
              f"The existing 30-, 60- and 120-minute MAEs reproduce for both models, all three seeds, pooled and each patient. Maximum absolute archived difference is {max_diff:.8g} mg/dL. At 60 minutes, A0 rounds to 17.56 and R6 to 16.76 mg/dL. At 120 minutes, A0 rounds to 25.22 mg/dL. No discrepancy required changing the protocol.","",
              f"The authorized research-only dataset SHA-256 mismatch is unchanged (expected `{archive['expected_dataset_sha256']}`, actual `{archive['actual_dataset_sha256']}`). Production integrity checks and optimizers remain untouched.","",
              "Reproduce with `python phase27_endpoint_mae.py` from the research directory. See [comparison CSV](phase27/deployment_endpoint_mae.csv), [per-seed and per-patient measurements](phase27/deployment_endpoint_mae_by_seed_patient.csv), and [verification audit](phase27/deployment_endpoint_mae_audit.json)."]
    (ROOT/"PHASE_27_ENDPOINT_MAE.md").write_text("\n".join(lines)+"\n")
    print(table.to_string(float_format=lambda x:f"{x:.6f}"),flush=True)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main()
