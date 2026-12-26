"""Evaluate six frozen Phase 19 research variants on the original Padova test cohort."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import patch

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import run_phase5_5 as phase55
import run_phase6 as phase6
import run_phase7 as phase7
import run_phase10 as phase10
import run_phase10_5 as padova
import run_phase11 as phase11
import run_phase14 as phase14
import run_phase15_5 as phase155
import run_phase19_2 as phase192
import run_phase19_5 as phase195
from common import (
    AUTHORIZED_DATASET_SHA, DATASET, EXPECTED_DATASET_SHA, PREDICTIONS, REPO, ROOT,
    ResearchData, build_windows, read_json, sha256, write_json,
)
from phase6_reporting import curve_metric_rows
from run_phase3 import SCENARIOS, SEEDS
from timing_metric_rows import insulin_peak_rows, meal_peak_rows, meal_windows, peaks, trajectory_rows
from timing_state_diagnostics import forecast_batch, replay_batch

LOCK = ROOT / "phase19_6_lock.json"
PROTOCOL = ROOT / "phase19_6_protocol.md"
RESULTS = ROOT / "phase19_6"
MARKER = PREDICTIONS / "phase19_6" / "started.json"
MODELS = ("A0", "P15-G5", "C4", "S3", "I4", "I6")
BASELINES = MODELS[:2]


def verify_lock():
    commit = phase11.checked_commit(LOCK)
    lock = read_json(LOCK)
    for name, digest in lock["files"].items():
        if sha256(REPO / name) != digest:
            raise ValueError(f"Frozen Phase 19.6 input changed: {name}")
        if name.endswith((".py", "_protocol.md")):
            if padova.git("show", f"{commit}:{name}") != (REPO / name).read_bytes():
                raise ValueError(f"Code was absent from the pretesting commit: {name}")
    old, _, *_ = phase155.verify_lock()
    p19, _, s3_plan, s3_rule, cplan, prior, c4_lock = phase195.verify()
    insulin_lock = read_json(phase195.LOCK)
    if (phase11.checked_commit(phase195.LOCK) != lock["insulin_lock_commit"]
            or insulin_lock["plan_sha256"] != sha256(phase195.PLAN)):
        raise ValueError("Insulin configuration differs from Phase 19.5")
    if any(sha256(phase195.RESULTS / f"{name}.csv") != digest for name, digest in insulin_lock["evidence"].items()):
        raise ValueError("Phase 19.5 development evidence changed")
    if (old["testing"] != lock["testing"]
            or old["gate_rule"] != lock["gate"]
            or c4_lock["settings"]["C4"] != lock["c4"]
            or s3_rule != lock["s3"]
            or {name: insulin_lock["rules"][name] for name in ("I4", "I6")} != lock["insulin"]):
        raise ValueError("A frozen configuration changed")
    return lock, commit, p19, s3_plan, s3_rule, cplan, prior, c4_lock


def begin(commit):
    started = {"lock_sha256": sha256(LOCK), "lock_commit": commit}
    MARKER.parent.mkdir(parents=True, exist_ok=True)
    attempts = []
    if MARKER.exists():
        previous = read_json(MARKER)
        if any(previous[k] != v for k, v in started.items()):
            raise ValueError("A different lock already opened the Phase 19.6 testing evaluation")
        attempts = previous["attempts_utc"]
    write_json(MARKER, {**started, "attempts_utc": [*attempts, datetime.now(timezone.utc).isoformat()]})


def load_test(final, reference, lock):
    frame = pd.read_parquet(DATASET, filters=[("split", "==", "testing")])
    frame["timestamp"] = pd.to_datetime(frame.timestamp)
    testing = lock["testing"]
    frame = padova.verify_test_rows(frame, testing)
    stride = reference.original["window_stride_steps"]
    windows = build_windows(frame, "testing", stride=stride)
    identity = phase10.audit_origins(frame.assign(segment=0), windows, stride)
    identity["deployment_inputs_sha256"] = padova.verify_proxy(windows)
    for archive in (ROOT / "phase10_5" / "provenance.json", phase155.RESULTS / "testing_audit.json"):
        archived = read_json(archive)
        reference_identity = archived.get("test_windows", archived)
        if any(reference_identity[key] != value for key, value in identity.items()):
            raise ValueError(f"Test window digests differ from {archive.name}")
    counts = windows.records.groupby("patient_id").size().to_dict()
    if counts != dict.fromkeys(testing["test_patients"], testing["windows_per_patient"]):
        raise ValueError("Test patients and window counts differ from the pretesting lock")
    role_frame, role_windows = phase155.evaluation_role(frame, windows)
    data = ResearchData(final, role_frame, {"loaded_split": "testing", "testing_rows_loaded": True})
    return data, role_windows, {**identity, "patients": counts, "testing_rows": len(frame)}


def prepare_verified_test(data, windows, identity, plan, s3_plan, s3_rule, cplan, prior, c4_lock):
    """Reuse the frozen validation-only entry point with the exact verified test tensors.

    Only the data loader, window loader and expected count are adapted for the
    explicit evaluation role. No change to the frozen modeling functions or
    calibration settings. The wrappers reject all other loader requests.
    """
    if (data.compatibility.get("loaded_split") != "testing"
            or data.compatibility.get("testing_rows_loaded") is not True
            or set(data.frame.split) != {"validation"} or set(windows.records.split) != {"validation"}
            or len(windows.records) != identity["window_count"]):
        raise ValueError("The test adapter requires verified testing-only evaluation inputs")
    previous, *remaining = prior
    test_prior = ({**previous, "windows": {**previous["windows"], "validation": identity["window_count"]}}, *remaining)

    def load_role(final, split):
        if final is not data.final or split != "validation":
            raise ValueError("Unexpected data access from frozen preparation")
        return data

    def load_windows(reference, loaded):
        if reference is not prior[5] or loaded is not data:
            raise ValueError("Unexpected window access from frozen preparation")
        return windows, identity

    with patch.object(phase14, "load_split", load_role), patch.object(phase55, "load_validation", load_windows):
        prepared = phase195.prepare("validation", plan, s3_plan, s3_rule, cplan, test_prior, c4_lock)
    if prepared.data is not data or prepared.windows is not windows:
        raise ValueError("Frozen preparation did not use the verified test cohort")
    return prepared


def check_baseline_parity(metrics):
    """Match archived pooled and individual patient outcomes at every horizon."""
    archived = pd.concat([pd.read_csv(phase155.RESULTS / f"{key}_metrics.csv")
                          for key in ("pooled", "per_patient")], ignore_index=True)
    keys = ["experiment", "scenario", "scope", "horizon_min", "patient_id"]
    measures = ["n", "low_n", "normal_n", "high_n", "balanced_mae", "balanced_threshold_accuracy", *phase192.MEASURES]
    now, old = (rows[rows.experiment.isin(BASELINES)].set_index(keys)[measures].sort_index()
                for rows in (metrics, archived))
    pd.testing.assert_frame_equal(now, old, check_dtype=False, rtol=1e-6, atol=1e-7)
    return (now - old).abs().groupby(level=keys[:4]).max().add_suffix("_max_abs_delta").reset_index()


class Evaluation:
    def __init__(self, prepared):
        self.prepared = prepared
        self.records = prepared.records
        self.patients = self.records.groupby("patient_id").indices
        self.known = prepared.futures[SCENARIOS[0]]
        self.target = prepared.target
        self.settings = prepared.reference.phase3["evaluation"]
        self.start, self.meals = meal_windows(prepared.history, self.known)
        self.true_peak, self.true_height, self.true_censored = peaks(self.target[self.meals], self.start[self.meals])
        self.metrics, self.physiology, self.cohorts, self.peaks, self.paired_peaks, self.insulin_timing, self.parameters = (
            [] for _ in range(7)
        )

    def record(self, name, mode, prediction, trace, theta, negative, invalid):
        self.metrics.extend(curve_metric_rows(name, 42, mode, prediction, self.target, self.records))
        self.cohorts.extend(trajectory_rows(name, mode, prediction, self.target, self.known, self.records, self.settings))
        self.peaks.extend({**row, "scenario": mode} for row in
                          meal_peak_rows(name, prediction, self.target, self.known, self.prepared.history))
        self.insulin_timing.extend({**row, "scenario": mode} for row in
                                   insulin_peak_rows(name, trace, theta, self.known, self.prepared.history))
        for row in phase7.validity_rows(name, 42, mode, prediction, negative, self.patients):
            ix = self.patients.get(row["patient_id"], slice(None))
            self.physiology.append({**row, "invalid_hidden_state_windows": int(invalid[ix].sum())})
        candidate_timing, candidate_peak, censored = peaks(prediction[self.meals], self.start[self.meals])
        for ref in BASELINES:
            reference = self.prepared.refs[ref][mode][self.meals]
            timing, height, ref_censored = peaks(reference, self.start[self.meals])
            common = ~(censored | ref_censored | self.true_censored)
            if common.any():
                error = (candidate_timing[common] - self.true_peak[common]) * 5.
                base = (timing[common] - self.true_peak[common]) * 5.
                self.paired_peaks.append({
                    "experiment": name, "reference": ref, "scenario": mode, "common_interior_n": int(common.sum()),
                    "median_delay_minutes": np.median(error), "reference_median_delay_minutes": np.median(base),
                    "delta_absolute_delay_minutes": np.mean(np.abs(error) - np.abs(base)),
                    "delta_peak_mae": np.mean(np.abs(candidate_peak[common] - self.true_height[common])
                                              - np.abs(height[common] - self.true_height[common])),
                })

    def references(self):
        p = self.prepared
        for name in MODELS[:4]:
            theta = p.theta["A0"] if name == "A0" else p.theta[phase192.G2] if name == "P15-G5" else p.c4_theta
            states = p.s3_states if name == "S3" else replay_batch(p.replay, theta)[0]
            self.parameters.extend(phase195.parameter_rows(name, theta, p.c4_theta, np.zeros(len(theta), bool), self.patients))
            for mode in SCENARIOS:
                trace = forecast_batch(states, p.futures[mode], theta)
                negative = (trace[:, :, 7] > 1.).sum(axis=1)
                invalid = (states[:, 1:] < 0.).any(axis=1) | (trace[:, :, 1:] < 0.).any(axis=(1, 2))
                self.record(name, mode, p.refs[name][mode], trace, theta, negative, invalid)


def paired_changes(metrics, references):
    changes = []
    keys = ["scenario", "patient_id", "scope", "horizon_min"]
    for group, rows in metrics.groupby(keys):
        models = rows.set_index("experiment")
        for ref in references:
            anchor = models.loc[ref]
            for name, row in models.iterrows():
                changes.append({**dict(zip(keys, group, strict=True)), "experiment": name, "reference": ref,
                                **phase192.deltas(row, anchor)})
    return pd.DataFrame(changes)


def strict_checks(changes, physiology):
    results = []
    rows = changes.query("patient_id=='all' and scope=='endpoint'")
    validity = physiology.query("patient_id=='all'").set_index(["experiment", "scenario"])
    for (name, ref, mode), endpoints in rows.groupby(["experiment", "reference", "scenario"]):
        if name == ref:
            continue
        horizons = endpoints.set_index("horizon_min")
        tests = phase192.strict_objective(horizons.loc[60], horizons.loc[120])
        tests["low60_improved"] = horizons.at[60, "delta_low_threshold_accuracy"] > 0.
        tests["egp_preserved"] = validity.loc[(name, mode), "negative_egp_window_rate"] <= validity.loc[(ref, mode), "negative_egp_window_rate"]
        tests["physiologically_finite"] = (validity.loc[(name, mode), "invalid_glucose_windows"] == 0
                                          and validity.loc[(name, mode), "invalid_hidden_state_windows"] == 0)
        results.append({"experiment": name, "reference": ref, "scenario": mode, **tests, "objective_met": all(tests.values())})
    return pd.DataFrame(results)


def validation_comparison(metrics, changes):
    validation = pd.read_csv(phase195.RESULTS / "validation_metrics.csv")
    validation = validation[validation.experiment.isin(MODELS) & validation.patient_id.eq("all")]
    test = metrics[metrics.patient_id.eq("all")]
    keys = ["experiment", "scenario", "scope", "horizon_min"]
    measures = ["n", *phase192.MEASURES]
    joined = validation.set_index(keys)[measures].join(test.set_index(keys)[measures], lsuffix="_validation", rsuffix="_testing",
                                                       validate="one_to_one")
    transfer = paired_changes(validation, BASELINES).merge(changes.query("patient_id=='all'"),
        on=[*keys, "reference", "patient_id"], suffixes=("_validation", "_testing"), validate="one_to_one")
    return joined.reset_index(), transfer


def evaluate():
    lock, commit, plan, s3_plan, s3_rule, cplan, prior, c4_lock = verify_lock()
    begin(commit)
    final, reference = prior[4:6]
    data, windows, identity = load_test(final, reference, lock)
    prepared = prepare_verified_test(data, windows, identity, plan, s3_plan, s3_rule, cplan, prior, c4_lock)
    report = Evaluation(prepared)
    report.references()
    parity = check_baseline_parity(pd.DataFrame(report.metrics))
    print(f"Reproduced A0 and P15-G5 on {len(windows.records):,} matched testing windows.", flush=True)
    selected = lock["insulin"]
    used = {r["id"]: r for rule in selected.values() for r in rule}
    shifts = phase195.prepare_rules(prepared, {**plan, "rules": list(used.values())})
    activity = []
    for name, rules in selected.items():
        outputs, theta, active, fallbacks = phase195.candidate_prediction(
            prepared, rules, shifts, s3_plan, s3_rule, ekf=name == "I6", traces=True,
        )
        report.parameters.extend(phase195.parameter_rows(name, theta, prepared.c4_theta, active, report.patients))
        activity.append({"experiment": name, "windows": len(active), "corrected_windows": int(active.sum()), "ekf_fallbacks": fallbacks})
        for mode, result in outputs.items():
            report.record(name, mode, result.corrected, result.trace, theta, result.negative, result.invalid)
    metrics = pd.DataFrame(report.metrics)
    if set(metrics.experiment) != set(MODELS):
        raise ValueError("Testing variants differ from the six frozen models")
    physiology = pd.DataFrame(report.physiology)
    pooled = metrics[metrics.patient_id.eq("all")]
    a1 = []
    for seed in SEEDS:
        theta = phase10.a1_parameters(final, seed, torch.from_numpy(prepared.history))
        for mode, controls in prepared.futures.items():
            prediction = phase6.native_forecast(prepared.replay, controls, theta)
            a1.extend(row for row in curve_metric_rows("A1", seed, mode, prediction, prepared.target, prepared.records)
                      if row["patient_id"] == "all")
    changes = paired_changes(metrics, BASELINES)
    comparison, transfer = validation_comparison(metrics, changes)
    equal = (metrics[~metrics.patient_id.eq("all")].groupby(["experiment","scenario","scope","horizon_min"])
             [list(phase192.MEASURES)].mean().reset_index())
    strict_original = pd.concat([
        phase11.objective_checks(pooled).assign(reference="A0"),
        phase11.objective_checks(pooled[pooled.experiment.ne("A0")].replace({"experiment": {"P15-G5": "A0"}}))
        .assign(reference="P15-G5"),
    ], ignore_index=True)
    tables = {
        "testing_metrics": metrics, "testing_equal_patient": equal, "testing_cohorts": pd.DataFrame(report.cohorts),
        "testing_peaks": pd.DataFrame(report.peaks), "testing_paired_peaks": pd.DataFrame(report.paired_peaks),
        "testing_insulin_timing": pd.DataFrame(report.insulin_timing), "testing_parameters": pd.DataFrame(report.parameters),
        "testing_physiology": physiology, "testing_changes": changes, "validation_vs_testing": comparison,
        "validation_transfer": transfer, "testing_eligibility": prepared.eligibility, "testing_activity": pd.DataFrame(activity),
        "testing_guardrails": phase11.guarded_acceptance(pooled, pd.DataFrame(a1)),
        "testing_strict_60m": strict_original, "testing_strict_extended": strict_checks(changes, physiology),
        "baseline_reproduction": parity,
    }
    RESULTS.mkdir(exist_ok=True)
    for name, rows in tables.items():
        rows.assign(split="testing").to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(RESULTS / "testing_audit.json", {
        **identity, "testing_rows_loaded": True, "exploratory_retest": True, "protocol_commit": commit,
        "lock_sha256": sha256(LOCK), "checkpoint_sha256": final.checkpoint_sha256,
        "expected_dataset_sha256": EXPECTED_DATASET_SHA, "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
        "archived_baselines_reproduced": True, "evaluation_role": "testing-only adapted to the frozen ledger validation role",
        "historical_insulin": prepared.insulin_summary, "historical_gastric_meals": prepared.historical_meals,
        "attempts_utc": read_json(MARKER)["attempts_utc"],
    })
    print("Completed all six frozen model evaluations on the matched Padova test cohort.", flush=True)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        evaluate()
