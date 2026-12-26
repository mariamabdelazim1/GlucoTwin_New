"""Evaluate locked GRU variants and the frozen C4/P15-G5 and S3 interventions."""
from __future__ import annotations

from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import phase7_reporting as phase7_report
import run_phase6 as phase6
import run_phase7 as phase7
import run_phase10 as phase10
import run_phase11 as phase11
import run_phase19_2 as phase192
import run_phase19_3 as phase193
import train_phase19_4 as phase194
from carb_calibration import TG
from common import AUTHORIZED_DATASET_SHA, EXPECTED_DATASET_SHA, HORIZON_INDEX, build_model, optimize, read_json, sha256, write_json
from constrained_state_filter import filter_batch
from event_uncertainty import cohorts
from parameter_features import ParameterFactory
from phase2_reporting import aggregate_across_seeds
from phase6_reporting import curve_metric_rows
from residual_correction import apply_correction
from run_phase3 import SCENARIOS, SEEDS
from timing_metric_rows import meal_peak_rows, meal_windows, peaks, trajectory_rows
from timing_state_diagnostics import forecast_batch, glucose_from_trace, replay_batch

RESULTS = phase194.RESULTS
A0, G5, C4 = phase193.A0, phase193.G5, phase193.C4
REFERENCES = (A0, G5, C4, "S3")


def personalize(theta, original, c4):
    """Transfer the frozen origin-specific multiplier, keeping six new parameters intact."""
    adjusted = theta.astype(np.float64, copy=True)
    multiplier = c4[:, TG].astype(np.float64) / original[:, TG]
    adjusted[:, TG] = np.clip(adjusted[:, TG] * multiplier, optimize.LOWER[TG], optimize.UPPER[TG])
    return adjusted


def load_model(prepared, name, seed, identity):
    path = phase194.checkpoint_path("full", name, seed)
    if sha256(path) != identity["sha256"]:
        raise ValueError(f"Changed locked checkpoint {name} {seed}")
    artifact = torch.load(path, map_location="cpu", weights_only=True)
    sig = identity["factory"]
    if artifact["training_protocol"]["model_factory"] != sig:
        raise ValueError(f"Changed training provenance for {name} {seed}")
    factory = ParameterFactory(sig["recipe"], sig["normalization"], {})
    model = factory(prepared.data.final)
    model.load_state_dict(artifact["state_dict"], strict=True)
    return model


def clock_ms(fn, windows):
    start = perf_counter()
    result = fn()
    return result, (perf_counter() - start) * 1000. / windows


def trace_forecast(states, theta, prepared, mode, correction):
    forecast_batch(states[:1], prepared.futures[mode][:1], theta[:1])
    trace, time = clock_ms(lambda: forecast_batch(states, prepared.futures[mode], theta), len(theta))
    if not np.isfinite(trace).all():
        raise ValueError("Nonfinite physiological forecast state")
    invalid_hidden = (trace[:, :, 1:] < 0.).any(axis=2).sum(axis=1)
    invalid_hidden += (states[:, 1:] < 0.).any(axis=1)
    prediction = glucose_from_trace(trace)
    negative = (trace[:, :, 7] > 1.).sum(axis=1)
    if correction is not None:
        prediction = apply_correction(prediction, correction)
    return prediction, negative, invalid_hidden, time


def parameter_distribution(name, seed, stage, theta, cohorts_by_name):
    low, high = np.log(optimize.LOWER), np.log(optimize.UPPER)
    position = (np.log(theta) - low) / (high - low)
    for scope, indices in cohorts_by_name.items():
        if not len(indices):
            continue
        bounded = position[indices]
        values = theta[indices]
        for i, parameter in enumerate(optimize.PARAM_NAMES):
            sample = values[:, i]
            p05, p50, p95 = np.quantile(sample, [.05, .50, .95])
            yield {"experiment": name, "seed": seed, "stage": stage, "cohort": scope, "parameter": parameter,
                   "n": len(sample), "mean": sample.mean(), "sd": sample.std(), "p05": p05, "median": p50, "p95": p95,
                   "min": sample.min(), "max": sample.max(), "lower": optimize.LOWER[i], "upper": optimize.UPPER[i],
                   "near_lower_rate": (bounded[:, i] <= .05).mean(), "near_upper_rate": (bounded[:, i] >= .95).mean()}


class Results:
    def __init__(self, prepared):
        self.prepared = prepared
        self.records = prepared.records
        self.patients = self.records.groupby("patient_id").indices
        self.target = prepared.target
        self.known = prepared.futures[SCENARIOS[0]]
        self.settings = prepared.reference.phase3["evaluation"]
        masks = cohorts(self.records, self.target, self.known, 60, HORIZON_INDEX[60], self.settings)
        self.parameter_cohorts = {"all": np.arange(len(self.records)), **self.patients}
        for name in ("rapid_future_rise", "rapid_future_fall", "normal_to_high", "normal_to_low"):
            self.parameter_cohorts[name] = np.flatnonzero(masks[name])
        start, self.peak_windows = meal_windows(prepared.history, self.known)
        self.peak_start = start[self.peak_windows]
        self.observed_peak, _, self.observed_censor = peaks(self.target[self.peak_windows], self.peak_start)
        self.peak_refs = {}
        self.metrics, self.conditions, self.peaks, self.paired_peaks, self.validity, self.params, self.runtime = (
            [] for _ in range(7)
        )

    def add(self, name, seed, stage, mode, forecast, negative, times, invalid_hidden=None, filter_fallbacks=None):
        self.metrics.extend({**row, "stage": stage}
                            for row in curve_metric_rows(name, seed, mode, forecast, self.target, self.records))
        self.conditions.extend({**row, "seed": seed, "stage": stage} for row in
                               trajectory_rows(name, mode, forecast, self.target, self.known, self.records, self.settings))
        self.peaks.extend({**row, "scenario": mode, "seed": seed, "stage": stage} for row in
                          meal_peak_rows(name, forecast, self.target, self.known, self.prepared.history))
        self.pair_peaks(name, seed, stage, mode, forecast)
        for row in phase7.validity_rows(name, seed, mode, forecast, negative, self.patients):
            ix = self.patients.get(row["patient_id"], slice(None))
            states = None if invalid_hidden is None else invalid_hidden[ix]
            self.validity.append({**row, "stage": stage,
                                  "negative_hidden_state_windows": None if states is None else int((states > 0).sum()),
                                  "negative_hidden_state_boundaries": None if states is None else int(states.sum())})
        if times:
            self.runtime.append({"experiment": name, "seed": seed, "stage": stage, "scenario": mode,
                                 "encoder_ms": times[0], "replay_ms": times[1], "rollout_ms": times[2],
                                 "total_core_ms": sum(times), "filter_fallback_windows": filter_fallbacks})

    def pair_peaks(self, name, seed, stage, mode, forecast):
        timing, height, censor = peaks(forecast[self.peak_windows], self.peak_start)
        if name in (C4, "P0"):
            self.peak_refs[(name, seed, stage, mode)] = timing, height, censor
        if not name.startswith("P") or name == G5:
            return
        _, target_height, _ = peaks(self.target[self.peak_windows], self.peak_start)
        for reference, ref_seed in ((C4, 42), ("P0", seed)):
            ref_timing, ref_height, ref_censor = self.peak_refs[(reference, ref_seed, stage, mode)]
            common = ~(censor | ref_censor | self.observed_censor)
            actual = self.observed_peak[common]
            delay = 5. * (timing[common] - actual)
            ref_delay = 5. * (ref_timing[common] - actual)
            self.paired_peaks.append({
                "experiment": name, "reference": reference, "seed": seed, "stage": stage, "scenario": mode,
                "common_interior_n": int(common.sum()),
                "median_delay_minutes": np.median(delay), "reference_median_delay_minutes": np.median(ref_delay),
                "delta_absolute_delay_minutes": np.mean(np.abs(delay) - np.abs(ref_delay)),
                "delta_peak_mae_mg_dl": np.mean(np.abs(height[common] - target_height[common])
                                               - np.abs(ref_height[common] - target_height[common])),
            })

    def parameter(self, name, seed, stage, theta):
        self.params.extend(parameter_distribution(name, seed, stage, theta, self.parameter_cohorts))


def verify_references(metrics):
    subset = metrics[metrics.experiment.isin(REFERENCES)].copy()
    alias = subset.stage.eq("raw") & subset.experiment.isin((C4, "S3"))
    subset.loc[alias, "experiment"] += "-raw"
    archived = pd.read_csv(phase193.RESULTS / "validation_metrics.csv")
    key = ["experiment", "patient_id", "scenario", "scope", "horizon_min"]
    columns = ["n", *phase192.MEASURES]
    pd.testing.assert_frame_equal(subset.set_index(key)[columns].sort_index(),
                                  archived[archived.experiment.isin(subset.experiment)].set_index(key)[columns].sort_index(),
                                  atol=1e-7, rtol=1e-6, check_dtype=False)


def archive_refs(prepared, report, phase193_plan, s3_rule, histories):
    ix = np.arange(len(histories))
    states, _, _, elapsed = phase193.estimate(prepared, s3_rule, phase193_plan, ix)
    forecasts, _, s3_negative, timing = phase193.predict(prepared, states, ix, report=True)
    model = build_model(prepared.data.final)
    phase194.parameters(model, histories[:1])
    _, encoder_ms = clock_ms(lambda: phase194.parameters(model, histories), len(histories))
    raw_states, raw_replay_ms = clock_ms(lambda: replay_batch(prepared.replay, prepared.theta[A0]), len(histories))
    for mode, (s3_raw, s3_corrected) in forecasts.items():
        _, a0_ms = clock_ms(lambda: forecast_batch(raw_states[0], prepared.futures[mode], prepared.theta[A0]), len(histories))
        _, c4_ms = clock_ms(lambda: forecast_batch(prepared.anchor, prepared.futures[mode], prepared.c4_theta), len(histories))
        same_egp = prepared.negative[phase192.G2][mode]
        a0_timing = (encoder_ms, raw_replay_ms, a0_ms)
        c4_timing = (encoder_ms, prepared.replay_ms, c4_ms)
        s3_timing = (encoder_ms, elapsed, timing[mode])
        report.add(A0, 42, "raw", mode, prepared.refs[A0][mode], prepared.negative[A0][mode], a0_timing)
        report.add(G5, 42, "pipeline", mode, prepared.refs[G5][mode], same_egp, a0_timing)
        report.add(C4, 42, "raw", mode, prepared.refs["C4-raw"][mode], same_egp, c4_timing)
        report.add(C4, 42, "pipeline", mode, prepared.refs[C4][mode], same_egp, c4_timing)
        report.add("S3", 42, "raw", mode, s3_raw, s3_negative[mode], s3_timing)
        report.add("S3", 42, "pipeline", mode, s3_corrected, s3_negative[mode], s3_timing)
    for name, stage, theta in (
        (A0, "raw", prepared.theta[A0]), (G5, "pipeline", prepared.theta[phase192.G2]),
        (C4, "raw", prepared.c4_theta), (C4, "pipeline", prepared.c4_theta),
        ("S3", "raw", prepared.c4_theta), ("S3", "pipeline", prepared.c4_theta),
    ):
        report.parameter(name, 42, stage, theta)


def apply_s3(replay, theta, anchor, plan, rule):
    active = np.array(rule["states"], dtype=np.int64)
    cfg = plan["filter"]
    arguments = (active, False, rule["initial_sd"], rule["process_sd"], rule["observation_sd"],
                 cfg["stride"], rule["relative_cap"], cfg["innovation_clip_sd"], 0.)
    filter_batch(replay[:1], theta[:1], *arguments)
    (filtered, _, detail), elapsed = clock_ms(lambda: filter_batch(replay, theta, *arguments), len(theta))
    valid = (detail[:, 6] == 0.) & (detail[:, 14] > 0.) & np.isfinite(filtered).all(axis=1)
    fixed = np.setdiff1d(np.arange(anchor.shape[1]), active)
    np.testing.assert_allclose(filtered[valid][:, fixed], anchor[valid][:, fixed], rtol=0., atol=1e-9)
    np.testing.assert_allclose(glucose_from_trace(filtered[valid]), replay[valid, -1, 0], rtol=0., atol=1e-9)
    # The frozen reference used feasible replay throughout. New encoders can
    # extrapolate beyond that domain. Keep the unchanged forecast for those cases.
    return np.where(valid[:, None], filtered, anchor), elapsed, int((~valid).sum())


def run_candidate(prepared, report, name, seed, model, histories, phase193_plan, s3_rule, *, ekf):
    phase194.parameters(model, histories[:1])
    raw_theta, encoder_ms = clock_ms(lambda: phase194.parameters(model, histories), len(histories))
    corrected_theta = personalize(raw_theta, prepared.theta[A0], prepared.c4_theta)
    np.testing.assert_array_equal(np.delete(raw_theta, TG, axis=1), np.delete(corrected_theta, TG, axis=1))
    n = len(histories)
    for stage, theta in (("raw", raw_theta), ("pipeline", corrected_theta)):
        report.parameter(name, seed, stage, theta)
        replay_batch(prepared.replay[:1], theta[:1])
        result, replay_ms = clock_ms(lambda: replay_batch(prepared.replay, theta), n)
        states, _ = result
        np.testing.assert_allclose(glucose_from_trace(states), prepared.history[:, -1, 0], atol=1e-9, rtol=0.)
        correction = None if stage == "raw" else prepared.correction
        for mode in SCENARIOS:
            forecast, negative, invalid_hidden, forecast_ms = trace_forecast(states, theta, prepared, mode, correction)
            report.add(name, seed, stage, mode, forecast, negative, (encoder_ms, replay_ms, forecast_ms), invalid_hidden)
        if stage == "pipeline" and ekf:
            filtered, filtered_ms, fallbacks = apply_s3(prepared.replay, theta, states, phase193_plan, s3_rule)
            for mode in SCENARIOS:
                forecast, negative, invalid_hidden, forecast_ms = trace_forecast(filtered, theta, prepared, mode, correction)
                report.add(f"{name}+S3", seed, "pipeline", mode, forecast, negative, (encoder_ms, filtered_ms, forecast_ms), invalid_hidden, fallbacks)
            report.parameter(f"{name}+S3", seed, "pipeline", theta)


def metric_changes(metrics, winner, physiology):
    metrics = metrics[metrics.patient_id.eq("all")]
    rates = physiology[physiology.patient_id.eq("all")].set_index(["experiment","seed","scenario","stage"])
    rows, strict = [], []
    for stage in ("raw", "pipeline"):
        for seed in SEEDS:
            for mode in SCENARIOS:
                use = metrics[metrics.stage.eq(stage) & metrics.scenario.eq(mode)]
                trained = use[use.seed.eq(seed) & ~use.experiment.isin(REFERENCES)]
                reference = use[use.experiment.isin(REFERENCES)]
                for name, frame in trained.groupby("experiment"):
                    pairings = ["P0", C4, "S3"]
                    if name.endswith("+S3"):
                        pairings.append(winner)
                    for ref in pairings:
                        if name == ref:
                            continue
                        baseline = trained if ref in ("P0", winner) else reference
                        old = baseline[baseline.experiment.eq(ref)].set_index(["scope","horizon_min"])
                        history = {}
                        for row in frame.itertuples(index=False):
                            base = old.loc[(row.scope, row.horizon_min)]
                            errors = phase192.deltas(row._asdict(), base)
                            rows.append({"experiment": name, "reference": ref, "seed": seed, "stage": stage,
                                         "scenario": mode, "scope": row.scope, "horizon_min": row.horizon_min, **errors})
                            if row.scope == "endpoint":
                                history[row.horizon_min] = errors
                        checks = phase194.joint_objective(history[60], history[120])
                        ref_seed = 42 if ref in REFERENCES else seed
                        ref_validity = rates.loc[(ref,ref_seed,mode,stage)]
                        candidate = rates.loc[(name,seed,mode,stage)]
                        checks.update(
                            egp_window_rate_preserved=candidate.negative_egp_window_rate <= ref_validity.negative_egp_window_rate,
                            egp_boundary_rate_preserved=candidate.negative_egp_boundary_rate <= ref_validity.negative_egp_boundary_rate,
                            positive_glucose=candidate.invalid_glucose_windows == 0,
                            nonnegative_hidden_states=candidate.negative_hidden_state_windows == 0,
                        )
                        strict.append({"experiment": name, "reference": ref, "seed": seed, "stage": stage,
                                       "scenario": mode, **checks, "objective_met": all(checks.values())})
    return pd.DataFrame(rows), pd.DataFrame(strict)


def original_guardrails(prepared, metrics, histories):
    a1 = []
    for seed in SEEDS:
        theta = phase10.a1_parameters(prepared.data.final, seed, histories)
        for mode, inputs in prepared.futures.items():
            forecasts = phase6.native_forecast(prepared.replay, inputs, theta)
            a1.extend(row for row in curve_metric_rows("A1", seed, mode, forecasts, prepared.target, prepared.records)
                      if row["patient_id"] == "all")
    a1 = pd.DataFrame(a1)
    pooled = metrics[metrics.patient_id.eq("all")]
    a0 = pooled[pooled.experiment.eq(A0)]
    results = []
    for stage in ("raw", "pipeline"):
        sample = pooled[pooled.stage.eq(stage) & ~pooled.experiment.isin(REFERENCES)]
        checks = phase7_report.acceptance(pd.concat([a0, sample], ignore_index=True),
                                          candidates=sorted(sample.experiment.unique()), a1_reference=a1)
        results.append(checks.assign(stage=stage))
    return pd.concat(results, ignore_index=True)


def summarize(prepared, report, winner, histories):
    metrics = pd.DataFrame(report.metrics)
    verify_references(metrics)
    physiology = pd.DataFrame(report.validity)
    changes, strict = metric_changes(metrics, winner, physiology)
    counts = ["low_n","normal_n","high_n","n"]
    measures = list(dict.fromkeys([*phase192.MEASURES, *counts, "bias", "balanced_mae", "balanced_threshold_accuracy"]))
    group = ["experiment", "stage", "scenario", "patient_id", "scope", "horizon_min"]
    aggregate = aggregate_across_seeds(metrics, group, measures)
    equal_patient = (metrics[~metrics.patient_id.eq("all")].groupby(["experiment","stage","scenario","seed","scope","horizon_min"])
                     [measures].mean().reset_index())
    guardrails = original_guardrails(prepared, metrics, histories)
    return {
        "validation_metrics": metrics, "validation_mean_sd": aggregate, "validation_equal_patient": equal_patient,
        "validation_changes": changes, "validation_strict": strict, "validation_guardrails": guardrails,
        "validation_cohorts": pd.DataFrame(report.conditions), "validation_peaks": pd.DataFrame(report.peaks),
        "validation_paired_peaks": pd.DataFrame(report.paired_peaks),
        "validation_physiology": physiology, "validation_parameters": pd.DataFrame(report.params),
        "validation_runtime": pd.DataFrame(report.runtime),
    }


def validate():
    plan, plan_commit = phase194.verify_plan()
    evaluation_commit = phase11.checked_commit(Path(__file__).resolve())
    lock_commit = phase11.checked_commit(phase194.LOCK)
    lock = read_json(phase194.LOCK)
    if (lock["plan_sha256"] != sha256(phase194.PLAN) or lock["p6_sha256"] != sha256(phase194.COMBINATION)
            or any(sha256(RESULTS / f"{name}.csv") != digest for name, digest in lock["evidence_sha256"].items())):
        raise ValueError("Phase 19.4 validation settings or development evidence changed")
    phase193_plan, _, cplan, prior, clock = phase193.verify()
    s3_rule = read_json(phase193.LOCK)["rules"]["S3"]
    prepared = phase193.prepare("validation", cplan, prior, clock)
    histories = torch.from_numpy(prepared.history)
    report = Results(prepared)
    archive_refs(prepared, report, phase193_plan, s3_rule, histories)
    winner = lock["development_winner"]
    for name in phase194.MODELS:
        for seed in SEEDS:
            model = load_model(prepared, name, seed, lock["models"][f"{name}/{seed}"])
            run_candidate(prepared, report, name, seed, model, histories, phase193_plan, s3_rule, ekf=name == winner)
            print(f"Validated {name}, seed {seed}, in both modes.", flush=True)
    tables = summarize(prepared, report, winner, histories)
    for name, rows in tables.items():
        rows.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(RESULTS / "validation_audit.json", {
        **prepared.data.compatibility, **prepared.identity, "development_plan_commit": plan_commit,
        "evaluation_code_commit": evaluation_commit, "validation_lock_commit": lock_commit,
        "frozen_references_reproduced": True, "testing_rows_loaded": False, "development_winner": winner,
        "checkpoint_sha256": prepared.data.final.checkpoint_sha256,
        "expected_dataset_sha256": EXPECTED_DATASET_SHA, "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
        "candidate_checkpoints": {key: info["sha256"] for key, info in lock["models"].items()},
        "parameter_personalization": "C4/A0 frozen multiplier on new tmax_g with original bounds",
        "residual_personalization": "Frozen P15-G5 corrections from original A0+G2 ledger",
    })


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        validate()
