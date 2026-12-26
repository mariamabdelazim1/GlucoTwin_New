"""Replay four frozen Padova models under a committed exploratory test lock."""
from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import datetime, timezone

import pandas as pd

import run_phase10 as phase10
import run_phase10_5 as padova
import run_phase11 as phase11
import run_phase15 as phase15
from common import (
    AUTHORIZED_DATASET_SHA, DATASET, EXPECTED_DATASET_SHA, PREDICTIONS, REPO, ROOT, ResearchData,
    _checkpoint_split_map, build_windows, read_json, sha256, write_json,
)
from run_phase4 import configure_torch

LOCK = ROOT / "phase15_5_lock.json"
RESULTS = ROOT / "phase15_5"
WORK = PREDICTIONS / "phase15_5"
A0, G2, R4, G5 = VARIANTS = ("A0", "A0+G2", "R4", "P15-G5")
BASELINES = (A0, G2)


def verify_lock():
    commit = phase11.checked_commit(LOCK)
    plan = read_json(LOCK)
    for path, digest in plan["files"].items():
        file = REPO / path
        if sha256(file) != digest:
            raise ValueError(f"Frozen Phase 15.5 input changed: {path}")
        if path.endswith((".py", "_protocol.md")) and padova.git("show", f"{commit}:{path}") != file.read_bytes():
            raise ValueError(f"Code or protocol was absent from the pretesting commit: {path}")
    gate_plan, residual_plan, final, protocol, config, g2 = phase15.verify_plan()
    selected = read_json(phase15.LOCK)["rules"][G5]
    if selected != plan["gate_rule"] or gate_plan["frozen_residual_rules"][0] != plan["residual_rule"]:
        raise ValueError("Archived R4 or P15-G5 settings changed")
    components = [rule for rule in gate_plan["rules"] if rule["rule_id"] in selected["components"]]
    if components != plan["gate_components"]:
        raise ValueError("Archived P15-G5 component settings changed")
    split_map = _checkpoint_split_map(final.checkpoint)
    original = {("PadovaBaseline", patient) for patient in plan["testing"]["test_patients"]}
    if {key for key, value in split_map.items() if value == "testing"} != original:
        raise ValueError("Checkpoint test patients differ from the six locked subjects")
    if protocol.original["window_stride_steps"] != plan["testing"]["stride_steps"]:
        raise ValueError("Window stride differs from the archived test protocol")
    return plan, commit, gate_plan, residual_plan, final, protocol, config, g2


def evaluation_role(frame, windows):
    """Expose only the verified testing cohort to the frozen causal ledger routines."""
    if set(frame.split) != {"testing"} or set(windows.records.split) != {"testing"}:
        raise ValueError("The Phase 15.5 adapter requires one testing-only cohort")
    patients = set(frame[["dataset", "patient_id"]].itertuples(index=False, name=None))
    if patients != set(windows.records[["dataset", "patient_id"]].itertuples(index=False, name=None)):
        raise ValueError("Ledger and forecast windows must cover the same verified patients")
    return frame.assign(split="validation"), replace(windows, records=windows.records.assign(split="validation"))


def check_baseline_parity(metrics):
    paths = [ROOT / "phase11" / f"{name}_metrics.csv" for name in ("pooled", "per_patient")]
    prior = pd.concat([pd.read_csv(path).query("split == 'testing'") for path in paths], ignore_index=True)
    keys = ["experiment", "scenario", "scope", "horizon_min", "patient_id"]
    measures = ["n", "low_n", "normal_n", "high_n", "mae", "low_mae", "normal_mae", "high_mae",
                "threshold_accuracy", "low_threshold_accuracy", "normal_threshold_accuracy", "high_threshold_accuracy",
                "low_recall", "high_recall", "false_low_count", "false_high_count", "missed_low_count", "missed_high_count"]
    new, archived = (rows[rows.experiment.isin(BASELINES)].set_index(keys)[measures].sort_index()
                     for rows in (metrics, prior))
    pd.testing.assert_frame_equal(new, archived, check_dtype=False, atol=1e-7, rtol=1e-6)
    return (new - archived).abs().groupby(level=keys[:4]).max().add_suffix("_max_abs_delta").reset_index()


def test():
    plan, commit, gate_plan, residual_plan, final, protocol, config, g2 = verify_lock()
    configure_torch(protocol.original)
    WORK.mkdir(parents=True, exist_ok=True)
    with (WORK / "testing_started.txt").open("x") as marker:
        marker.write(f"{commit} {datetime.now(timezone.utc).isoformat()}\n")
    rows = pd.read_parquet(DATASET, filters=[("split", "==", "testing")])
    rows["timestamp"] = pd.to_datetime(rows.timestamp)
    frame = padova.verify_test_rows(rows, plan["testing"])
    stride = protocol.original["window_stride_steps"]
    windows = build_windows(frame, "testing", stride=stride)
    audit = phase10.audit_origins(frame.assign(segment=0), windows, stride)
    audit["deployment_inputs_sha256"] = padova.verify_proxy(windows)
    prior = read_json(ROOT / "phase10_5" / "provenance.json")["test_windows"]
    if any(prior[key] != value for key, value in audit.items()):
        raise ValueError("The testing tensors differ from Phase 10.5")
    patients = windows.records.groupby("patient_id").size().to_dict()
    if patients != dict.fromkeys(plan["testing"]["test_patients"], plan["testing"]["windows_per_patient"]):
        raise ValueError("Test patients or window counts differ from the pretesting lock")

    role_frame, role_windows = evaluation_role(frame, windows)
    data = ResearchData(final, role_frame, {"loaded_split": "testing", "testing_rows_loaded": True})
    reference_plan = {**gate_plan, "frozen_residual_rules": [plan["residual_rule"]]}
    prepared, correction, forecasts = phase15.prepare_references(
        data, role_windows, protocol, config, g2, residual_plan, reference_plan, compare_a0=True,
    )
    tables = phase15.evaluate(prepared, correction, forecasts, {G5: plan["gate_rule"]}, data, reference_plan,
                              residual_plan, protocol)
    if set(tables["metrics"].experiment) != set(VARIANTS):
        raise ValueError("The testing comparison differs from the four locked models")
    parity = check_baseline_parity(tables["metrics"])
    RESULTS.mkdir(exist_ok=True)
    for name, table in tables.items():
        table.to_csv(WORK / f"{name}.csv", index=False)
    parity.to_csv(RESULTS / "baseline_reproduction.csv", index=False)
    write_json(RESULTS / "testing_audit.json", {
        **prepared.audit, **audit, "patients": patients, "testing_rows": len(frame), "lock_commit": commit,
        "lock_sha256": sha256(LOCK), "checkpoint_sha256": final.checkpoint_sha256,
        "expected_dataset_sha256": EXPECTED_DATASET_SHA, "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
        "exploratory_retest": True, "archived_baselines_reproduced": True,
    })
    print(f"Retested all four locked variants on {len(windows.records):,} matched windows.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--test", action="store_true")
    modes.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.test:
        test()
    else:
        from phase15_5_reporting import save_report
        save_report()


if __name__ == "__main__":
    main()
