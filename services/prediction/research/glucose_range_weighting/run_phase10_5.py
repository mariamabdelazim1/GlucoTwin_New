"""Evaluate frozen A0, R3, G0 and G2 on the six original Padova testing patients."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from dataclasses import replace
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import torch

import run_phase5_5 as phase55
import run_phase7 as phase7
import run_phase9 as phase9
import run_phase10 as phase10
from adaptive_calibration import origin_known_controls
from carb_calibration import meal_episodes
from common import (
    AUTHORIZED_DATASET_SHA, CHECKPOINTS, DATASET, EXPECTED_CHECKPOINT_SHA, EXPECTED_DATASET_SHA,
    FEATURES, INDEPENDENT_SPLIT, PREDICTIONS, REPO, ROOT, ResearchData, _checkpoint_split_map,
    build_windows, deployment_inputs, read_json, sha256, verify_research_assets, write_json,
)
from run_phase3 import SEEDS
from run_phase4 import configure_torch

PROTOCOL = ROOT / "phase10_5_protocol.json"
RESULTS = ROOT / "phase10_5"
WORK = PREDICTIONS / "phase10_5"
MARKER = WORK / "started.json"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=REPO)


def verify_protocol():
    lock = read_json(PROTOCOL)
    relative = PROTOCOL.relative_to(REPO)
    if git("show", f"HEAD:{relative}") != PROTOCOL.read_bytes():
        raise ValueError("The Phase 10.5 protocol must be committed before testing")
    commit = git("log", "-1", "--format=%H", "--", str(relative)).decode().strip()
    for path, expected in lock["frozen_files"].items():
        if sha256(REPO / path) != expected:
            raise ValueError(f"Frozen Phase 10.5 input changed: {path}")
        if path.endswith((".py", "phase10_5_protocol.md")):
            if hashlib.sha256(git("show", f"{commit}:{path}")).hexdigest() != expected:
                raise ValueError(f"Phase 10.5 code was not committed with the lock: {path}")
    return lock, commit


def verify_checkpoints(lock):
    final, _ = verify_research_assets()
    reference, config, provenance = phase9.benchmark()
    rule = phase9.read_lock(provenance)["rules"]["G2"]
    if config["g0"] != lock["g0"] or rule != lock["g2"]:
        raise ValueError("Personalization rules differ from the locked settings")
    splits = _checkpoint_split_map(final.checkpoint)
    expected = {("PadovaBaseline", patient) for patient in lock["test_patients"]}
    actual = {key for key, split in splits.items() if split == "testing"}
    outside = {patient for (_, patient), split in splits.items() if split != "testing"}
    if actual != expected or outside.intersection(lock["test_patients"]):
        raise ValueError("The original checkpoint does not have the six disjoint Padova testing patients")
    if (reference.original["window_stride_steps"] != lock["stride_steps"]
            or final.checkpoint["config"]["recent_raw"]
            or final.checkpoint["history_steps"] != 288 or final.checkpoint["horizon_steps"] != 24):
        raise ValueError("The frozen model and Padova window contract differ")

    for seed in SEEDS:
        a1 = torch.load(CHECKPOINTS / f"A1_seed{seed}_best.pt", map_location="cpu", weights_only=True)
        r3 = torch.load(phase55.WORK / "checkpoints" / f"R3_seed{seed}_best.pt", map_location="cpu", weights_only=True)
        for name, payload, weights in (("A1", a1, lock["a1_effective_weights"]),
                                       ("R3", r3, lock["r3_effective_weights"])):
            summary = payload["summary"]
            if (payload["source_checkpoint_sha256"] != EXPECTED_CHECKPOINT_SHA
                    or summary["run_id"] != f"{name}_seed{seed}" or summary["seed"] != seed
                    or summary["effective_weights"] != weights):
                raise ValueError(f"Frozen {name} checkpoint provenance differs for seed {seed}")
        training = r3["training_protocol"]
        objective = training["objective"]
        if (training["model_factory"] != reference.model_factory.signature
                or training["model_factory"]["settings"] != {"raw_completed_steps": 288, "extra": None}
                or objective["settings"] != {"low": 2.0} or objective["falling"] is not None
                or objective["T4_coefficient"] != reference.shape_coefficient
                or objective["T4"] != reference.phase3["experiments"]["T4"]
                or objective["run"]["provenance"]["testing_rows_loaded"]):
            raise ValueError(f"Frozen R3 preprocessing or objective differs for seed {seed}")
    return final, reference, config, rule


def verify_test_rows(frame, lock):
    keys = ["dataset", "patient_id"]
    required = [*keys, "split", "timestamp", *FEATURES, "source_minute_count", "cgm_measurement_timestamp"]
    expected = {("PadovaBaseline", patient, "testing") for patient in lock["test_patients"]}
    observed = set(frame[[*keys, "split"]].itertuples(index=False, name=None))
    if observed != expected or len(frame) != lock["test_rows"] or frame[required].isna().any().any():
        raise ValueError("The data differ from the six locked complete Padova testing patients")
    frame = frame.sort_values([*keys, "timestamp"]).reset_index(drop=True)
    unavailable = pd.to_datetime(frame.cgm_measurement_timestamp) > frame.timestamp
    if (frame.duplicated([*keys, "timestamp"]).any()
            or frame.groupby(keys).timestamp.diff().dropna().ne(pd.Timedelta(minutes=5)).any()
            or not frame.source_minute_count.eq(5).all() or unavailable.any()
            or not np.isfinite(frame[FEATURES]).all().all() or not frame.cgm_mg_dl.gt(0).all()
            or not frame[FEATURES[1:]].ge(0).all().all()):
        raise ValueError("Invalid, incomplete or unavailable testing observation")
    return frame


def verify_proxy(windows):
    known = windows.dataset.tensors[1]
    scheduled = deployment_inputs(known).numpy()
    held = origin_known_controls(known.numpy())
    np.testing.assert_array_equal(scheduled, held, err_msg="Padova scheduled basal differs from held basal")
    return phase55.tensor_digest(scheduled)


def run():
    from phase10_5_reporting import save_aggregates

    if MARKER.exists():
        raise ValueError("This workspace already opened the frozen Padova testing evaluation")
    lock, protocol_commit = verify_protocol()
    final, reference, config, rule = verify_checkpoints(lock)
    configure_torch(reference.original)
    WORK.mkdir(parents=True, exist_ok=True)
    started = {"started_utc": datetime.now(timezone.utc).isoformat(), "protocol_commit": protocol_commit,
               "protocol_sha256": sha256(PROTOCOL)}
    with MARKER.open("x") as marker:
        json.dump(started, marker)
    rows = pd.read_parquet(DATASET, filters=[("split", "==", "testing")])
    rows["timestamp"] = pd.to_datetime(rows.timestamp)
    frame = verify_test_rows(rows, lock)
    stride = lock["stride_steps"]
    windows = build_windows(frame, "testing", stride=stride)
    origins = phase10.audit_origins(frame.assign(segment=0), windows, stride)
    per_patient = windows.records.groupby("patient_id").size().to_dict()
    if origins["window_count"] != lock["windows"] or per_patient != dict.fromkeys(
        lock["test_patients"], lock["windows_per_patient"],
    ):
        raise ValueError("Testing windows differ from the locked patient counts")
    origins["deployment_inputs_sha256"] = verify_proxy(windows)
    origins["windows_per_patient"] = per_patient

    # The frozen calibration helpers accept the independent evaluation role explicitly.
    # Keep the original testing labels in the source data and cohort audit.
    windows = replace(windows, records=windows.records.assign(split=INDEPENDENT_SPLIT))
    prep = read_json(phase7.CONFIG)
    episodes = meal_episodes(frame.assign(split=INDEPENDENT_SPLIT), INDEPENDENT_SPLIT, prep, allow_independent=True)
    data = ResearchData(final, frame, {})
    metrics, physiology, application, detail = phase10.evaluate(
        data, windows, episodes, reference, config, rule, prep, independent=True,
    )
    metrics = metrics[~metrics.patient_id.str.startswith("source:")]
    RESULTS.mkdir(exist_ok=True)
    for name, table in {"metrics": metrics, "physiology": physiology, "application": application}.items():
        table.to_csv(WORK / f"{name}.csv", index=False)
    write_json(RESULTS / "provenance.json", {
        **started, "data_path": str(DATASET.relative_to(REPO)), "loaded_splits": ["testing"],
        "expected_dataset_sha256": EXPECTED_DATASET_SHA, "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
        "strict_production_verification": "rejected_as_expected", "testing_rows": len(frame),
        "checkpoint_sha256": final.checkpoint_sha256, "g0": config["g0"], "g2": rule,
        "same_padova_scheduled_and_origin_held_proxy": True, "test_windows": origins, **detail,
    })
    save_aggregates()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--test", action="store_true")
    actions.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.test:
        run()
    else:
        from phase10_5_reporting import save_aggregates
        save_aggregates()


if __name__ == "__main__":
    main()
