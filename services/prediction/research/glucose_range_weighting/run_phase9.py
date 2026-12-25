"""Lock adaptive carbohydrate gates on out-of-fold development predictions."""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd
import torch

import run_phase5_5 as phase55
import run_phase6 as phase6
import run_phase7 as phase7
import run_phase8 as phase8
from adaptive_calibration import candidate_rules, historical_gains, rolling_evidence, rule_strength
from carb_calibration import PATIENT_KEY, TG, correct_gastric_time, log_grid, meal_episodes, meal_response_losses, rolling_profiles
from common import ROOT, build_windows, load_research_data, optimize, range_masks, read_json, sha256, threshold_correct, write_json
from history_preprocessing import HistoryEncoder
from phase6_reporting import curve_metric_rows
from physiology_diagnostics import simulate_batch
from run_phase3 import SCENARIOS, SEEDS
from run_phase4 import configure_torch

CONFIG = ROOT / "phase9_config.json"
RESULTS = ROOT / "phase9"
SELECTION = RESULTS / "locked_selection.json"
SCREEN = RESULTS / "development_screen_by_seed.csv"
SCREEN_SUMMARY = RESULTS / "development_screen.csv"
VARIANTS = ("A0", "R3", "G0", "G1", "G2")


def benchmark():
    reference, cv_config, anchor = phase8.protocol()
    config = read_json(CONFIG)
    if read_json(phase8.RESULTS / "provenance.json") != anchor:
        raise ValueError("Adaptive screening requires matched completed Phase 8 folds")
    prior = read_json(phase7.SELECTION)
    if (prior["lookback_days"], prior["strength"]) != (config["g0"]["days"], config["g0"]["strength"]):
        raise ValueError("G0 must reproduce the locked Phase 7 correction")
    training = pd.read_csv(phase8.RESULTS / "training_runs.csv")
    if (len(training) != cv_config["folds"] * len(SEEDS) or training.duplicated(["fold", "seed"]).any()
            or training.selection_windows.ne(0).any() or set(training.seed) != set(SEEDS)):
        raise ValueError("Expected all independently retrained fixed-budget folds")
    return reference, config, {
        **anchor, "phase9_config_sha256": sha256(CONFIG), "phase7_lock_sha256": sha256(phase7.SELECTION),
        "phase8_assignment_sha256": sha256(phase8.RESULTS / "fold_assignments.csv"),
        "phase8_training_sha256": sha256(phase8.RESULTS / "training_runs.csv"),
    }


@torch.inference_mode()
def out_of_fold_theta(frame, histories, records, episode):
    assignments = pd.read_csv(phase8.RESULTS / "fold_assignments.csv")
    expected = phase8.patient_folds(frame, read_json(phase8.CONFIG))
    pd.testing.assert_frame_equal(assignments, expected, check_dtype=False)
    training = pd.read_csv(phase8.RESULTS / "training_runs.csv").set_index(["fold", "seed"])
    for seed in SEEDS:
        window_theta = np.full((len(histories), 7), np.nan, dtype=np.float32)
        meal_theta = np.full((len(episode.history), 7), np.nan, dtype=np.float32)
        for fold in sorted(assignments.fold.unique()):
            label = f"fold{fold}_seed{seed}"
            path = phase8.WORK / "checkpoints" / f"{label}_best.pt"
            proof = read_json(phase8.WORK / f"{label}.json")
            held = set(assignments.loc[assignments.fold.eq(fold), "patient_id"])
            fit = set(assignments.patient_id) - held
            if (sha256(path) != training.loc[(fold, seed), "checkpoint_sha256"]
                    or set(proof["identity"]["heldout_patients"]) != held
                    or set(proof["identity"]["fit_patients"]) != fit):
                raise ValueError(f"Checkpoint or patient proof failed for {label}")
            payload = torch.load(path, map_location="cpu", weights_only=True)
            factory = proof["factory"]
            if (payload["training_protocol"]["model_factory"] != factory
                    or payload["training_protocol"]["checkpoint_selection"] != "fixed_final_epoch"):
                raise ValueError(f"Fold model provenance differs for {label}")
            model = HistoryEncoder(optimize.ParameterGRU(factory["feature_mean"], factory["feature_scale"]), 288, None, None)
            model.load_state_dict(payload["state_dict"], strict=True)
            model.eval()
            window_mask = phase8.select_fold_rows(records, assignments, fold)
            meal_mask = phase8.select_fold_rows(episode.records, assignments, fold)
            window_theta[window_mask] = torch.cat([model(batch) for batch in histories[window_mask].split(1024)]).numpy()
            meal_theta[meal_mask] = torch.cat([
                model(batch) for batch in torch.from_numpy(episode.history[meal_mask]).split(1024)
            ]).numpy()
        if not np.isfinite(window_theta).all() or not np.isfinite(meal_theta).all():
            raise ValueError("Out-of-fold predictions do not cover the development population")
        yield seed, window_theta, meal_theta


def calibrated_inputs(records, episode, meal_theta, config, phase7_settings, *, allow_independent=False):
    """Fit G0 and collect evidence without using the response to its own meal."""
    grid = log_grid(phase7_settings)
    scores, _ = meal_response_losses(episode, meal_theta, grid)
    days = config["g0"]["days"]
    origins = episode.records.rename(columns={"meal_start": "origin"})
    meal_profile = rolling_profiles(origins, episode.records, scores, phase7_settings, grid,
                                    allow_independent=allow_independent)[days]
    window_profile = rolling_profiles(records, episode.records, scores, phase7_settings, grid,
                                    allow_independent=allow_independent)[days]
    gains = historical_gains(episode, meal_theta, meal_profile, config)
    lookbacks = sorted({rule["days"] for rule in candidate_rules(config)})
    evidence = rolling_evidence(records, window_profile.log_factor, episode.records, meal_profile.log_factor, gains, lookbacks,
                                allow_independent=allow_independent)
    return window_profile.log_factor, evidence, int(np.isfinite(gains).sum())


def adaptive_prediction(replay, controls, theta, factors, strength, r3, g0, g0_strength):
    """Reuse the exact baseline trajectory for R3 and G0 branches."""
    prediction = r3.copy()
    active = factors * strength != 0.
    equal_g0 = active & (strength == g0_strength)
    prediction[equal_g0] = g0[equal_g0]
    additional = active & ~equal_g0
    if additional.any():
        corrected = correct_gastric_time(theta[additional], factors[additional] * strength[additional], 1.)
        prediction[additional] = simulate_batch(replay[additional], controls[additional], corrected,
                                                np.full(np.count_nonzero(additional), 70.))[0]
    return prediction


def equal_patient_balanced_accuracy(actual, prediction, groups):
    correct = threshold_correct(prediction, actual)
    masks = range_masks(actual)
    supported = []
    for mask in masks.values():
        rates = [correct[ix][mask[ix]].mean() for ix in groups.values() if mask[ix].any()]
        supported.append(float(np.mean(rates)))
    return float(np.mean(supported))


def screen_score(seed, scenario, name, identifier, prediction, target, groups, active):
    row = phase7.screen_row(seed, scenario, 0, 0., prediction, target)
    del row["lookback_days"], row["strength"]
    return {**row, "variant": name, "rule_id": identifier, "applied_fraction": float(active.mean()),
            "patient_balanced_accuracy": equal_patient_balanced_accuracy(target[:, 11], prediction[:, 11], groups)}


def rank_rules(rows, config):
    margin = config["screen"]
    keys = ["seed", "scenario"]
    control = rows[rows.variant.eq("G0")].set_index(keys)
    candidates = rows[rows.variant.isin(["G1", "G2"])].copy()
    matched = control.reindex(candidates.set_index(keys).index)
    fields = ("low_threshold_accuracy", "normal_threshold_accuracy", "high_threshold_accuracy", "mae",
              "balanced_mae", "patient_balanced_accuracy", "low_recall", "high_recall",
              "low_false_positive_rate", "high_false_positive_rate")
    for field in fields:
        candidates[f"{field}_delta"] = candidates[field].to_numpy() - matched[field].to_numpy()
    candidates["normal_preserved"] = candidates.normal_threshold_accuracy_delta.ge(-margin["normal_accuracy_margin"])
    candidates["low_preserved"] = candidates.low_threshold_accuracy_delta.ge(0.)
    candidates["high_preserved"] = candidates.high_threshold_accuracy_delta.ge(0.)
    checks = ["normal_preserved", "low_preserved", "high_preserved"]
    horizon_checks = np.logical_and.reduce([
        candidates[f"mae_{m}"].to_numpy() <= margin["auxiliary_horizon_mae_ratio"] * matched[f"mae_{m}"].to_numpy()
        for m in (30, 120)
    ])
    candidates["screen_pass"] = (
        candidates[checks].all(axis=1) & candidates.low_recall_delta.ge(-margin["recall_margin"])
        & candidates.high_recall_delta.ge(-margin["recall_margin"])
        & candidates.low_false_positive_rate_delta.le(margin["false_positive_rate_margin"])
        & candidates.high_false_positive_rate_delta.le(margin["false_positive_rate_margin"])
        & candidates.mae_delta.le(margin["mae_margin_mg_dl"]) & candidates.balanced_mae_delta.le(0.)
        & horizon_checks & candidates.invalid.eq(0)
    )
    group = candidates.groupby(["variant", "rule_id"])
    counts = group[["screen_pass", *checks]].sum().add_suffix("_count")
    means = group[[*(f"{field}_delta" for field in fields), "applied_fraction"]].mean().add_suffix("_mean")
    ranking = counts.join(means).reset_index().sort_values(
        ["variant", "screen_pass_count", "normal_preserved_count", "patient_balanced_accuracy_delta_mean",
         "balanced_mae_delta_mean", "rule_id"], ascending=[True, False, False, False, True, True],
    ).reset_index(drop=True)
    return candidates, ranking


def screen():
    reference, config, provenance = benchmark()
    configure_torch(reference.original)
    data = load_research_data()
    frame = data.frame[data.frame.split.eq("development")]
    development = build_windows(frame, "development", stride=reference.original["window_stride_steps"])
    if len(development.records) != reference.provenance["development_windows"]:
        raise ValueError("Phase 9 development windows differ from the established benchmark")
    prep = read_json(phase7.CONFIG)
    episode = meal_episodes(frame, "development", prep)
    history, replay, futures, target = phase7.forecast_inputs(development)
    groups = development.records.groupby(PATIENT_KEY).indices
    weights = np.full(len(replay), 70.)
    rules = list(candidate_rules(config))
    rows, historical_counts = [], {}
    for seed, theta, meal_theta in out_of_fold_theta(frame, history, development.records, episode):
        factors, evidence, count = calibrated_inputs(development.records, episode, meal_theta, config, prep)
        historical_counts[str(seed)] = count
        quarter = config["g0"]["strength"]
        corrected = correct_gastric_time(theta, factors, quarter)
        strengths = {rule["rule_id"]: rule_strength(rule, evidence[rule["days"]], quarter) for rule in rules}
        for scenario, controls in futures.items():
            r3 = simulate_batch(replay, controls, theta, weights)[0]
            g0 = simulate_batch(replay, controls, corrected, weights)[0]
            rows.append(screen_score(seed, scenario, "R3-CV", "R3-CV", r3, target, groups, np.zeros(len(theta))))
            rows.append(screen_score(seed, scenario, "G0", "G0", g0, target, groups, factors != 0))
            for rule in rules:
                strength = strengths[rule["rule_id"]]
                prediction = adaptive_prediction(replay, controls, theta, factors, strength, r3, g0, quarter)
                rows.append(screen_score(seed, scenario, rule["variant"], rule["rule_id"], prediction, target, groups,
                                         strength * factors != 0.))
        print(f"Screened {len(rules)} rules on out-of-fold development patients, seed {seed}.", flush=True)
    scores = pd.DataFrame(rows)
    details, ranking = rank_rules(scores, config)
    if len(ranking) != len(rules) or len(details) != len(rules) * len(SEEDS) * len(SCENARIOS):
        raise AssertionError("Adaptive rule screen is incomplete")
    selections = ranking.groupby("variant", sort=False).head(1).set_index("variant")
    by_id = {rule["rule_id"]: rule for rule in rules}
    RESULTS.mkdir(exist_ok=True)
    pd.concat([scores[~scores.variant.isin(["G1", "G2"])], details], ignore_index=True).to_csv(SCREEN, index=False)
    ranking.to_csv(SCREEN_SUMMARY, index=False)
    write_json(SELECTION, {
        "split": "development_out_of_fold", "patients": development.records.patient_id.nunique(),
        "windows_per_seed_mode": len(target), "meals": len(episode.records), "scored_meals_by_seed": historical_counts,
        "rules": {name: by_id[selections.loc[name, "rule_id"]] for name in ("G1", "G2")},
        "screen_passes": selections.screen_pass_count.astype(int).to_dict(), "configurations_screened": len(rules),
        "screen_sha256": sha256(SCREEN), "ranking_sha256": sha256(SCREEN_SUMMARY), "provenance": provenance,
    })
    print("Locked G1 and G2 using out-of-fold development predictions.", flush=True)


def read_lock(provenance):
    lock = read_json(SELECTION)
    if (lock["split"] != "development_out_of_fold" or lock["provenance"] != provenance
            or lock["screen_sha256"] != sha256(SCREEN) or lock["ranking_sha256"] != sha256(SCREEN_SUMMARY)):
        raise ValueError("Adaptive validation requires intact development-only selections")
    return lock


def application_rows(records, name, seed, factors, strength, evidence):
    all_times = records.origin.to_numpy(dtype="datetime64[ns]")
    for patient, ix in {"all": np.arange(len(records)), **records.groupby("patient_id").indices}.items():
        mask = (factors[ix] * strength[ix]) != 0.
        response_end = evidence.latest_response_end[ix][mask] if evidence is not None else np.array([], dtype="datetime64[ns]")
        age = (all_times[ix][mask] - response_end) / np.timedelta64(1, "m") if evidence is not None else np.array([])
        if (age < 0.).any() or not np.isfinite(age).all():
            raise AssertionError("An applied gate has unavailable evidence")
        yield {
            "experiment": name, "seed": seed, "patient_id": patient, "windows": len(ix), "applied_windows": int(mask.sum()),
            "mean_strength": float(strength[ix].mean()), "max_strength": float(strength[ix].max()),
            "mean_applied_factor": float(np.exp(factors[ix][mask] * strength[ix][mask]).mean()) if mask.any() else None,
            "min_evidence_age_minutes": float(age.min()) if len(age) else None,
        }


def validate():
    reference, config, provenance = benchmark()
    lock = read_lock(provenance)
    configure_torch(reference.original)
    data = load_research_data()
    validation, audit = phase55.load_validation(reference, data)
    previous = read_json(phase7.RESULTS / "validation_provenance.json")["validation"]
    if phase55.validation_digests(audit) != phase55.validation_digests(previous):
        raise ValueError("Adaptive validation did not reproduce the existing benchmark")
    prep = read_json(phase7.CONFIG)
    episode = meal_episodes(data.frame[data.frame.split.eq("validation")], "validation", prep)
    history, replay, futures, target = phase7.forecast_inputs(validation)
    patients = validation.records.groupby("patient_id").indices
    weights = np.full(len(replay), 70.)
    rows, physiology, application, scored_meals, parity = [], [], [], {}, {}
    for original in ("A0", "R3"):
        for seed in (42,) if original == "A0" else SEEDS:
            theta, _ = phase6.estimate_reference(original, seed, data, reference, history)
            parameters = {original: theta}
            if original == "R3":
                meal_theta, _ = phase6.estimate_reference(original, seed, data, reference, torch.from_numpy(episode.history))
                factors, evidence, scored_meals[str(seed)] = calibrated_inputs(
                    validation.records, episode, meal_theta, config, prep,
                )
                strength = {"G0": np.full(len(theta), config["g0"]["strength"])}
                for name, rule in lock["rules"].items():
                    strength[name] = rule_strength(rule, evidence[rule["days"]], config["g0"]["strength"])
                for name, scale in strength.items():
                    corrected = correct_gastric_time(theta, factors * scale, 1.)
                    original_columns = np.arange(7) != TG
                    np.testing.assert_array_equal(corrected[:, original_columns], theta[:, original_columns])
                    np.testing.assert_array_equal(corrected[scale == 0.], theta[scale == 0.])
                    parameters[name] = corrected
                    application.extend(application_rows(validation.records, name, seed, factors, scale,
                                                        evidence[lock["rules"][name]["days"]] if name in lock["rules"] else None))
            for scenario, controls in futures.items():
                negative_before = None
                for name, estimate in parameters.items():
                    prediction = phase6.native_forecast(replay, controls, estimate)
                    replica, _, negative = simulate_batch(replay, controls, estimate, weights)
                    np.testing.assert_allclose(prediction, replica, rtol=0., atol=.003)
                    parity[f"{name}_{seed}_{scenario}"] = float(np.max(np.abs(prediction - replica)))
                    if negative_before is None:
                        negative_before = negative
                    else:
                        np.testing.assert_array_equal(negative, negative_before)
                    rows.extend(curve_metric_rows(name, seed, scenario, prediction, target, validation.records))
                    physiology.extend(phase7.validity_rows(name, seed, scenario, prediction, negative, patients))
            print(f"Evaluated {original} seed {seed} and its locked variants on matched validation.", flush=True)
    write_json(RESULTS / "validation_provenance.json", {
        **provenance, "validation": audit, "selection_sha256": sha256(SELECTION),
        "eligible_meals": len(episode.records), "scored_meals_by_seed": scored_meals, "rk4_parity_max_mg_dl": parity,
    })
    from phase8_9_reporting import save_phase9
    save_phase9(pd.DataFrame(rows), pd.DataFrame(physiology), pd.DataFrame(application), config)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--screen", action="store_true")
    mode.add_argument("--validate", action="store_true")
    mode.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.screen:
        screen()
        return
    if args.validate:
        validate()
    from phase8_9_reporting import report_phase9
    report_phase9()


if __name__ == "__main__":
    main()
