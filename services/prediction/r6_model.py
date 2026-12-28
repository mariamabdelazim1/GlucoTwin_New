"""Frozen Phase 24 R6 seed 123 inference, shared by the service and offline audit.

The adapters in this module compose the archived numerical kernels. No patient
data or parameter fitting is loaded at startup. Personalization is reconstructed
from completed observations belonging to the supplied patient(s) only.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
import json
import sys

import numpy as np
import pandas as pd
import torch

from final_model_adapter import (
    FEATURES, FINAL_CHECKPOINT_SHA256, HISTORY, HORIZON, LOWER, UPPER,
    load_final_model, sha256, simulate,
)

ROOT = Path(__file__).resolve().parent
RESEARCH = ROOT / "research/glucose_range_weighting"
ASSETS = ROOT / "r6_assets"
CHECKPOINT_SHA = "2565a0fee59e6b4ded313dbbab63630fe7c47bf401b3e08744ef7476915138a9"
MODEL_VERSION = "gru-hovorka-r6-seed123-v1"
MAX_HISTORY_STEPS = 51 * 288
MANIFEST_SHA = "29c253c7c2c797f35e7fa3d080394dd9fbe1eff845e47e262601d70e249564ed"


def read(path):
    return json.loads((RESEARCH / path).read_text())


def verify_assets():
    manifest = ASSETS / "manifest.json"
    if sha256(manifest) != MANIFEST_SHA:
        raise ValueError("R6 inference manifest SHA-256 mismatch")
    for name, digest in json.loads(manifest.read_text()).items():
        path = ROOT / name
        if not path.is_file() or sha256(path) != digest:
            raise ValueError(f"Missing or changed R6 inference asset: {name}")
    lock = read("phase29/selection_lock.json")
    if (lock["seed"] != 123 or lock["f5_checkpoint_sha256"] != CHECKPOINT_SHA
            or lock["a0_checkpoint_sha256"] != FINAL_CHECKPOINT_SHA256):
        raise ValueError("R6 checkpoint selection differs from Phase 29")


verify_assets()

# These are the exact archived inference kernels. Verify their files before
# instantiating the model; the production A0 adapter retains its own checks.
sys.path.insert(0, str(RESEARCH))
from adaptive_calibration import historical_gains, origin_known_controls, rolling_evidence, rule_strength
from adaptive_selection import historical_indicators
from carb_calibration import TG, correct_gastric_time, log_grid, meal_episodes, meal_response_losses, rolling_profiles
from constrained_state_filter import filter_batch
from gated_residual import apply_gate, combine_gates, gate_feedback, low_guard, trend_gate
from meal_context import matching_profiles, meal_context
from parameter_features import FeatureEncoder
from physiology_diagnostics import simulate_batch
from rapid_trend_correction import apply_rule, signals
from residual_correction import apply_correction, component_correction
from timing_state_diagnostics import forecast_batch, glucose_from_trace, replay_batch


@dataclass
class Evidence:
    a0: np.ndarray
    g2: np.ndarray
    c4: np.ndarray
    correction: object
    r4: object
    feedback: tuple
    gastric_support: np.ndarray
    context_support: np.ndarray
    size_profiles: dict | None = None


class R6Model:
    def __init__(self, final=None):
        verify_assets()
        self.final = final or load_final_model()
        if self.final.checkpoint_sha256 != FINAL_CHECKPOINT_SHA256:
            raise ValueError("R6 requires the verified original A0 anchor")
        identity = read("phase21/validation_lock.json")["checkpoints"]["F5/123"]
        path = ASSETS / "F5_seed123_best.pt"
        if identity["sha256"] != CHECKPOINT_SHA or sha256(path) != CHECKPOINT_SHA:
            raise ValueError("Unexpected R6 checkpoint")
        artifact = torch.load(path, map_location="cpu", weights_only=True)
        factory = identity["factory"]
        if artifact["training_protocol"]["model_factory"] != factory:
            raise ValueError("Unexpected R6 training provenance")
        # FeatureEncoder expands the protected A0 architecture exactly as F5
        # training did. Load every saved parameter and scaler strictly.
        from common import build_model
        self.encoder = FeatureEncoder(build_model(self.final), factory["recipe"]["extras"], factory["normalization"])
        self.encoder.load_state_dict(artifact["state_dict"], strict=True)
        self.encoder.eval().requires_grad_(False)
        self.meal_config = read("phase7_config.json")
        self.gastric_config = read("phase9_config.json")
        self.gastric_rule = read("phase9/locked_selection.json")["rules"]["G2"]
        self.c4_plan = read("phase19_2_plan.json")
        self.c4_rule, = read("phase19_2/validation_lock.json")["settings"]["C4"]
        self.s3_plan = read("phase19_3_plan.json")
        self.s3_rule = read("phase19_3/validation_lock.json")["rules"]["S3"]
        self.residual_plan = read("phase14_plan.json")
        self.gate_plan = read("phase15_plan.json")
        self.gate_rule = read("phase15/locked_validation_selection.json")["rules"]["P15-G5"]
        self.rule = read("phase24/validation_lock.json")["rules"]["P24-R6"]
        gates = {r["rule_id"]: r for r in self.gate_plan["rules"]}
        self.low_gate, self.trend_gate = [gates[k] for k in self.gate_rule["components"]]

    @torch.inference_mode()
    def parameters(self, history, a0=False):
        model = self.final.model if a0 else self.encoder
        history = torch.from_numpy(np.ascontiguousarray(history, dtype=np.float32))
        result = torch.cat([model(batch) for batch in history.split(2048 if a0 else 1024)]).numpy()
        if not (np.isfinite(result).all() and (result >= LOWER).all() and (result <= UPPER).all()):
            raise RuntimeError("Physiological parameter bounds violated")
        return result

    @torch.inference_mode()
    def native(self, replay, future, theta):
        arrays = [torch.from_numpy(np.ascontiguousarray(x, dtype=np.float32)) for x in (replay, future, theta)]
        return torch.cat([simulate(h, u, p, 70., 5) for h, u, p in
                          zip(*(a.split(2048) for a in arrays), strict=True)]).numpy()

    def meal_profiles(self, frame, records, *, include_sizes=False):
        """Original G2 gain ledger and C4 meal-size-matched loss profiles."""
        n = len(records)
        prep = self.meal_config
        grid = log_grid(prep)
        profile_plan = self.c4_plan["profile"]
        settings = {**prep, **profile_plan["context"]}
        try:
            episodes = meal_episodes(frame, records.split.iloc[0], prep)
        except ValueError as error:
            if not str(error).startswith("No eligible meals"):
                raise
            return np.zeros(n), np.zeros(n, int), None, {}
        meal_theta = self.parameters(episodes.history, a0=True)
        # Forecast research uses announced carbohydrate amounts for the solver.
        # The application separately records actual consumption, which is the
        # existing physiological replay input. Preserve the distinction.
        if "physiology_carbs_g" in frame:
            history, future = episodes.history.copy(), episodes.future.copy()
            groups = {key: g.set_index("timestamp").physiology_carbs_g
                      for key, g in frame.groupby(["dataset", "patient_id"], sort=False)}
            for i, row in enumerate(episodes.records.itertuples(index=False)):
                carbs = groups[(row.dataset, row.patient_id)]
                history[i, :, 3] = carbs.loc[pd.date_range(row.meal_start-pd.Timedelta(days=1), row.meal_start, freq="5min")]
                future[i, :, 2] = carbs.loc[pd.date_range(row.meal_start, periods=HORIZON, freq="5min")]
            episodes = replace(episodes, history=history, future=future)
        scores, _ = meal_response_losses(episodes, meal_theta, grid)
        meal_origins = episodes.records.rename(columns={"meal_start": "origin"})
        days = self.gastric_rule["days"]
        meal_profile = rolling_profiles(meal_origins, episodes.records, scores, prep, grid)[days]
        window_profile = rolling_profiles(records, episodes.records, scores, prep, grid)[days]
        gains = historical_gains(episodes, meal_theta, meal_profile, self.gastric_config)
        gate = rolling_evidence(records, window_profile.log_factor, episodes.records,
                                meal_profile.log_factor, gains, [days])[days]
        log_shift = window_profile.log_factor * rule_strength(self.gastric_rule, gate, self.gastric_config["g0"]["strength"])
        # The C4 scoring metric fixes the observed peak timing and magnitude.
        weights = np.ones(HORIZON)
        weights[5:15] = profile_plan["early_weight"]
        target_peak = episodes.target.argmax(axis=1)
        target_value = episodes.target.max(axis=1)
        losses = np.empty_like(scores)
        for col, shift in enumerate(grid):
            trial = correct_gastric_time(meal_theta, shift, 1.)
            forecast = simulate_batch(episodes.history[:, -73:], episodes.future, trial, np.full(len(trial), 70.))[0]
            cost = np.average(np.abs(forecast - episodes.target), weights=weights, axis=1)
            cost += profile_plan["peak_height_weight"] * np.abs(forecast.max(axis=1) - target_value)
            cost += profile_plan["peak_index_weight"] * np.abs(forecast.argmax(axis=1) - target_peak)
            losses[:, col] = np.where(np.isfinite(forecast).all(axis=1) & (forecast > 0.).all(axis=1), cost, 1000.)
        context = meal_context(frame, records, settings)
        historical = meal_context(frame, meal_origins, settings)
        profiles = matching_profiles(records, context, episodes.records, historical, losses,
                                     settings, grid, allow_independent=False)["size"]
        size_profiles = {}
        if include_sizes:
            for label in settings["bins"]["size"]["labels"]:
                past = historical.index[historical["size"].eq(label)].to_numpy()
                if len(past):
                    size_profiles[label] = rolling_profiles(records, episodes.records.iloc[past], losses[past],
                                                            settings, grid)[self.c4_rule["days"]]
        return log_shift, gate.count, profiles[self.c4_rule["days"]], size_profiles

    def evidence(self, frame, records, history, replay, future, target, *, include_sizes=False):
        """All arrays align to origins; target exists only for released history.

        The current origin receives a finite placeholder target on live calls.
        Every residual/evidence helper checks the +120-minute release time.
        """
        raw = self.parameters(history, a0=True)
        log_shift, support, context, sizes = self.meal_profiles(frame, records, include_sizes=include_sizes)
        g2 = correct_gastric_time(raw, log_shift, 1.)
        c4 = g2.copy()
        context_support = np.zeros(len(records), int)
        if context is not None:
            profile = self.c4_plan["profile"]
            valid = context.count >= profile["context"]["minimum_meals"]
            shift = np.where(valid, context.log_factor - np.log(g2[:, TG] / raw[:, TG]), 0.)
            scale = context.count / (context.count + profile["support_prior"])
            c4 = correct_gastric_time(g2, np.clip(scale * shift, -.35, .35), self.c4_rule["blend"])
            context_support = context.count
        causal = self.native(replay, future, g2)
        residual = target.astype(float) - causal
        recipe = self.residual_plan["recipes"]["short"]
        r4 = component_correction(records, residual, "R4", recipe, self.residual_plan["residual"])
        first = low_guard(records, causal, r4, self.low_gate["low_floor"])
        second = trend_gate(records, r4, self.trend_gate["rate"], self.trend_gate["strength_floor"])
        settings = self.gate_plan["history"]
        feedback = tuple(gate_feedback(records, causal, residual, r4, factors, settings)
                         for factors in (first, second))
        factors = combine_gates(first, second, feedback, settings, hard_guard=first)
        return Evidence(raw, g2, c4, apply_gate(r4, factors), r4, feedback, support, context_support, sizes)

    def origin_states(self, history, replay, evidence):
        theta = self.parameters(history).astype(np.float64)
        multiplier = evidence.c4[:, TG].astype(np.float64) / evidence.a0[:, TG]
        theta[:, TG] = np.clip(theta[:, TG] * multiplier, LOWER[TG], UPPER[TG])
        anchor = replay_batch(replay, theta)[0]
        rule, cfg = self.s3_rule, self.s3_plan["filter"]
        active = np.array(rule["states"], dtype=np.int64)
        filtered, _, detail = filter_batch(replay, theta, active, False, rule["initial_sd"],
            rule["process_sd"], rule["observation_sd"], cfg["stride"], rule["relative_cap"], cfg["innovation_clip_sd"], 0.)
        valid = (detail[:, 6] == 0.) & (detail[:, 14] > 0.) & np.isfinite(filtered).all(axis=1)
        fixed = np.setdiff1d(np.arange(10), active)
        np.testing.assert_allclose(filtered[valid][:, fixed], anchor[valid][:, fixed], rtol=0., atol=1e-9)
        return np.where(valid[:, None], filtered, anchor), theta, ~valid

    def predict(self, history, replay, future, evidence):
        states, theta, fallback = self.origin_states(history, replay, evidence)
        trace = forecast_batch(states, future, theta)
        if (not np.isfinite(trace).all() or (trace[:, :, 1:] < 0.).any()
                or (states[:, 1:] < 0.).any()):
            raise RuntimeError("R6 physiological state invalid")
        raw = glucose_from_trace(trace)
        parent = apply_correction(raw[:, :HORIZON], evidence.correction)
        first = apply_rule(self.rule, signals(historical_indicators(history), history[:, -1, 0], parent),
                           parent, history[:, -1, 0])
        result = raw.copy()
        result[:, :HORIZON] = first
        if not np.isfinite(result).all() or (result <= 0.).any():
            raise RuntimeError("R6 forecast invalid")
        return result, fallback

    def forecast(self, history, consumed, future, past=None, origin_at=None):
        """One live forecast. The additional history ends at the current origin."""
        if past is None:
            past = np.column_stack((history, consumed))
        frame, records, histories, replay, controls, targets = live_inputs(past, origin_at)
        # The latest input must be identical to the authoritative short request.
        if not np.array_equal(histories[-1], history) or not np.array_equal(replay[-1, :, 3], consumed[-73:]):
            raise ValueError("Personalization history differs from current forecast history")
        if not np.array_equal(controls[-1], future):
            raise ValueError("Personalization origin controls differ")
        evidence = self.evidence(frame, records, histories, replay, controls, targets)
        # Only the current origin is simulated with F5 and S3. The older origins
        # are the completed A0+G2 ledger used by the frozen readout.
        sl = slice(-1, None)
        from residual_correction import Correction
        correction = evidence.correction
        latest = Evidence(evidence.a0[sl], evidence.g2[sl], evidence.c4[sl],
                          Correction(correction.values[sl], correction.support[sl], correction.latest_release[sl]),
                          None, (), evidence.gastric_support[sl], evidence.context_support[sl])
        values, fallback = self.predict(histories[sl], replay[sl], controls[sl], latest)
        return values[0], {"s3Fallback": bool(fallback[0]), "gastricResponses": int(latest.gastric_support[0]),
                          "contextMeals": int(latest.context_support[0]), "residualResponses": int(latest.correction.support[0])}


def live_inputs(past, origin_at=None):
    """Construct a chronological, single-patient ledger with completed outcomes only."""
    past = np.asarray(past, dtype=np.float32)
    if (past.ndim != 2 or past.shape[1] != 5 or not HISTORY + 1 <= len(past) <= MAX_HISTORY_STEPS + 1
            or not np.isfinite(past).all() or (past < 0).any() or (past[:, 0] <= 0).any()):
        raise ValueError("Invalid personalization history")
    # The algorithms use elapsed time and meal SIZE. No patient ID or actual
    # calendar date is required, and no state is shared across requests.
    if origin_at is None:
        times = pd.date_range("2000-01-01", periods=len(past), freq="5min")
    else:
        origin = pd.Timestamp(origin_at)
        if pd.isna(origin) or origin.tzinfo is None:
            raise ValueError("Expected timezone-aware forecast origin")
        times = pd.date_range(end=origin.tz_convert("UTC").tz_localize(None), periods=len(past), freq="5min")
    frame = pd.DataFrame(past[:, :4], columns=FEATURES)
    frame = frame.assign(physiology_carbs_g=past[:, 4], dataset="live", patient_id="request",
                         split="validation", timestamp=times, cgm_measurement_timestamp=times, source_minute_count=5)
    current = len(past) - 1
    # Select the first grid boundary in each UTC two-hour slot, so each
    # rolling request uses a stable historical residual cadence.
    start = HISTORY
    if origin_at is not None:
        slots = times.floor("2h")
        boundary = np.flatnonzero(slots[1:] != slots[:-1]) + 1
        eligible = boundary[boundary >= HISTORY]
        start = int(eligible[0]) if len(eligible) else current
    ix = np.r_[np.arange(start, current - HORIZON + 1, HORIZON), current]
    histories = past[ix[:, None] + np.arange(-HISTORY, 1), :4]
    replay = histories[:, -73:].copy()
    replay[:, :, 3] = past[ix[:, None] + np.arange(-72, 1), 4]
    controls = np.zeros((len(ix), HORIZON, 3), np.float32)
    controls[:, :, 0] = histories[:, -1:, 1]
    controls[:, 0, 1] = past[ix, 2]
    controls[:, 0, 2] = past[ix, 4]
    targets = np.repeat(past[ix, 0, None], HORIZON, axis=1)
    targets[:-1] = past[ix[:-1, None] + np.arange(1, HORIZON+1), 0]
    records = pd.DataFrame({"dataset": "live", "patient_id": "request", "split": "validation",
                            "origin": times[ix], "origin_glucose_mg_dl": past[ix, 0],
                            "recent_slope_mg_dl_min": (past[ix, 0] - past[ix-3, 0]) / 15.})
    return frame, records, histories, replay, controls, targets
