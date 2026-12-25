"""Evaluate frozen personalization once on independent archived patients."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import torch

import run_phase5_5 as phase55
import run_phase6 as phase6
import run_phase7 as phase7
import run_phase9 as phase9
from adaptive_calibration import origin_known_controls, rule_strength
from carb_calibration import TG, correct_gastric_time, meal_episodes
from common import (
    BASELINE, CHECKPOINTS, FEATURES, INDEPENDENT_SPLIT, PREDICTIONS, REPO, ROOT, ResearchData,
    build_model, build_windows, load_research_data, optimize, read_json, sha256, verify_research_assets, write_json,
)
from phase6_reporting import curve_metric_rows
from physiology_diagnostics import simulate_batch
from run_phase3 import SCENARIOS, SEEDS
from run_phase4 import configure_torch

PROTOCOL = ROOT / "phase10_protocol.json"
RESULTS = ROOT / "phase10"
WORK = PREDICTIONS / "phase10"
MARKER = WORK / "started.json"
VARIANTS = ("A0", "R3", "G0", "G2")
ARCHIVE_COLUMNS = {
    "source_dataset": "dataset", "source_subject_id": "patient_id", "timestamp": "timestamp",
    "glucose_mg_dl": "cgm_mg_dl", "basal_rate_u_per_hr": "basal_rate_u_per_hour",
    "bolus_units": "bolus_u", "carb_grams": "carbs_g",
}
OBSERVATION_FLAGS = ("glucose_is_observed", "basal_is_observed", "bolus_is_observed", "carb_is_observed")


def verify_protocol(archive):
    lock = read_json(PROTOCOL)
    for relative, expected in lock["frozen_files"].items():
        if sha256(REPO / relative) != expected:
            raise ValueError(f"Frozen Phase 10 file changed: {relative}")
    if sha256(archive) != lock["clinical_archive_sha256"]:
        raise ValueError("Clinical archive identity differs from the pre-outcome protocol")
    for path in (PROTOCOL, *(REPO / item for item in lock["frozen_files"] if item.endswith((".py", "_protocol.md")))):
        committed = subprocess.check_output(["git", "show", f"HEAD:{path.relative_to(REPO)}"], cwd=REPO)
        if hashlib.sha256(committed).hexdigest() != sha256(path):
            raise ValueError(f"Phase 10 requires a committed protocol and frozen code: {path.name}")
    return lock


def observed_segments(raw, sources):
    frame = raw.loc[raw.source_dataset.isin(sources)].rename(columns=ARCHIVE_COLUMNS).copy()
    frame["timestamp"] = pd.to_datetime(frame.timestamp, format="mixed")
    keys = ["dataset", "patient_id"]
    if frame[[*keys, "timestamp"]].isna().any().any() or frame.duplicated([*keys, "timestamp"]).any():
        raise ValueError("Missing or duplicate independent patient timestamps")
    complete = np.isfinite(frame[FEATURES]).all(axis=1) & frame.cgm_mg_dl.gt(0)
    complete &= frame[FEATURES[1:]].ge(0).all(axis=1)
    complete &= frame.glucose_is_observed.eq(1) & frame.basal_is_observed.eq(1)
    complete &= frame.bolus_u.eq(0) | frame.bolus_is_observed.eq(1)
    complete &= frame.carbs_g.eq(0) | frame.carb_is_observed.eq(1)
    eligible = frame.loc[complete].sort_values([*keys, "timestamp"]).copy()
    eligible["segment"] = eligible.groupby(keys).timestamp.diff().ne(pd.Timedelta(minutes=5)).cumsum()
    audit = pd.concat([
        frame.groupby(keys).size().rename("archive_rows"),
        eligible.groupby(keys).size().rename("complete_rows"),
    ], axis=1).fillna(0).astype(int).reset_index()
    eligible["split"] = INDEPENDENT_SPLIT
    eligible["source_minute_count"] = 5
    eligible["cgm_measurement_timestamp"] = eligible.timestamp
    return eligible, audit


def audit_origins(frame, windows, stride):
    records = windows.records
    keys = ["dataset", "patient_id", "segment"]
    offset = 0
    for (dataset, patient, _), segment in frame.groupby(keys, sort=True):
        indexes = np.arange(optimize.HISTORY, len(segment) - optimize.HORIZON, stride)
        rows = records.iloc[offset:offset + len(indexes)]
        if (len(rows) != len(indexes) or not rows.dataset.eq(dataset).all()
                or not rows.patient_id.eq(patient).all()
                or not np.array_equal(rows.origin.to_numpy(), segment.timestamp.iloc[indexes].to_numpy())):
            raise AssertionError("Independent forecast origins do not match complete source segments")
        values = segment[FEATURES].to_numpy(np.float32)
        for tensor, index, columns in zip(
            windows.dataset.tensors,
            (np.arange(-optimize.HISTORY, 1), np.arange(optimize.HORIZON), np.arange(1, optimize.HORIZON + 1)),
            (slice(None), slice(1, None), 0),
            strict=True,
        ):
            np.testing.assert_array_equal(tensor[offset:offset + len(indexes)].numpy(),
                                          values[indexes[:, None] + index, columns])
        offset += len(indexes)
    if offset != len(records) or records.duplicated(["dataset", "patient_id", "origin"]).any():
        raise AssertionError("Independent forecast origins are incomplete or duplicated")
    cohorts = records[["dataset", "patient_id", "origin"]].to_csv(index=False).encode()
    return {"window_count": offset, "origins_sha256": hashlib.sha256(cohorts).hexdigest(),
            "history_sha256": phase55.tensor_digest(windows.dataset.tensors[0].numpy()),
            "known_inputs_sha256": phase55.tensor_digest(windows.dataset.tensors[1].numpy()),
            "targets_sha256": phase55.tensor_digest(windows.dataset.tensors[2].numpy())}


@torch.inference_mode()
def a1_parameters(final, seed, histories):
    saved = torch.load(CHECKPOINTS / f"A1_seed{seed}_best.pt", map_location="cpu", weights_only=True)
    if saved["source_checkpoint_sha256"] != sha256(BASELINE) or saved["summary"]["run_id"] != f"A1_seed{seed}":
        raise ValueError("Incorrect A1 guardrail checkpoint")
    model = build_model(final)
    model.load_state_dict(saved["state_dict"], strict=True)
    model.eval()
    return torch.cat([model(batch) for batch in histories.split(2048)]).numpy()


def check_parameters(theta):
    if not np.isfinite(theta).all() or (theta < optimize.LOWER).any() or (theta > optimize.UPPER).any():
        raise ValueError("Physiological parameters left their frozen bounds")


def evaluate(data, windows, episodes, reference, config, rule, prep, *, independent):
    histories, replay, futures, target = phase7.forecast_inputs(windows)
    futures[SCENARIOS[1]] = origin_known_controls(futures[SCENARIOS[0]])
    records = windows.records.copy()
    if records.groupby("patient_id").dataset.nunique().gt(1).any():
        raise ValueError("Patient IDs collide across independent sources")
    patients = records.groupby("patient_id").indices
    sources = records.groupby("dataset").indices
    weights = np.full(len(records), 70.)
    metrics, physiology, application, scored_meals, parity = [], [], [], {}, {}

    for original in ("A0", "A1", "R3"):
        for seed in (42,) if original == "A0" else SEEDS:
            if original == "A1":
                theta = a1_parameters(data.final, seed, histories)
            else:
                theta, _ = phase6.estimate_reference(original, seed, data, reference, histories)
            parameters = {original: theta}
            if original == "R3":
                meal_history = torch.from_numpy(episodes.history)
                meal_theta, _ = phase6.estimate_reference(original, seed, data, reference, meal_history)
                factors, evidence, scored_meals[str(seed)] = phase9.calibrated_inputs(
                    records, episodes, meal_theta, config, prep, allow_independent=independent,
                )
                gate = evidence[rule["days"]]
                g0 = config["g0"]["strength"]
                for name, scale in (("G0", np.full(len(theta), g0)), ("G2", rule_strength(rule, gate, g0))):
                    estimate = correct_gastric_time(theta, factors * scale, 1.)
                    np.testing.assert_array_equal(estimate[:, np.arange(7) != TG], theta[:, np.arange(7) != TG])
                    fallback = factors * scale == 0.
                    np.testing.assert_array_equal(estimate[fallback], theta[fallback])
                    parameters[name] = estimate
                    application.extend(phase9.application_rows(records, name, seed, factors, scale,
                                                                gate if name == "G2" else None))
            for scenario, controls in futures.items():
                prior_negative = None
                for name, estimate in parameters.items():
                    check_parameters(estimate)
                    prediction = phase6.native_forecast(replay, controls, estimate)
                    if name != "A1":
                        replica, _, negative = simulate_batch(replay, controls, estimate, weights)
                        np.testing.assert_allclose(prediction, replica, rtol=0., atol=.003, equal_nan=True)
                        parity[f"{name}_{seed}_{scenario}"] = float(np.nanmax(np.abs(prediction - replica)))
                        if prior_negative is not None:
                            np.testing.assert_array_equal(negative, prior_negative)
                        prior_negative = negative
                        physiology.extend(phase7.validity_rows(name, seed, scenario, prediction, negative, patients))
                    metrics.extend(curve_metric_rows(name, seed, scenario, prediction, target, records))
                    if independent and name != "A1":
                        for source, indexes in sources.items():
                            rows = curve_metric_rows(name, seed, scenario, prediction[indexes], target[indexes],
                                                     records.iloc[indexes].reset_index(drop=True))
                            metrics.extend({**row, "patient_id": f"source:{source}"} for row in rows
                                           if row["patient_id"] == "all")
            print(f"Completed {'independent' if independent else 'validation'} {original} seed {seed}.", flush=True)
    return (pd.DataFrame(metrics), pd.DataFrame(physiology), pd.DataFrame(application),
            {"eligible_meals": len(episodes.records), "scored_meals_by_seed": scored_meals,
             "rk4_parity_max_mg_dl": parity})


def validation_parity(metrics):
    previous = pd.read_csv(phase9.RESULTS / "forecast_by_seed.csv")
    keys = ["experiment", "seed", "scope", "horizon_min"]
    measures = ["n", "mae", "threshold_accuracy", "low_recall", "high_recall"]
    actual, frozen = (frame[frame.experiment.isin(VARIANTS) & frame.scenario.eq(SCENARIOS[0])
                             & frame.patient_id.eq("all")].set_index(keys)[measures].sort_index()
                      for frame in (metrics, previous))
    pd.testing.assert_frame_equal(actual, frozen, check_dtype=False, atol=1e-7, rtol=1e-6)


def run(archive):
    from phase10_reporting import save_aggregates

    if MARKER.exists():
        raise ValueError("This workspace already opened the frozen independent evaluation")
    lock = verify_protocol(archive)
    reference, config, provenance = phase9.benchmark()
    rule = phase9.read_lock(provenance)["rules"]["G2"]
    if rule["rule_id"] != lock["g2_rule_id"] or config["g0"] != lock["g0"]:
        raise ValueError("G0 or G2 does not match the committed protocol")
    final, strict_error = verify_research_assets()
    configure_torch(reference.original)
    prep = read_json(phase7.CONFIG)
    data = load_research_data()
    validation, validation_audit = phase55.load_validation(reference, data)
    validation_meals = meal_episodes(data.frame[data.frame.split.eq("validation")], "validation", prep)
    val, _, _, val_audit = evaluate(data, validation, validation_meals, reference, config, rule, prep, independent=False)
    validation_parity(val)

    started = datetime.now(timezone.utc).isoformat()
    WORK.mkdir(parents=True, exist_ok=True)
    with MARKER.open("x") as marker:
        json.dump({"protocol_sha256": sha256(PROTOCOL), "started_utc": started}, marker)
    raw = pd.read_csv(archive, usecols=[*ARCHIVE_COLUMNS, *OBSERVATION_FLAGS], dtype={"source_subject_id": str})
    frame, cohort = observed_segments(raw, lock["clinical_sources"])
    del raw
    stride = reference.original["window_stride_steps"]
    windows = build_windows(frame, INDEPENDENT_SPLIT, stride=stride, segment_column="segment")
    audit = audit_origins(frame, windows, stride)
    episodes = meal_episodes(frame, INDEPENDENT_SPLIT, prep, allow_independent=True, segment_column="segment")
    data = ResearchData(final, frame, data.compatibility)
    metrics, physiology, application, evaluation = evaluate(data, windows, episodes, reference, config, rule,
                                                            prep, independent=True)
    cohort_rows = windows.records.groupby(["dataset", "patient_id"]).size().rename("forecast_windows")
    meals = episodes.records.groupby(["dataset", "patient_id"]).size().rename("eligible_meals")
    cohort = cohort.join(cohort_rows, on=["dataset", "patient_id"]).join(meals, on=["dataset", "patient_id"])
    cohort[["forecast_windows", "eligible_meals"]] = cohort[["forecast_windows", "eligible_meals"]].fillna(0).astype(int)
    RESULTS.mkdir(exist_ok=True)
    # Stage derived rows before formatting so reporting recovery never opens the clinical archive.
    for name, frame in {"metrics": metrics, "physiology": physiology, "application": application,
                        "validation": val, "cohort": cohort}.items():
        frame.to_csv(WORK / f"{name}.csv", index=False)
    write_json(RESULTS / "provenance.json", {
        "protocol_sha256": sha256(PROTOCOL), "started_utc": started, "validation": {**validation_audit, **val_audit},
        "independent": {**audit, **evaluation}, "frozen_g2": rule, "frozen_g0": config["g0"],
        "original_production_verifier": strict_error, "canonical_data_mismatch": data.compatibility,
        "reserved_testing_rows_loaded": False, "external_archive_sha256": lock["clinical_archive_sha256"],
    })
    save_aggregates()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--archive", type=Path)
    action.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.archive:
        run(args.archive)
    else:
        from phase10_reporting import save_aggregates
        save_aggregates()


if __name__ == "__main__":
    main()
