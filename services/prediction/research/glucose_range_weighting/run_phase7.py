"""Screen and validate a causal gastric-timing correction for frozen R3."""
from __future__ import annotations

import argparse
from itertools import product

import numpy as np
import pandas as pd
import torch

import run_phase5_5 as phase55
import run_phase6 as phase6
from carb_calibration import PATIENT_KEY, TG, correct_gastric_time, log_grid, meal_episodes, meal_response_losses, rolling_profiles
from common import HORIZON_INDEX, ROOT, build_windows, deployment_inputs, load_research_data, optimize, read_json, sha256, write_json
from phase6_reporting import curve_metric_rows, metric_row
from physiology_diagnostics import simulate_batch
from run_phase3 import SCENARIOS, SEEDS
from run_phase4 import configure_torch

CONFIG = ROOT / "phase7_config.json"
RESULTS = ROOT / "phase7"
SELECTION = RESULTS / "locked_selection.json"
SCREEN = RESULTS / "development_screen_by_seed.csv"
SCREEN_SUMMARY = RESULTS / "development_screen.csv"
ARCHIVE = phase55.RESULTS
CANDIDATE = "P7"


def benchmark():
    protocol = phase55.context()
    previous = read_json(phase6.RESULTS / "provenance.json")
    if previous["phase5_5_provenance"] != protocol.provenance or protocol.original["substeps"] != 5:
        raise ValueError("Phase 6 and Phase 7 reference protocols disagree")
    checkpoints = {f"R3_{seed}": sha256(phase55.WORK / "checkpoints" / f"R3_seed{seed}_best.pt") for seed in SEEDS}
    if any(previous["checkpoints"].get(key) != value for key, value in checkpoints.items()):
        raise ValueError("R3 checkpoints differ from Phase 6")
    return protocol, read_json(CONFIG), {
        "config_sha256": sha256(CONFIG), "phase6_commit": "274f16bf2d692fef8f1a471da5870e2e56743f71",
        "phase6_provenance_sha256": sha256(phase6.RESULTS / "provenance.json"),
        "dataset_sha256": protocol.provenance["dataset_sha256"],
        "a0_sha256": protocol.provenance["checkpoint_sha256"], "r3_checkpoints": checkpoints,
        "testing_rows_loaded": False,
    }


def forecast_inputs(validation):
    history, known, target = validation.dataset.tensors
    return history, history[:, -73:].contiguous().numpy(), {
        SCENARIOS[0]: known.numpy(), SCENARIOS[1]: deployment_inputs(known).numpy(),
    }, target.numpy()


def calibration_profile(episodes, seed, data, protocol, records, config, grid):
    meal_theta, _ = phase6.estimate_reference("R3", seed, data, protocol, torch.from_numpy(episodes.history))
    loss, invalid = meal_response_losses(episodes, meal_theta, grid)
    return rolling_profiles(records, episodes.records, loss, config, grid), int(invalid.sum())


def calibration_summary(records, episodes, profile, seed, days, strength, invalid):
    applied = ~np.isnat(profile.latest_response_end)
    cutoffs = records.origin.to_numpy(dtype="datetime64[ns]")
    meal_counts = episodes.records.groupby(PATIENT_KEY).size()
    for key, indexes in records.groupby(PATIENT_KEY).indices.items():
        used = indexes[applied[indexes]]
        latency = cutoffs[used] - profile.latest_response_end[used]
        factors = np.exp(strength * profile.log_factor[indexes])
        yield {
            **dict(zip(PATIENT_KEY, key, strict=True)), "split": records.split.iloc[0], "seed": seed,
            "lookback_days": days, "strength": strength, "origins": len(indexes),
            "eligible_patient_meals": int(meal_counts.get(key, 0)), "calibrated_origins": len(used),
            "nonidentity_origins": int(np.count_nonzero(factors != 1.)),
            "median_meals_per_origin": float(np.median(profile.count[indexes])),
            "min_response_age_minutes": float(latency.min() / np.timedelta64(1, "m")) if len(used) else None,
            "factor_mean": float(factors.mean()), "factor_min": float(factors.min()), "factor_max": float(factors.max()),
            "invalid_calibration_grid_paths_seed_total": invalid,
        }


def screen_row(seed, scenario, days, strength, prediction, actual):
    m = metric_row(prediction[:, 11], actual[:, 11])
    columns = ("threshold_accuracy", "low_threshold_accuracy", "normal_threshold_accuracy", "high_threshold_accuracy",
               "balanced_mae", "balanced_threshold_accuracy", "mae", "low_recall",
               "high_recall", "low_false_positive_rate", "high_false_positive_rate")
    return {
        "seed": seed, "scenario": scenario, "lookback_days": days, "strength": strength,
        **{key: m[key] for key in columns},
        "mae_30": float(np.abs(prediction[:, 5] - actual[:, 5]).mean()),
        "mae_120": float(np.abs(prediction[:, 23] - actual[:, 23]).mean()),
        "invalid": int(np.count_nonzero((~np.isfinite(prediction) | (prediction <= 0.)).any(axis=1))),
    }


def rank_screen(rows, config):
    criteria = config["screen"]
    metrics = ["low_threshold_accuracy", "normal_threshold_accuracy", "high_threshold_accuracy", "balanced_mae",
               "balanced_threshold_accuracy", "mae", "low_recall", "high_recall", "low_false_positive_rate",
               "high_false_positive_rate", "mae_30", "mae_120"]
    keys = ["seed", "scenario"]
    reference = rows[rows.strength.eq(0)].set_index(keys)
    candidates = rows[rows.strength.gt(0)].copy()
    for key in metrics:
        candidates[f"{key}_delta"] = candidates[key] - candidates.set_index(keys).index.map(reference[key])
    candidates["high_preserved"] = candidates.high_threshold_accuracy_delta.ge(0)
    candidates["low_preserved"] = candidates.low_threshold_accuracy_delta.ge(0)
    candidates["normal_preserved"] = candidates.normal_threshold_accuracy_delta.ge(-criteria["normal_accuracy_margin"])
    candidates["low_recall_preserved"] = candidates.low_recall_delta.ge(-criteria["low_recall_margin"])
    candidates["false_positive_rates_preserved"] = (
        candidates.low_false_positive_rate_delta.le(criteria["false_positive_rate_margin"])
        & candidates.high_false_positive_rate_delta.le(criteria["false_positive_rate_margin"])
    )
    horizons = np.logical_and.reduce([
        candidates[f"mae_{minutes}"].to_numpy() <= criteria["other_horizon_mae_ratio"]
        * candidates.set_index(keys).index.map(reference[f"mae_{minutes}"]).to_numpy()
        for minutes in (30, 120)
    ])
    checks = ["high_preserved", "low_preserved", "normal_preserved", "low_recall_preserved", "false_positive_rates_preserved"]
    candidates["screen_pass"] = (candidates[checks].all(axis=1) & candidates.balanced_mae_delta.lt(0)
                                 & candidates.mae_delta.le(criteria["overall_mae_margin_mg_dl"])
                                 & horizons & candidates.invalid.eq(0))
    grouped = candidates.groupby(["lookback_days", "strength"], sort=True)
    counts = grouped[["screen_pass", *checks]].sum().add_suffix("_count")
    means = grouped[[f"{key}_delta" for key in metrics]].mean().add_suffix("_mean")
    ranked = counts.join(means).reset_index().sort_values(
        ["screen_pass_count", "normal_preserved_count", "balanced_threshold_accuracy_delta_mean",
         "balanced_mae_delta_mean", "lookback_days", "strength"],
        ascending=[False, False, False, True, True, True],
    ).reset_index(drop=True)
    return candidates, ranked


def screen():
    protocol, config, provenance = benchmark()
    configure_torch(protocol.original)
    data = load_research_data()
    frame = data.frame[data.frame.split.eq("development")]
    development = build_windows(frame, "development", stride=protocol.original["window_stride_steps"])
    if len(development.records) != protocol.provenance["development_windows"]:
        raise ValueError("Development benchmark has changed")
    episodes = meal_episodes(frame, "development", config)
    grid = log_grid(config)
    history, replay, futures, target = forecast_inputs(development)
    weights = np.full(len(replay), 70.)
    scores, coverage = [], []
    for seed in SEEDS:
        theta, _ = phase6.estimate_reference("R3", seed, data, protocol, history)
        profiles, invalid = calibration_profile(episodes, seed, data, protocol, development.records, config, grid)
        for scenario, controls in futures.items():
            baseline = simulate_batch(replay, controls, theta, weights)[0]
            scores.append(screen_row(seed, scenario, 0, 0., baseline, target))
        for days, strength in product(config["lookback_days"], config["strengths"]):
            profile = profiles[days]
            parameters = correct_gastric_time(theta, profile.log_factor, strength)
            for scenario, controls in futures.items():
                prediction = simulate_batch(replay, controls, parameters, weights)[0]
                scores.append(screen_row(seed, scenario, days, strength, prediction, target))
            coverage.extend(calibration_summary(development.records, episodes, profile, seed, days, strength, invalid))
        print(f"Screened nine configurations for development seed {seed} on {len(episodes.records):,} meals.", flush=True)
    metrics = pd.DataFrame(scores)
    details, ranked = rank_screen(metrics, config)
    if len(ranked) != len(config["lookback_days"]) * len(config["strengths"]):
        raise AssertionError("Incomplete development screen")
    RESULTS.mkdir(exist_ok=True)
    pd.concat([metrics[metrics.strength.eq(0)], details], ignore_index=True).to_csv(SCREEN, index=False)
    ranked.to_csv(SCREEN_SUMMARY, index=False)
    pd.DataFrame(coverage).to_csv(RESULTS / "development_calibration.csv", index=False)
    best = ranked.iloc[0]
    write_json(SELECTION, {
        "data_split": "development", "patients": development.records.patient_id.nunique(),
        "windows_per_seed_mode": len(target), "calibration_meals": len(episodes.records),
        "lookback_days": int(best.lookback_days), "strength": float(best.strength),
        "matched_screen_passes": int(best.screen_pass_count), "matched_screen_pairs": len(SEEDS) * len(SCENARIOS),
        "screen_sha256": sha256(SCREEN), "ranking_sha256": sha256(SCREEN_SUMMARY), "provenance": provenance,
    })
    print(f"Locked {int(best.lookback_days)} days and strength {best.strength:g} using development only.", flush=True)


def load_selection(provenance):
    lock = read_json(SELECTION)
    if (lock["data_split"] != "development" or lock["provenance"] != provenance
            or lock["screen_sha256"] != sha256(SCREEN) or lock["ranking_sha256"] != sha256(SCREEN_SUMMARY)):
        raise ValueError("Validation requires a matching intact development lock")
    return lock


def validity_rows(name, seed, scenario, prediction, negative, patients):
    for label, indexes in {"all": slice(None), **patients}.items():
        paths = prediction[indexes]
        counts = negative[indexes]
        yield {"experiment": name, "seed": seed, "scenario": scenario, "patient_id": label,
               "windows": len(paths), "boundaries": paths.size,
               "negative_egp_windows": int(np.count_nonzero(counts)), "negative_egp_boundaries": int(counts.sum()),
               "negative_egp_window_rate": float(np.mean(counts > 0)), "negative_egp_boundary_rate": counts.sum() / paths.size,
               "invalid_glucose_windows": int((~np.isfinite(paths) | (paths <= 0)).any(axis=1).sum())}


def validate():
    protocol, config, provenance = benchmark()
    lock = load_selection(provenance)
    configure_torch(protocol.original)
    data = load_research_data()
    validation, audit = phase55.load_validation(protocol, data)
    reference = read_json(ARCHIVE / "validation_audit.json")
    if phase55.validation_digests(audit) != phase55.validation_digests(reference):
        raise ValueError("Validation windows differ from the existing benchmark")
    episodes = meal_episodes(data.frame[data.frame.split.eq("validation")], "validation", config)
    grid = log_grid(config)
    history, replay, futures, target = forecast_inputs(validation)
    weights = np.full(len(replay), 70.)
    groups = validation.records.groupby("patient_id").indices
    metrics, physiology, coverage = [], [], []
    parity = {}
    for name in ("A0", "R3"):
        for seed in (42,) if name == "A0" else SEEDS:
            theta, _ = phase6.estimate_reference(name, seed, data, protocol, history)
            parameters = {name: theta}
            if name == "R3":
                profiles, invalid = calibration_profile(episodes, seed, data, protocol, validation.records, config, grid)
                days, strength = lock["lookback_days"], lock["strength"]
                profile = profiles[days]
                parameters[CANDIDATE] = correct_gastric_time(theta, profile.log_factor, strength)
                coverage.extend(calibration_summary(validation.records, episodes, profile, seed, days, strength, invalid))
                other = np.arange(theta.shape[1]) != TG
                np.testing.assert_array_equal(parameters[CANDIDATE][:, other], theta[:, other])
                if not np.all((parameters[CANDIDATE][:, TG] >= optimize.LOWER[TG])
                              & (parameters[CANDIDATE][:, TG] <= optimize.UPPER[TG])):
                    raise AssertionError("Correction left the existing gastric time bounds")
            for scenario, controls in futures.items():
                negative_before = None
                for experiment, estimate in parameters.items():
                    prediction = phase6.native_forecast(replay, controls, estimate)
                    mirror, _, negative = simulate_batch(replay, controls, estimate, weights)
                    np.testing.assert_allclose(mirror, prediction, rtol=0., atol=.003)
                    parity[f"{experiment}_{seed}_{scenario}"] = float(np.max(np.abs(mirror - prediction)))
                    if negative_before is None:
                        negative_before = negative
                    else:
                        np.testing.assert_array_equal(negative, negative_before)
                    metrics.extend(curve_metric_rows(experiment, seed, scenario, prediction, target, validation.records))
                    physiology.extend(validity_rows(experiment, seed, scenario, prediction, negative, groups))
            print(f"Evaluated {name} seed {seed} on {len(target):,} validation windows.", flush=True)
    write_json(RESULTS / "validation_provenance.json", {
        "development_lock_sha256": sha256(SELECTION), "validation": audit, "validation_calibration_meals": len(episodes.records),
        "kernel_max_absolute_delta_mg_dl": parity, **provenance,
    })
    from phase7_reporting import save_validation
    save_validation(pd.DataFrame(metrics), pd.DataFrame(physiology), pd.DataFrame(coverage))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--screen", action="store_true")
    action.add_argument("--validate", action="store_true")
    action.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    if not args.validate and not args.report_only:
        screen()
    if not args.screen and not args.report_only:
        validate()
    if not args.screen:
        from phase7_reporting import report
        report()


if __name__ == "__main__":
    main()
