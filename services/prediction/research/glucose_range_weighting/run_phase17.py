"""Diagnose frozen P15-G5 under factorial disclosure of recorded controls."""
from __future__ import annotations

import argparse
from types import SimpleNamespace

import numpy as np
import pandas as pd
import torch

import run_phase5_5 as phase55
import run_phase6 as phase6
import run_phase7 as phase7
import run_phase9 as phase9
import run_phase11 as phase11
import run_phase12 as phase12
import run_phase14 as phase14
import run_phase15 as phase15
from adaptive_calibration import rule_strength
from carb_calibration import meal_episodes
from common import (
    AUTHORIZED_DATASET_SHA, EXPECTED_DATASET_SHA, HORIZON_INDEX, REPO, ROOT, build_windows, range_labels, read_json,
    sha256, threshold_correct, write_json,
)
from event_uncertainty import FACTORIAL, INPUTS, PATTERNS, SCENARIOS, attribution, cohorts, disclose, event_pattern, timing_summary
from phase6_reporting import curve_metric_rows, metric_row
from physiology_diagnostics import simulate_batch
from residual_correction import apply_correction
from run_phase3 import SCENARIOS as ORIGINAL_MODES
from run_phase4 import configure_torch

PLAN = ROOT / "phase17_plan.json"
RESULTS = ROOT / "phase17"
MODEL = "P15-G5"


def verify_plan():
    plan = read_json(PLAN)
    commit = phase11.checked_commit(PLAN)
    for path, digest in plan["files"].items():
        if sha256(REPO / path) != digest:
            raise ValueError(f"Frozen Phase 17 input changed: {path}")
    gate, prior, final, reference, config, g2 = phase15.verify_plan()
    if (read_json(phase15.LOCK)["rules"][MODEL] != plan["gate_rule"]
            or gate["frozen_residual_rules"][0] != plan["r4_rule"]):
        raise ValueError("The P15-G5 or R4 reference settings changed")
    return plan, commit, gate, prior, final, reference, config, g2


def forecast_scenarios(data, windows, reference, config, g2, gate_plan, prior, plan):
    records = windows.records
    prep = read_json(phase7.CONFIG)
    episodes = meal_episodes(data.frame, records.split.iloc[0], prep)
    history, replay, futures, target = phase7.forecast_inputs(windows)
    base, _ = phase6.estimate_reference("A0", 42, data, reference, history)
    meal_base, _ = phase6.estimate_reference("A0", 42, data, reference, torch.from_numpy(episodes.history))
    factors, evidence, meals_scored = phase9.calibrated_inputs(records, episodes, meal_base, config, prep)
    strength = rule_strength(g2, evidence[g2["days"]], config["g0"]["strength"])
    theta = phase11.corrected_parameters(base, factors, strength)
    known = futures[ORIGINAL_MODES[0]]
    causal = disclose(known, ())
    np.testing.assert_array_equal(causal, futures[ORIGINAL_MODES[1]])
    raw = phase6.native_forecast(replay, causal, theta)
    ledger = SimpleNamespace(records=records, anchor={"A0+G2": {ORIGINAL_MODES[1]: raw}},
                             residual=target.astype(np.float64) - raw)
    residual = next(phase14.corrections(ledger, [plan["r4_rule"]], prior))[1]
    _, gate = next(phase15.gated_choices(ledger, residual, [plan["gate_rule"]], gate_plan, prior))

    changing = {channel for channel in INPUTS if not np.array_equal(disclose(known, (channel,)), causal)}
    raw_paths, predictions = {(): raw}, {}
    for available in FACTORIAL:
        distinguishable = tuple(channel for channel in available if channel in changing)
        if distinguishable not in raw_paths:
            controls = disclose(known, distinguishable)
            raw_paths[distinguishable] = phase6.native_forecast(replay, controls, theta)
        predictions[available] = apply_correction(raw_paths[distinguishable], gate)
    diagnostic = {}
    weights = np.full(len(records), 70.)
    for available in ((), INPUTS):
        key = tuple(channel for channel in available if channel in changing)
        native = raw_paths[key]
        replica, _, negative = simulate_batch(replay, disclose(known, available), theta, weights)
        np.testing.assert_allclose(native, replica, rtol=0., atol=.003)
        diagnostic[available] = (native, negative, float(np.max(np.abs(native - replica))))
    return predictions, target, known, theta, diagnostic, {
        "eligible_gastric_meals": len(episodes.records), "scored_gastric_gains": meals_scored,
        "changing_later_channels": sorted(changing), "distinct_control_sets": len(raw_paths),
    }


def attribution_rows(predictions, target, known, minutes, pos):
    actual = target[:, pos]
    scores = {
        "mae_reduction_mg_dl": {key: -np.abs(value[:, pos] - actual) for key, value in predictions.items()},
        "accuracy_gain_pp": {key: 100. * threshold_correct(value[:, pos], actual) for key, value in predictions.items()},
    }
    classes = {"all": np.ones(len(actual), dtype=bool), **{name: range_labels(actual) == name for name in ("low", "normal", "high")}}
    event_codes = event_pattern(known, pos)
    groups = [(label, "all", mask) for label, mask in classes.items()]
    groups.extend((label, pattern, mask & (event_codes == code))
                  for code, pattern in PATTERNS.items() if (event_codes == code).any()
                  for label, mask in classes.items())
    for measure, signals in scores.items():
        contributions = attribution(signals)
        joint = signals[INPUTS] - signals[()]
        interaction = signals[("meals", "boluses")] - signals[("meals",)] - signals[("boluses",)] + signals[()]
        for range_name, pattern, mask in groups:
            if not mask.any():
                continue
            yield {
                "horizon_min": minutes, "actual_range": range_name, "event_pattern": pattern, "n": int(mask.sum()),
                "measure": measure, "oracle_vs_deployment": float(joint[mask].mean()),
                **{f"shapley_{name}": float(values[mask].mean()) for name, values in contributions.items()},
                **{f"{name}_only": float((signals[(name,)][mask] - signals[()][mask]).mean()) for name in INPUTS},
                "meals_boluses_joint": float((signals[("meals", "boluses")][mask] - signals[()][mask]).mean()),
                "meal_bolus_interaction": float(interaction[mask].mean()),
            }


def rank_high_errors(prediction, target, records, minutes, pos, speed):
    actual = target[:, pos]
    high = actual > 180.
    origin = records.origin_glucose_mg_dl.to_numpy()
    rapid = (actual - origin) / minutes > speed
    normal = range_labels(origin) == "normal"
    states = {"rapid_rise": rapid, "nonrapid_normal_to_high": ~rapid & normal,
              "nonrapid_high_origin": ~rapid & (origin > 180.),
              "other_nonrapid_high": ~rapid & ~normal & (origin <= 180.)}
    error = prediction[:, pos] - actual
    total = np.abs(error[high]).sum()
    for condition, mask in states.items():
        values = error[high & mask]
        if not len(values):
            continue
        yield {"horizon_min": minutes, "condition": condition, "n": len(values),
               "mae": float(np.abs(values).mean()), "bias": float(values.mean()),
               "share_high_absolute_error": float(np.abs(values).sum() / total) if total else None}


def summarize(predictions, target, known, theta, diagnostics, records, settings):
    metrics, groups, timing, effects, ranked, physiology, ablation = [], [], [], [], [], [], []
    age_group = records.patient_id.str.split("#", n=1).str[0].to_numpy()
    patients = records.groupby("patient_id").indices
    origin = records.origin_glucose_mg_dl.to_numpy()
    for available, prediction in predictions.items():
        label = SCENARIOS[available]
        metrics.extend(curve_metric_rows(MODEL, 42, label, prediction, target, records))
        for minutes, pos in HORIZON_INDEX.items():
            partitions = cohorts(records, target, known, minutes, pos, settings)
            for condition, ix in partitions.items():
                if ix.any():
                    groups.append({"scenario": label, "horizon_min": minutes, "cohort": condition,
                                   **metric_row(prediction[ix, pos], target[ix, pos])})
            for subgroup, ix in {"all": slice(None), **{name: age_group == name for name in set(age_group)}}.items():
                for event in ("low", "high"):
                    timing.append({"scenario": label, "horizon_min": minutes, "age_group": subgroup, "event": event,
                                   **timing_summary(prediction[ix, :pos + 1], target[ix, :pos + 1], origin[ix], event)})
            if available in ((), INPUTS):
                native, negative, _ = diagnostics[available]
                ranked.extend({"scenario": label, **row} for row in
                              rank_high_errors(prediction, target, records, minutes, pos, settings["rapid_slope_mg_dl_min"]))
                cohorts_to_compare = ("all", "no_future_events", "normal_to_high", "normal_to_low", "rapid_future_rise")
                for name in cohorts_to_compare:
                    ix = partitions[name]
                    if not ix.any():
                        continue
                    for stage, path in (("simulator_before_residual", native), ("frozen_P15-G5", prediction)):
                        ablation.append({"scenario": label, "horizon_min": minutes, "cohort": name, "stage": stage,
                                         "negative_egp_rate_full_forecast": float((negative[ix] > 0).mean()),
                                         **metric_row(path[ix, pos], target[ix, pos])})
        if available in ((), INPUTS):
            native, negative, _ = diagnostics[available]
            physiology.extend(phase7.validity_rows("simulator_before_residual", 42, label, native, negative, patients))
    for minutes, pos in HORIZON_INDEX.items():
        effects.extend(attribution_rows(predictions, target, known, minutes, pos))
    return {
        "metrics": pd.DataFrame(metrics), "cohort_metrics": pd.DataFrame(groups), "crossing_timing": pd.DataFrame(timing),
        "disclosure_attribution": pd.DataFrame(effects), "high_error_components": pd.DataFrame(ranked),
        "physiology": pd.DataFrame(physiology), "simulator_comparison": pd.DataFrame(ablation),
        "parameter_distributions": pd.DataFrame(phase12.parameter_rows(records, {"A0+G2": theta})),
    }


def check_archived_validation(metrics):
    archived = pd.read_csv(phase15.RESULTS / "pooled_metrics.csv")
    label_map = dict(zip(ORIGINAL_MODES, (SCENARIOS[INPUTS], SCENARIOS[()]), strict=True))
    keys = ["scenario", "scope", "horizon_min"]
    measures = ["n", "mae", "threshold_accuracy", "low_threshold_accuracy", "normal_threshold_accuracy",
                "high_threshold_accuracy", "low_recall", "high_recall", "false_low_count", "false_high_count"]
    old = (archived[archived.experiment.eq(MODEL)].replace({"scenario": label_map}).set_index(keys)[measures].sort_index())
    current = (metrics[metrics.patient_id.eq("all") & metrics.scenario.isin(label_map.values())]
               .set_index(keys)[measures].sort_index())
    pd.testing.assert_frame_equal(current, old, check_dtype=False, atol=1e-7, rtol=1e-6)


def run():
    plan, commit, gate, prior, final, reference, config, g2 = verify_plan()
    configure_torch(reference.original)
    RESULTS.mkdir(exist_ok=True)
    parts = {}
    audit = {}
    for split in ("development", "validation"):
        data = phase14.load_split(final, split)
        if split == "validation":
            windows, identity = phase55.load_validation(reference, data)
        else:
            windows = build_windows(data.frame, split, stride=reference.original["window_stride_steps"])
            identity = {"window_count": len(windows.records)}
        if len(windows.records) != plan["windows"][split]:
            raise ValueError(f"The {split} window population changed")
        predictions, target, known, theta, diagnostics, detail = forecast_scenarios(
            data, windows, reference, config, g2, gate, prior, plan,
        )
        tables = summarize(predictions, target, known, theta, diagnostics, windows.records, reference.phase3["evaluation"])
        if split == "validation":
            check_archived_validation(tables["metrics"])
        parts[split] = tables
        audit[split] = {**data.compatibility, **identity, **detail,
                        "max_simulator_parity_mg_dl": {SCENARIOS[key]: value[2] for key, value in diagnostics.items()}}
        print(f"Diagnosed {len(windows.records):,} frozen {split} windows.", flush=True)
    for name in parts["development"]:
        pd.concat([tables[name].assign(split=split) for split, tables in parts.items()],
                  ignore_index=True).to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(RESULTS / "evaluation_audit.json", {
        "plan_commit": commit, "testing_rows_loaded": False, "archived_validation_reproduced": True,
        "expected_dataset_sha256": EXPECTED_DATASET_SHA, "actual_dataset_sha256": AUTHORIZED_DATASET_SHA,
        "checkpoint_sha256": final.checkpoint_sha256, **audit,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--evaluate", action="store_true")
    options.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.evaluate:
        run()
    else:
        from phase17_reporting import report
        report()


if __name__ == "__main__":
    main()
