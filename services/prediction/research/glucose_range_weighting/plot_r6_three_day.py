"""Reproduce the adolescent#008 January 2–5 frozen R6 comparison.

Run from this research directory with the existing Padova/checkpoint environment.
The free run passes no post-origin CGM to the model or the state solver.
The rolling path uses a five-minute origin cadence and scores +60-minute targets.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import evaluate_phase19_4 as e194
import evaluate_phase21 as e21
import rapid_trend_correction as rapid
import run_phase11 as phase11
import run_phase14 as phase14
import run_phase15_5 as phase155
import run_phase19_3 as phase193
import run_phase24 as phase24
import train_phase19_4 as t194
from adaptive_selection import historical_indicators
from carb_calibration import TG
from common import (
    AUTHORIZED_DATASET_SHA, DATASET, EXPECTED_DATASET_SHA, FEATURES, FIGURES,
    ResearchData, build_model, build_windows, deployment_inputs, optimize,
    read_json, sha256, write_json,
)
from phase22_forecasts import verify_sources
from residual_correction import apply_correction
from run_phase3 import SCENARIOS
from timing_state_diagnostics import forecast_batch, glucose_from_trace, replay_batch, state_forecast

PATIENT = "adolescent#008"
SEED = 42
START = pd.Timestamp("2027-01-02 00:00")
END = pd.Timestamp("2027-01-05 00:00")
STEPS = 864
OUT = FIGURES / "r6_adolescent008"


def verify_and_load(seed=SEED):
    frozen, phase21_lock, identity = verify_sources()
    phase24.verify_plan()
    r6_commit = phase11.checked_commit(phase24.LOCK)
    lock = read_json(phase24.LOCK)
    if (lock["plan_sha256"] != sha256(phase24.PLAN) or any(
            sha256(phase24.RESULTS / f"{name}.csv") != digest
            for name, digest in lock["evidence"].items())):
        raise ValueError("Frozen R6 evidence changed")
    phase19_lock, _, _, _, prior, _ = frozen
    final = prior[4]
    if PATIENT not in phase19_lock["testing"]["test_patients"]:
        raise ValueError("Patient is outside the original Padova testing cohort")
    # The complete +120 minute trajectory at the final rolling origin ends
    # one hour after END; these extra rows are needed by the frozen pipeline.
    frame = pd.read_parquet(DATASET, filters=[("split", "==", "testing"),
        ("patient_id", "==", PATIENT), ("timestamp", "<=", END + pd.Timedelta(hours=1))])
    frame = frame.sort_values("timestamp").reset_index(drop=True)
    frame["timestamp"] = pd.to_datetime(frame.timestamp)
    expected = pd.date_range(START - pd.Timedelta(hours=24), END + pd.Timedelta(hours=1), freq="5min")
    np.testing.assert_array_equal(frame.timestamp.to_numpy(), expected.to_numpy())
    assert set(frame.dataset) == {"PadovaBaseline"} and set(frame.patient_id) == {PATIENT}
    assert frame.source_minute_count.eq(5).all()
    assert (pd.to_datetime(frame.cgm_measurement_timestamp) <= frame.timestamp).all()
    values = frame[FEATURES].to_numpy(np.float32, copy=True)
    assert np.isfinite(values).all() and (values[:, 0] > 0).all() and (values[:, 1:] >= 0).all()
    model = e21.load_model(SimpleNamespace(data=SimpleNamespace(final=final)), "F5", seed,
                           phase21_lock["checkpoints"][f"F5/{seed}"])
    audit = {**identity, "r6_lock_commit": r6_commit, "r6_lock_sha256": sha256(phase24.LOCK),
             "r6_rule": lock["rules"]["P24-R6"], "dataset_sha256": sha256(DATASET),
             "expected_checkpoint_dataset_sha256": EXPECTED_DATASET_SHA,
             "research_only_hash_override": AUTHORIZED_DATASET_SHA,
             "a0_checkpoint_sha256": final.checkpoint_sha256}
    return frame, values, model, final, frozen, audit


def free_run(model, history, controls, s3_plan, s3_rule, rule):
    """One F5 GRU call, one S3 replay, then 864 open-loop physiological steps."""
    assert history.shape == (289, 4) and controls.shape == (STEPS, 3)
    calls = []
    handle = model.register_forward_hook(lambda *args: calls.append(1))
    try:
        theta = t194.parameters(model, torch.from_numpy(history[None]))
    finally:
        handle.remove()
    assert len(calls) == 1
    # The dataset starts exactly 24h before START. No previous forecast or
    # completed meal with its own 24h history exists at START. Thus frozen
    # G2/C4 have identity timing multipliers and P15-G5 has a zero offset.
    theta = theta.astype(np.float64)
    replay = history[None, -73:]
    anchor = replay_batch(replay, theta)[0]
    states, _, fallbacks = e194.apply_s3(replay, theta, anchor, s3_plan, s3_rule)
    assert fallbacks == 0
    trace = state_forecast(states[0], controls, theta[0])
    assert np.isfinite(trace).all() and (trace[:, 1:] >= 0.).all()
    physical = glucose_from_trace(trace)
    assert (physical > 0).all()
    # The frozen R6 gate uses an origin-causal 120-minute proxy. Apply the
    # learned correction only to the first designed horizon; its envelope is
    # zero at +120. The continuous simulator state never receives the offset.
    proxy_controls = deployment_inputs(torch.from_numpy(controls[None, :24].copy())).numpy()
    proxy = glucose_from_trace(forecast_batch(states, proxy_controls, theta))
    origin = history[None, -1, 0]
    basis = rapid.signals(historical_indicators(history[None]), origin, proxy)
    prediction = physical.copy()
    prediction[:24] = rapid.apply_rule(rule, basis, physical[None, :24], origin)[0]
    assert prediction[23] == physical[23]
    np.testing.assert_array_equal(prediction[24:], physical[24:])
    return prediction, theta, {"gru_forward_calls": len(calls), "s3_fallbacks": fallbacks,
        "negative_egp_steps": int((trace[:, 7] > 1.).sum()),
        "first_120m_max_abs_r6_offset_mg_dl": float(np.abs(prediction - physical).max()),
        "fixed_parameters": dict(zip(optimize.PARAM_NAMES, theta[0], strict=True))}


def rolling_forecasts(frame, model, final, frozen, rule, mode=SCENARIOS[0]):
    """Use the exact frozen C4, G5, S3 and R6 operations at 5-minute origins."""
    _, s3_plan, s3_rule, cplan, prior, c4_lock = frozen
    windows = build_windows(frame, "testing", stride=1)
    role_frame, role_windows = phase155.evaluation_role(frame, windows)
    data = ResearchData(final, role_frame, {"loaded_split": "testing", "testing_rows_loaded": True})
    earlier, *rest = prior
    adapted = ({**earlier, "windows": {**earlier["windows"], "validation": len(windows.records)}}, *rest)

    def load_role(requested_final, role):
        if requested_final is not final or role != "validation":
            raise ValueError("Unexpected data request")
        return data

    def load_windows(reference, loaded):
        if reference is not prior[5] or loaded is not data:
            raise ValueError("Unexpected windows request")
        return role_windows, {"window_count": len(role_windows.records)}

    # Same explicit research-only role adapter used by Phase 20, restricted
    # here to one patient and the dates necessary for the requested figure.
    with patch.object(phase14, "load_split", load_role), patch.object(phase193.phase192.phase19.phase55,
                                                                   "load_validation", load_windows):
        prepared = phase193.prepare("validation", cplan, adapted, c4_lock)
    assert prepared.records.origin.iloc[0] == START
    # Independently verify the free-running initialization has no released
    # historical personalization or residual evidence.
    assert prepared.c4_theta[0, TG] == prepared.theta["A0"][0, TG]
    assert prepared.correction.support[0] == 0
    assert not prepared.correction.values[0].any()
    raw = t194.parameters(model, torch.from_numpy(prepared.history))
    theta = e194.personalize(raw, prepared.theta["A0"], prepared.c4_theta)
    anchor = replay_batch(prepared.replay, theta)[0]
    states, _, fallbacks = e194.apply_s3(prepared.replay, theta, anchor, s3_plan, s3_rule)
    paths = {mode: apply_correction(glucose_from_trace(forecast_batch(states, controls, theta)), prepared.correction)
             for mode, controls in prepared.futures.items()}
    origin = prepared.history[:, -1, 0]
    basis = rapid.signals(historical_indicators(prepared.history), origin, paths[SCENARIOS[1]])
    forecast = rapid.apply_rule(rule, basis, paths[mode], origin)
    return prepared, theta, forecast, fallbacks


def plot(timestamps, actual, predicted, mae, mode):
    free = mode == "free_run"
    fig, ax = plt.subplots(figsize=(18, 6.4), facecolor="white")
    fig.subplots_adjust(left=.069, right=.982, top=.825, bottom=.285)
    title = ("3-day forecast with the GRU run once" if free else "3-day rolling 60-minute forecast")
    fig.text(.069, .943, f"Patient {PATIENT} — {title}", fontsize=22, weight="bold", ha="left")
    subtitle = ("Frozen Phase 24 R6 · seed 42 · 70 kg · No observed CGM corrections after initialization"
                if free else "Frozen Phase 24 R6 · seed 42 · 70 kg · Forecast origins every five minutes · Known inputs")
    fig.text(.069, .888, subtitle, fontsize=12.5, color="#535b62")
    ax.axhspan(70, 180, color="#e5f1e7", zorder=0)
    for boundary in (70, 180):
        ax.axhline(boundary, color="#9ebaa4", lw=.8, ls=":", zorder=1)
    ax.plot(timestamps, actual, color="#2878a9", label="Actual CGM", lw=1.45, zorder=3)
    ax.plot(timestamps, predicted, color="#de8137", label="R6 predicted glucose", lw=1.65, zorder=4)
    ax.set_xlim(START, END)
    # Shared scale for direct visual comparison of the two plots.
    ax.set_ylim(0, 350)
    if max(np.nanmax(actual), np.nanmax(predicted)) > ax.get_ylim()[1]:
        raise ValueError("Glucose exceeds the shared plot scale")
    ax.set_yticks(np.arange(0, ax.get_ylim()[1] + 1, 50))
    ax.xaxis.set_major_locator(mdates.HourLocator(byhour=[0, 12]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d\n%H:%M"))
    ax.grid(axis="y", color="#e1e4e6", linewidth=.75)
    ax.set_axisbelow(True)
    ax.set_xlabel("Dataset timestamp", fontsize=12.5, labelpad=9)
    ax.set_ylabel("Glucose (mg/dL)", fontsize=12.5)
    ax.tick_params(labelsize=11)
    ax.spines[["top", "right"]].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color("#646b71")
    ax.legend(loc="lower left", fontsize=11.5, framealpha=.94, edgecolor="#d4d8db")
    label = (f"72-hour free-run MAE: {mae:.2f} mg/dL\nSeven parameters fixed for all 864 steps" if free else
             f"Rolling 60-minute MAE: {mae:.2f} mg/dL\n853 matched predictions")
    ax.text(.99, .965, label, ha="right", va="top", transform=ax.transAxes, fontsize=12,
            bbox={"boxstyle": "round,pad=0.55", "fc": "white", "ec": "#d4d8db", "alpha": .96})
    if free:
        footer = ("Initial 24-hour observed history; six-hour physiological replay with S3 EKF. Recorded future meals and insulin remain known.\n"
                  "R6 postprocessing is limited to the first 120 minutes; the physiological model then runs continuously. Shading marks 70–180 mg/dL.")
    else:
        footer = ("Each orange point is the prediction made 60 minutes earlier using the observed history available at that origin.\n"
                  "The first prediction is Jan 02 01:00 because the dataset begins Jan 01 00:00. Shading marks 70–180 mg/dL.")
    fig.text(.069, .055, footer, fontsize=11, color="#535b62", linespacing=1.45, va="bottom")
    for ext in ("png", "pdf"):
        fig.savefig(OUT / f"r6_{mode}.{ext}", dpi=300, facecolor="white")
    plt.close(fig)


def main():
    torch.set_num_threads(1)
    frame, values, model, final, frozen, audit = verify_and_load()
    _, s3_plan, s3_rule, _, _, _ = frozen
    history = values[:289].copy()
    controls = values[288:288 + STEPS, 1:].copy()
    rule = audit["r6_rule"]
    # Forward-only computation runs before scoring or rolling preparation.
    free, theta, details = free_run(model, history, controls, s3_plan, s3_rule, rule)
    actual = values[289:289 + STEPS, 0]
    free_mae = float(np.abs(free - actual).mean())
    # Independent A0 replay of the screenshot's conditions, including the
    # native six-hour state replay and all 864 post-origin scored boundaries.
    a0_theta = t194.parameters(build_model(final), torch.from_numpy(history[None]))[0]
    a0_state = replay_batch(history[None, -73:], a0_theta[None])[0][0]
    a0 = glucose_from_trace(state_forecast(a0_state, controls, a0_theta))
    a0_mae = float(np.abs(a0 - actual).mean())
    if round(a0_mae, 2) != 50.28:
        raise ValueError(f"Screenshot baseline does not reproduce: {a0_mae}")
    prepared, rolling_theta, known, fallbacks = rolling_forecasts(frame, model, final, frozen, rule)
    np.testing.assert_allclose(theta[0], rolling_theta[0], rtol=1e-5, atol=1e-7)
    np.testing.assert_allclose(free[:24], known[0], rtol=0., atol=.003)
    times = prepared.records.origin + pd.Timedelta(minutes=60)
    expected = pd.date_range(START + pd.Timedelta(hours=1), END, freq="5min")
    np.testing.assert_array_equal(times.to_numpy(), expected.to_numpy())
    indices = ((times - START) / pd.Timedelta(minutes=5)).to_numpy(dtype=int) - 1
    rolling_actual = prepared.target[:, 11]
    np.testing.assert_array_equal(rolling_actual, actual[indices])
    rolling = known[:, 11]
    rolling_mae = float(np.abs(rolling - rolling_actual).mean())
    overlap_mae = float(np.abs(free[indices] - rolling_actual).mean())
    timestamps = pd.date_range(START, END, freq="5min")
    rolling_plot = np.full(STEPS + 1, np.nan)
    rolling_plot[indices + 1] = rolling
    OUT.mkdir(parents=True, exist_ok=True)
    plot(timestamps, np.r_[history[-1, 0], actual], np.r_[history[-1, 0], free], free_mae, "free_run")
    plot(timestamps, np.r_[history[-1, 0], actual], rolling_plot, rolling_mae, "rolling_60m")
    audit.update({"patient_id": PATIENT, "split": "testing", "exploratory_retest": True,
        "start": START, "end": END, "seed": SEED, "steps": STEPS, "weight_kg": 70,
        "free_run_mae_mg_dl": free_mae, "original_a0_reproduced_mae_mg_dl": a0_mae,
        "a0_minus_r6_mae_mg_dl": a0_mae - free_mae, "rolling_mae_mg_dl": rolling_mae,
        "rolling_predictions": len(rolling), "rolling_first_target": times.iloc[0],
        "rolling_last_target": times.iloc[-1], "rolling_origin_stride_minutes": 5,
        "phase27_origin_stride_minutes": 120, "free_run_mae_on_rolling_targets_mg_dl": overlap_mae,
        "rolling_s3_fallbacks": fallbacks, "first_origin_c4_multiplier": 1.,
        "first_origin_p15_g5_offset": 0., "free_run_details": details,
        "source_actual_and_control_rows": "verified original dataset, no imputation",
        "output_files": [f"r6_{mode}.{ext}" for mode in ("free_run", "rolling_60m") for ext in ("png", "pdf")]})
    write_json(OUT / "evaluation.json", audit)
    print(f"A0 free-run {a0_mae:.5f}; R6 free-run {free_mae:.5f}; R6 rolling {rolling_mae:.5f}; "
          f"matched free-run {overlap_mae:.5f}; rolling n={len(rolling)}; {details}")


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
