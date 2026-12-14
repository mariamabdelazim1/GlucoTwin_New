#!/usr/bin/env python3
"""Execute Phase 1 sensitivity and practical-identifiability experiments."""

from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import torch


HERE = Path(__file__).resolve()
ROOT = HERE.parents[1]
PREDICTION = HERE.parents[3]
REPO = HERE.parents[5]
RESULTS = ROOT / "results"
FIGURES = ROOT / "figures"
LOGS = ROOT / "logs"
PHASE05_SCRIPTS = PREDICTION / "research/phase_0_5_baseline/scripts"
sys.path.insert(0, str(PHASE05_SCRIPTS))
sys.path.insert(0, str(PREDICTION))

import evaluate_baseline as phase05  # noqa: E402
from bolus_optimization.physiology import initialize_state, predict_from_state  # noqa: E402


PARAMS = list(phase05.adapter.PARAM_NAMES)
LOWER = np.asarray(phase05.adapter.LOWER, dtype=np.float32)
UPPER = np.asarray(phase05.adapter.UPPER, dtype=np.float32)
NOMINAL = np.asarray(phase05.adapter.NOMINAL, dtype=np.float32)
PERTURBATIONS = [-.20, -.10, -.05, -.01, .01, .05, .10, .20]
HORIZON_MINUTES = [5, 30, 60, 120, 240, 360, 720, 1440, 2880]
IDENT_HOURS = [2, 4, 6, 12, 24, 48]
IDENT_STEPS = [hours * 12 for hours in IDENT_HOURS]
CONDITIONS = [
    "fasting", "overnight", "fasting_or_overnight", "post_meal", "recent_bolus",
    "basal_dominated", "starting_low", "starting_normal", "starting_high",
    "basal_low", "basal_middle", "basal_high",
]
RESULT_LABEL = "Phase 1 isolated research simulation under the Phase 0.5 authorized dataset-hash override."


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2, default=str) + "\n", encoding="utf-8")


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=REPO, text=True).strip()


def episode_id(dataset, patient, origin) -> str:
    return f"{dataset}|{patient}|{pd.Timestamp(origin).isoformat()}"


def physiological_values(group: pd.DataFrame, start: int, stop: int, carbs: str) -> np.ndarray:
    return group.loc[start:stop - 1, ["basal_rate_u_per_hour", "bolus_u", carbs]].to_numpy(np.float32)


def classify_candidates(frame: pd.DataFrame) -> pd.DataFrame:
    rows = []
    eligible = frame[frame.split.isin(["development", "validation"])].copy()
    q1, q2 = eligible.basal_rate_u_per_hour.quantile([1/3, 2/3]).tolist()
    for (dataset, patient), group in eligible.groupby(["dataset", "patient_id"], sort=True):
        group = group.reset_index(drop=True)
        for index in np.arange(phase05.adapter.HISTORY, len(group) - 576, 24):
            used = group.iloc[index - phase05.adapter.HISTORY:index + 577]
            if not used.source_minute_count.eq(5).all():
                continue
            recent2 = group.iloc[index - 24:index]
            recent4 = group.iloc[index - 48:index]
            hour = int(group.timestamp.iloc[index].hour)
            glucose = float(group.cgm_mg_dl.iloc[index])
            basal = float(group.basal_rate_u_per_hour.iloc[index])
            fasting = bool(recent4.consumed_carbs_g.sum() == 0 and recent4.bolus_u.sum() == 0)
            labels = {
                "fasting": fasting,
                "overnight": 0 <= hour < 6,
                "fasting_or_overnight": fasting or 0 <= hour < 6,
                "post_meal": bool(recent2.consumed_carbs_g.sum() > 0),
                "recent_bolus": bool(recent2.bolus_u.sum() > 0),
                "basal_dominated": fasting,
                "starting_low": glucose < 70,
                "starting_normal": 70 <= glucose <= 180,
                "starting_high": glucose > 180,
                "basal_low": basal <= q1,
                "basal_middle": q1 < basal <= q2,
                "basal_high": basal > q2,
            }
            rows.append({
                "dataset": dataset, "patient_id": patient, "split": group.split.iloc[0],
                "origin": group.timestamp.iloc[index], "local_index": int(index),
                "starting_cgm_mg_dl": glucose, "origin_basal_u_per_hour": basal,
                "recent_2h_carbs_g": float(recent2.consumed_carbs_g.sum()),
                "recent_2h_bolus_u": float(recent2.bolus_u.sum()),
                "recent_4h_carbs_g": float(recent4.consumed_carbs_g.sum()),
                "recent_4h_bolus_u": float(recent4.bolus_u.sum()),
                **labels,
            })
    return pd.DataFrame(rows)


def select_episodes(candidates: pd.DataFrame, seed: int = 42, cap: int = 8) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    selected = []
    for (split, patient), group in candidates.groupby(["split", "patient_id"], sort=True):
        group = group.copy().reset_index(drop=True)
        group["tie"] = rng.random(len(group))
        uncovered = set(CONDITIONS)
        chosen = []
        while uncovered and len(chosen) < cap:
            available = group.drop(index=chosen)
            scores = available.apply(lambda row: sum(bool(row[name]) for name in uncovered), axis=1)
            best_score = scores.max()
            if best_score <= 0:
                break
            best = available.loc[scores[scores == best_score].index].sort_values("tie").index[0]
            chosen.append(best)
            uncovered -= {name for name in CONDITIONS if bool(group.loc[best, name])}
        if len(chosen) < cap:
            remaining = group.drop(index=chosen).sort_values("tie")
            chosen += remaining.index[:cap - len(chosen)].tolist()
        picked = group.loc[chosen].sort_values("origin").copy()
        picked["uncovered_conditions_for_patient"] = ";".join(sorted(uncovered))
        selected.append(picked.drop(columns="tie"))
    result = pd.concat(selected, ignore_index=True)
    result["episode_id"] = result.apply(lambda r: episode_id(r.dataset, r.patient_id, r.origin), axis=1)
    return result


def build_episode_arrays(frame: pd.DataFrame, selected: pd.DataFrame, loaded):
    histories, glucose_histories, replay_consumed, replay_announced = [], [], [], []
    future_consumed, future_announced, actual = [], [], []
    grouped = {(d, p): g.reset_index(drop=True) for (d, p), g in frame.groupby(["dataset", "patient_id"], sort=False)}
    for row in selected.itertuples():
        group = grouped[(row.dataset, row.patient_id)]; index = row.local_index
        histories.append(group.loc[index - 288:index, list(phase05.adapter.FEATURES)].to_numpy(np.float32))
        glucose_histories.append(group.cgm_mg_dl.iloc[index - 72:index + 1].to_numpy(np.float32))
        replay_consumed.append(physiological_values(group, index - 72, index, "consumed_carbs_g"))
        replay_announced.append(physiological_values(group, index - 72, index, "carbs_g"))
        future_consumed.append(physiological_values(group, index, index + 576, "consumed_carbs_g"))
        future_announced.append(physiological_values(group, index, index + 576, "carbs_g"))
        actual.append(group.cgm_mg_dl.iloc[index + 1:index + 577].to_numpy(np.float32))
    histories_t = torch.from_numpy(np.stack(histories))
    with torch.inference_mode():
        theta = phase05.adapter.predict_parameters(loaded, histories_t).numpy()
    arrays = {
        "histories": np.stack(histories), "glucose_histories": np.stack(glucose_histories),
        "replay_consumed": np.stack(replay_consumed), "replay_announced": np.stack(replay_announced),
        "future_consumed": np.stack(future_consumed), "future_announced": np.stack(future_announced),
        "actual": np.stack(actual), "theta": theta,
    }
    return arrays


@torch.inference_mode()
def simulate_candidates(arrays, episode_indexes: np.ndarray, theta: np.ndarray, mode: str,
                        future_kind: str = "consumed", batch_size: int = 512):
    outputs = np.full((len(theta), 576), np.nan, np.float32); failures = []
    for start in range(0, len(theta), batch_size):
        stop = min(start + batch_size, len(theta)); indexes = episode_indexes[start:stop]
        parameters = torch.from_numpy(theta[start:stop].astype(np.float32, copy=False))
        if mode == "recomputed_state":
            state = initialize_state(
                torch.from_numpy(arrays["glucose_histories"][indexes]),
                torch.from_numpy(arrays[f"replay_{future_kind}"][indexes]), parameters, 70.0, 5,
            )
            initial = state.state
            if not state.validity.all_valid:
                failures.extend(("initialization", start + f.candidate_index, f.reason) for f in state.validity.failures)
        elif mode == "fixed_state":
            initial = torch.from_numpy(arrays[f"base_state_{future_kind}"][indexes])
        else:
            raise ValueError(mode)
        result = predict_from_state(
            initial, parameters, torch.from_numpy(arrays[f"future_{future_kind}"][indexes]), 70.0, 5,
        )
        outputs[start:stop] = result.glucose_mg_dl.numpy()
        if not result.validity.all_valid:
            failures.extend(("forecast", start + f.candidate_index, f.reason) for f in result.validity.failures)
    return outputs, failures


def establish_baseline(arrays):
    count = len(arrays["theta"]); indexes = np.arange(count)
    for kind in ["consumed", "announced"]:
        with torch.inference_mode():
            state = initialize_state(
                torch.from_numpy(arrays["glucose_histories"]), torch.from_numpy(arrays[f"replay_{kind}"]),
                torch.from_numpy(arrays["theta"]), 70.0, 5,
            )
        if not state.validity.all_valid:
            raise RuntimeError(f"Baseline {kind} initialization failed: {state.validity.failures}")
        arrays[f"base_state_{kind}"] = state.state.numpy()
        prediction, failures = simulate_candidates(arrays, indexes, arrays["theta"], "fixed_state", kind)
        if failures or not np.isfinite(prediction).all():
            raise RuntimeError(f"Baseline {kind} forecast failed: {failures[:5]}")
        arrays[f"base_prediction_{kind}"] = prediction


def reproduce_native(arrays, loaded) -> dict:
    histories = torch.from_numpy(arrays["histories"])
    future = torch.from_numpy(arrays["future_announced"][:, :24])
    theta = torch.from_numpy(arrays["theta"])
    with torch.inference_mode():
        native = phase05.adapter.simulate(histories, future, theta, 70.0, 5).numpy()
    robust = arrays["base_prediction_announced"][:, :24]
    zero_repeat, failures = simulate_candidates(arrays, np.arange(len(theta)), arrays["theta"], "recomputed_state", "consumed")
    return {
        "native_vs_stateful_announced_max_abs_mg_dl": float(np.max(np.abs(native - robust))),
        "native_vs_stateful_announced_mean_abs_mg_dl": float(np.mean(np.abs(native - robust))),
        "zero_perturbation_repeat_max_abs_mg_dl": float(np.max(np.abs(zero_repeat - arrays["base_prediction_consumed"]))),
        "zero_perturbation_repeat_failures": failures,
        "tolerance_mg_dl": 0.0001,
        "passed": bool(np.max(np.abs(native - robust)) <= .0001 and np.max(np.abs(zero_repeat - arrays["base_prediction_consumed"])) <= .0001),
    }


def aggregate_change(base, changed, actual, mask, steps):
    b = base[mask, :steps]; c = changed[mask, :steps]; y = actual[mask, :steps]
    valid = np.isfinite(c).all(axis=1); b = b[valid]; c = c[valid]; y = y[valid]
    difference = c - b; endpoint = difference[:, -1]
    return {
        "episodes": int(len(c)), "excluded_invalid": int(mask.sum() - len(c)),
        "mean_absolute_change_mg_dl": float(np.abs(difference).mean()),
        "median_absolute_change_mg_dl": float(np.median(np.abs(difference))),
        "rmse_change_mg_dl": float(np.sqrt(np.mean(difference ** 2))),
        "maximum_absolute_change_mg_dl": float(np.abs(difference).max()),
        "p95_absolute_change_mg_dl": float(np.percentile(np.abs(difference), 95)),
        "signed_response_mg_dl": float(difference.mean()),
        "mean_endpoint_change_mg_dl": float(endpoint.mean()),
        "mean_absolute_endpoint_change_mg_dl": float(np.abs(endpoint).mean()),
        "cumulative_signed_change_mg_dl": float(difference.mean()),
        "baseline_mae_mg_dl": float(np.abs(b - y).mean()),
        "perturbed_mae_mg_dl": float(np.abs(c - y).mean()),
        "mae_change_mg_dl": float(np.abs(c - y).mean() - np.abs(b - y).mean()),
    }


def local_sensitivity(arrays, selected):
    base = arrays["base_prediction_consumed"]; actual = arrays["actual"]
    rows = []; cache = {}
    for mode in ["fixed_state", "recomputed_state"]:
        for parameter_index, parameter in enumerate(PARAMS):
            for delta in PERTURBATIONS:
                theta = arrays["theta"].copy(); requested = theta[:, parameter_index] * (1 + delta)
                valid = (requested >= LOWER[parameter_index]) & (requested <= UPPER[parameter_index])
                theta[valid, parameter_index] = requested[valid]
                changed = np.full_like(base, np.nan)
                if valid.any():
                    result, failures = simulate_candidates(arrays, np.flatnonzero(valid), theta[valid], mode, "consumed")
                    changed[valid] = result
                else:
                    failures = []
                if abs(delta) in (.01, .05):
                    cache[(mode, parameter_index, delta)] = changed
                for split in ["development", "validation"]:
                    mask = (selected.split.to_numpy() == split) & valid
                    for minutes in HORIZON_MINUTES:
                        record = aggregate_change(base, changed, actual, mask, minutes // 5)
                        rows.append({
                            "split": split, "initialization_mode": mode, "parameter": parameter,
                            "requested_perturbation_percent": delta * 100,
                            "actual_perturbation_percent_min": float(delta * 100) if mask.any() else math.nan,
                            "actual_perturbation_percent_max": float(delta * 100) if mask.any() else math.nan,
                            "out_of_bound_exclusions": int(((selected.split.to_numpy() == split) & ~valid).sum()),
                            "horizon_minutes": minutes, **record,
                        })
                print("local", mode, parameter, delta, flush=True)
    local = pd.DataFrame(rows); local.to_csv(RESULTS / "local_sensitivity.csv", index=False)
    return local, cache


def normalized_sensitivity(arrays, selected, cache):
    rows = []; jacobians = {}
    base = arrays["base_prediction_consumed"]
    for mode in ["fixed_state", "recomputed_state"]:
        for pct in [.01, .05]:
            denominator = math.log(1 + pct) - math.log(1 - pct)
            jac = np.stack([
                (cache[(mode, index, pct)] - cache[(mode, index, -pct)]) / denominator
                for index in range(7)
            ], axis=-1)
            jacobians[(mode, pct)] = jac
            for split in ["development", "validation"]:
                mask = selected.split.to_numpy() == split
                for parameter_index, parameter in enumerate(PARAMS):
                    for minutes in HORIZON_MINUTES:
                        steps = minutes // 5; values = jac[mask, :steps, parameter_index]
                        elasticity = values / np.maximum(np.abs(base[mask, :steps]), 20.0)
                        rows.append({
                            "split": split, "initialization_mode": mode, "difference_percent": pct * 100,
                            "parameter": parameter, "horizon_minutes": minutes,
                            "mean_abs_dg_dlogtheta": float(np.mean(np.abs(values))),
                            "median_abs_dg_dlogtheta": float(np.median(np.abs(values))),
                            "rmse_dg_dlogtheta": float(np.sqrt(np.mean(values ** 2))),
                            "signed_dg_dlogtheta": float(np.mean(values)),
                            "mean_abs_endpoint_dg_dlogtheta": float(np.mean(np.abs(values[:, -1]))),
                            "mean_abs_elasticity": float(np.mean(np.abs(elasticity))),
                            "episodes": int(mask.sum()),
                        })
    normalized = pd.DataFrame(rows)
    one = normalized[normalized.difference_percent == 1].rename(columns={"mean_abs_dg_dlogtheta": "sensitivity_1pct"})
    five = normalized[normalized.difference_percent == 5].rename(columns={"mean_abs_dg_dlogtheta": "sensitivity_5pct"})
    keys = ["split", "initialization_mode", "parameter", "horizon_minutes"]
    convergence = one[keys + ["sensitivity_1pct"]].merge(five[keys + ["sensitivity_5pct"]], on=keys)
    convergence["relative_difference"] = (convergence.sensitivity_5pct - convergence.sensitivity_1pct).abs() / convergence.sensitivity_1pct.clip(lower=1e-8)
    convergence.to_csv(RESULTS / "finite_difference_convergence.csv", index=False)
    normalized.to_csv(RESULTS / "normalized_sensitivity.csv", index=False)
    fixed = normalized[(normalized.difference_percent == 1) & (normalized.initialization_mode == "fixed_state")]
    recomputed = normalized[(normalized.difference_percent == 1) & (normalized.initialization_mode == "recomputed_state")]
    comparison = fixed.merge(recomputed, on=["split", "parameter", "horizon_minutes", "difference_percent"], suffixes=("_fixed", "_recomputed"))
    comparison["recomputed_minus_fixed"] = comparison.mean_abs_dg_dlogtheta_recomputed - comparison.mean_abs_dg_dlogtheta_fixed
    comparison["recomputed_to_fixed_ratio"] = comparison.mean_abs_dg_dlogtheta_recomputed / comparison.mean_abs_dg_dlogtheta_fixed.clip(lower=1e-8)
    comparison.to_csv(RESULTS / "initialization_sensitivity.csv", index=False)
    return normalized, comparison, jacobians


def condition_sensitivity(jacobian, selected):
    rows = []
    for split in ["development", "validation"]:
        split_mask = selected.split.to_numpy() == split
        for condition in CONDITIONS:
            mask = split_mask & selected[condition].to_numpy(bool)
            for parameter_index, parameter in enumerate(PARAMS):
                for minutes in HORIZON_MINUTES:
                    values = jacobian[mask, :minutes // 5, parameter_index]
                    rows.append({"split": split, "condition": condition, "parameter": parameter,
                                 "horizon_minutes": minutes, "episodes": int(mask.sum()),
                                 "mean_abs_dg_dlogtheta": float(np.mean(np.abs(values))) if len(values) else math.nan})
    result = pd.DataFrame(rows); result.to_csv(RESULTS / "condition_sensitivity.csv", index=False)
    return result


def dense_parameter_cache(frame, loaded):
    records, histories = [], []
    for (dataset, patient), group in frame[frame.split.isin(["development", "validation"])].groupby(["dataset", "patient_id"], sort=True):
        group = group.reset_index(drop=True); values = group[list(phase05.adapter.FEATURES)].to_numpy(np.float32)
        for index in np.arange(288, len(group) - 24, 24):
            if not group.iloc[index - 288:index + 25].source_minute_count.eq(5).all():
                continue
            histories.append(values[index - 288:index + 1]); records.append({"dataset": dataset, "patient_id": patient, "split": group.split.iloc[0], "origin": group.timestamp.iloc[index]})
    histories = np.stack(histories); values = []
    with torch.inference_mode():
        for start in range(0, len(histories), 4096):
            values.append(phase05.adapter.predict_parameters(loaded, torch.from_numpy(histories[start:start + 4096])).numpy())
    result = pd.concat([pd.DataFrame(records), pd.DataFrame(np.concatenate(values), columns=PARAMS)], axis=1)
    result.to_parquet(RESULTS / "dense_parameter_cache.parquet", index=False)
    return result


def parameter_correlations(dense):
    rows = []; dispersion = []
    for split, data in dense.groupby("split"):
        centered = data.copy(); centered[PARAMS] = data[PARAMS] - data.groupby("patient_id")[PARAMS].transform("mean")
        patient_means = data.groupby("patient_id")[PARAMS].mean()
        for scope, subject, source in [("all_episodes", "ALL", data), ("patient_centered", "ALL", centered), ("between_patient_means", "ALL", patient_means)]:
            for method in ["pearson", "spearman"]:
                matrix = source[PARAMS].corr(method=method)
                for left in PARAMS:
                    for right in PARAMS:
                        rows.append({"split": split, "scope": scope, "patient_id": subject, "method": method,
                                     "parameter_1": left, "parameter_2": right, "correlation": matrix.loc[left, right]})
        for patient, group in data.groupby("patient_id"):
            for method in ["pearson", "spearman"]:
                matrix = group[PARAMS].corr(method=method)
                for left in PARAMS:
                    for right in PARAMS:
                        rows.append({"split": split, "scope": "within_patient", "patient_id": patient, "method": method,
                                     "parameter_1": left, "parameter_2": right, "correlation": matrix.loc[left, right]})
            for parameter in PARAMS:
                dispersion.append({"split": split, "patient_id": patient, "parameter": parameter,
                                   "mean": group[parameter].mean(), "sd": group[parameter].std(ddof=1),
                                   "minimum": group[parameter].min(), "maximum": group[parameter].max(), "episodes": len(group)})
    result = pd.DataFrame(rows); result.to_csv(RESULTS / "parameter_correlations.csv", index=False)
    pd.DataFrame(dispersion).to_csv(RESULTS / "parameter_dispersion.csv", index=False)
    return result


def cosine_matrix(jacobian, mask, steps):
    matrix = jacobian[mask, :steps].reshape(-1, 7)
    norms = np.linalg.norm(matrix, axis=0); return matrix.T @ matrix / np.maximum(norms[:, None] * norms[None, :], 1e-12)


def identifiability(jacobian, selected):
    singular_rows, metric_rows, similarity_rows, info_rows, eigen_rows = [], [], [], [], []

    def analyze(matrix, split, scope, subject, hours):
        matrix = matrix[np.isfinite(matrix).all(axis=1)]
        scaled = matrix / (10.0 * math.sqrt(len(matrix)))
        _, singular, vt = np.linalg.svd(scaled, full_matrices=False)
        ratios = singular / max(singular[0], 1e-12)
        probabilities = singular ** 2 / max(np.sum(singular ** 2), 1e-24)
        entropy_rank = float(np.exp(-np.sum(probabilities * np.log(np.clip(probabilities, 1e-24, None)))))
        condition = float(singular[0] / max(singular[-1], 1e-12))
        weak = vt[-1]
        metric_rows.append({
            "split": split, "scope": scope, "subject": subject, "horizon_hours": hours,
            "observations": len(matrix), "rank_rel_1e_2": int((ratios > 1e-2).sum()),
            "rank_rel_1e_3": int((ratios > 1e-3).sum()), "rank_rel_1e_4": int((ratios > 1e-4).sum()),
            "entropy_effective_rank": entropy_rank, "condition_number": condition,
            "weakest_direction": ";".join(f"{p}:{v:+.4f}" for p, v in zip(PARAMS, weak)),
        })
        for index, value in enumerate(singular):
            singular_rows.append({"split": split, "scope": scope, "subject": subject, "horizon_hours": hours,
                                  "singular_index": index + 1, "singular_value": value, "relative_value": ratios[index]})
        fim = scaled.T @ scaled; eigval, eigvec = np.linalg.eigh(fim)
        for i, left in enumerate(PARAMS):
            for j, right in enumerate(PARAMS):
                info_rows.append({"split": split, "scope": scope, "subject": subject, "horizon_hours": hours,
                                  "parameter_1": left, "parameter_2": right, "information": fim[i, j]})
        for k in range(7):
            for i, parameter in enumerate(PARAMS):
                eigen_rows.append({"split": split, "scope": scope, "subject": subject, "horizon_hours": hours,
                                   "eigen_index_ascending": k + 1, "eigenvalue": eigval[k],
                                   "parameter": parameter, "eigenvector_loading": eigvec[i, k]})

    for split in ["development", "validation"]:
        split_mask = selected.split.to_numpy() == split
        for hours, steps in zip(IDENT_HOURS, IDENT_STEPS):
            for index in np.flatnonzero(split_mask):
                analyze(jacobian[index, :steps], split, "episode", selected.episode_id.iloc[index], hours)
            for patient in selected.loc[split_mask, "patient_id"].unique():
                mask = split_mask & (selected.patient_id.to_numpy() == patient)
                analyze(jacobian[mask, :steps].reshape(-1, 7), split, "patient_shared_log_correction", patient, hours)
            analyze(jacobian[split_mask, :steps].reshape(-1, 7), split, "pooled_shared_log_correction", "ALL", hours)
            cosine = cosine_matrix(jacobian, split_mask, steps)
            for i, left in enumerate(PARAMS):
                for j, right in enumerate(PARAMS):
                    similarity_rows.append({"split": split, "horizon_hours": hours, "parameter_1": left,
                                            "parameter_2": right, "cosine_similarity": cosine[i, j]})
    singular = pd.DataFrame(singular_rows); metrics = pd.DataFrame(metric_rows)
    similarity = pd.DataFrame(similarity_rows); information = pd.DataFrame(info_rows)
    singular.to_csv(RESULTS / "singular_values.csv", index=False)
    metrics.to_csv(RESULTS / "identifiability_metrics.csv", index=False)
    similarity.to_csv(RESULTS / "sensitivity_similarity.csv", index=False)
    information.to_csv(RESULTS / "information_matrix.csv", index=False)
    pd.DataFrame(eigen_rows).to_csv(RESULTS / "information_eigenvectors.csv", index=False)
    return singular, metrics, similarity, information


def compensation_experiments(arrays, selected, similarity):
    requested = [("f01", "si3"), ("egp0", "si2"), ("f01", "si2"), ("si1", "tmax_i"),
                 ("si2", "si3"), ("f01", "tmax_i")]
    dev48 = similarity[(similarity.split == "development") & (similarity.horizon_hours == 48)].copy()
    dev48 = dev48[dev48.parameter_1 < dev48.parameter_2]
    dev48["absolute"] = dev48.cosine_similarity.abs()
    for row in dev48.sort_values("absolute", ascending=False).itertuples():
        pair = (row.parameter_1, row.parameter_2)
        if pair not in requested and tuple(reversed(pair)) not in requested:
            requested.append(pair); break
    rows = []; grid = [-.2, -.1, 0, .1, .2]
    for split in ["development", "validation"]:
        representatives = selected[selected.split == split].groupby("patient_id", sort=True).head(1)
        indexes = representatives.index.to_numpy()
        for left, right in requested:
            candidate_theta = []; candidate_indexes = []; labels = []
            li, ri = PARAMS.index(left), PARAMS.index(right)
            for index in indexes:
                for dl in grid:
                    for dr in grid:
                        theta = arrays["theta"][index].copy(); theta[li] *= 1 + dl; theta[ri] *= 1 + dr
                        if (LOWER <= theta).all() and (theta <= UPPER).all():
                            candidate_theta.append(theta); candidate_indexes.append(index); labels.append((dl, dr))
            prediction, failures = simulate_candidates(arrays, np.asarray(candidate_indexes), np.asarray(candidate_theta), "recomputed_state", "consumed")
            for dl in grid:
                for dr in grid:
                    mask = np.array([item == (dl, dr) for item in labels]); idx = np.asarray(candidate_indexes)[mask]
                    pred = prediction[mask]; base = arrays["base_prediction_consumed"][idx]; actual = arrays["actual"][idx]
                    for hours in [2, 4, 24, 48]:
                        steps = hours * 12; diff = pred[:, :steps] - base[:, :steps]
                        rows.append({"split": split, "parameter_1": left, "parameter_2": right,
                                     "parameter_1_change_percent": dl * 100, "parameter_2_change_percent": dr * 100,
                                     "horizon_hours": hours, "episodes": len(pred),
                                     "trajectory_mean_abs_change_mg_dl": float(np.abs(diff).mean()),
                                     "trajectory_rmse_change_mg_dl": float(np.sqrt(np.mean(diff ** 2))),
                                     "baseline_mae_mg_dl": float(np.abs(base[:, :steps] - actual[:, :steps]).mean()),
                                     "perturbed_mae_mg_dl": float(np.abs(pred[:, :steps] - actual[:, :steps]).mean())})
            print("compensation", split, left, right, flush=True)
    result = pd.DataFrame(rows); result.to_csv(RESULTS / "parameter_compensation.csv", index=False)
    return result, requested


def morris_screening(arrays, selected):
    rng = np.random.default_rng(42); rows = []
    development_log = np.log(arrays["theta"][selected.split.to_numpy() == "development"])
    empirical_low = np.percentile(development_log, 5, axis=0)
    empirical_high = np.percentile(development_log, 95, axis=0)
    expansion = .25 * (empirical_high - empirical_low)
    broad_low = np.maximum(empirical_low - expansion, np.log(LOWER))
    broad_high = np.minimum(empirical_high + expansion, np.log(UPPER))
    for split in ["development", "validation"]:
        reps = selected[selected.split == split].groupby("patient_id", sort=True).head(1)
        for space in ["local", "broad"]:
            candidate_theta, candidate_indexes, descriptors = [], [], []
            for index in reps.index:
                if space == "local":
                    logbase = np.log(arrays["theta"][index]) + rng.uniform(-math.log(1.2), math.log(1.2), 7)
                    logbase = np.minimum(np.maximum(logbase, np.log(LOWER)), np.log(UPPER))
                    steps = np.full(7, math.log(1.1))
                else:
                    logbase = rng.uniform(broad_low, broad_high)
                    steps = .1 * (broad_high - broad_low)
                base = np.exp(logbase).astype(np.float32)
                candidate_theta.append(base); candidate_indexes.append(index); descriptors.append((index, "base", -1, 0.0))
                for p in range(7):
                    direction = 1 if logbase[p] + steps[p] <= math.log(UPPER[p]) else -1
                    changed = logbase.copy(); changed[p] += direction * steps[p]
                    candidate_theta.append(np.exp(changed).astype(np.float32)); candidate_indexes.append(index)
                    descriptors.append((index, "changed", p, direction * steps[p]))
            prediction, failures = simulate_candidates(arrays, np.asarray(candidate_indexes), np.asarray(candidate_theta), "recomputed_state", "consumed")
            cursor = 0
            effects = defaultdict(list)
            for _ in reps.index:
                base_pred = prediction[cursor]; cursor += 1
                for p in range(7):
                    changed = prediction[cursor]; _, _, _, logstep = descriptors[cursor]; cursor += 1
                    for hours in IDENT_HOURS:
                        steps_h = hours * 12
                        if np.isfinite(base_pred[:steps_h]).all() and np.isfinite(changed[:steps_h]).all():
                            effect = (changed[:steps_h].mean() - base_pred[:steps_h].mean()) / logstep
                            effects[(p, hours)].append(effect)
            for (p, hours), values in effects.items():
                values = np.asarray(values); half = values[:max(1, len(values) // 2)]
                rows.append({"split": split, "sampling_space": space, "parameter": PARAMS[p], "horizon_hours": hours,
                             "trajectories": len(values), "mu": float(values.mean()), "mu_star": float(np.abs(values).mean()),
                             "sigma": float(values.std(ddof=1)) if len(values) > 1 else 0.0,
                             "mu_star_first_half": float(np.abs(half).mean()),
                             "relative_half_to_full_change": float(abs(np.abs(half).mean() - np.abs(values).mean()) / max(np.abs(values).mean(), 1e-8)),
                             "failed_candidates": len(failures),
                             "sampling_low": float(np.exp(broad_low[p])) if space == "broad" else math.nan,
                             "sampling_high": float(np.exp(broad_high[p])) if space == "broad" else math.nan,
                             "full_bound_design_previously_failed": bool(space == "broad")})
    result = pd.DataFrame(rows); result.to_csv(RESULTS / "global_sensitivity.csv", index=False)
    return result


def classification_metrics(pred, actual, step):
    p = pred[:, step - 1]; y = actual[:, step - 1]
    result = {}
    for name, threshold, below in [("hypo", 70, True), ("hyper", 180, False)]:
        observed = y < threshold if below else y > threshold; predicted = p < threshold if below else p > threshold
        tp = int((observed & predicted).sum()); fp = int((~observed & predicted).sum()); fn = int((observed & ~predicted).sum())
        result[f"{name}_recall"] = tp / (tp + fn) if tp + fn else math.nan
        result[f"{name}_precision"] = tp / (tp + fp) if tp + fp else math.nan
    return result


def fixing_summary(prediction, arrays, selected, label, parameter, strategy):
    rows = []; patient_rows = []; base = arrays["base_prediction_consumed"]; actual = arrays["actual"]
    for split in ["development", "validation"]:
        split_mask = selected.split.to_numpy() == split
        for minutes in [5, 30, 60, 120, 240, 1440, 2880]:
            step = minutes // 5; valid = split_mask & np.isfinite(prediction[:, :step]).all(axis=1)
            pred = prediction[valid, :step]; b = base[valid, :step]; y = actual[valid, :step]
            base_mae = np.abs(b - y).mean(); changed_mae = np.abs(pred - y).mean()
            row = {"split": split, "parameter": parameter, "strategy": strategy, "label": label,
                   "horizon_minutes": minutes, "episodes": int(valid.sum()), "baseline_mae_mg_dl": base_mae,
                   "changed_mae_mg_dl": changed_mae, "mae_change_mg_dl": changed_mae - base_mae,
                   "prediction_bias_mg_dl": float((pred - y).mean()), **classification_metrics(pred, y, step)}
            deltas = []
            for patient in selected.loc[valid, "patient_id"].unique():
                patient_mask = valid & (selected.patient_id.to_numpy() == patient)
                delta = np.abs(prediction[patient_mask, :step] - actual[patient_mask, :step]).mean() - np.abs(base[patient_mask, :step] - actual[patient_mask, :step]).mean()
                patient_rows.append({"split": split, "patient_id": patient, "parameter": parameter, "strategy": strategy,
                                     "horizon_minutes": minutes, "mae_change_mg_dl": delta})
                deltas.append(delta)
            if deltas:
                rng = np.random.default_rng(42 + minutes); values = np.asarray(deltas)
                draws = values[rng.integers(0, len(values), size=(10000, len(values)))].mean(axis=1)
                row.update(patient_macro_delta_mae=float(values.mean()), patient_bootstrap_ci95_low=float(np.percentile(draws, 2.5)),
                           patient_bootstrap_ci95_high=float(np.percentile(draws, 97.5)))
            rows.append(row)
    return rows, patient_rows


def parameter_fixing(arrays, selected, dense):
    dev_median = dense[dense.split == "development"][PARAMS].median().to_numpy(np.float32)
    historical = np.full_like(arrays["theta"], np.nan)
    for index, row in selected.iterrows():
        earlier = dense[(dense.patient_id == row.patient_id) & (pd.to_datetime(dense.origin) < pd.Timestamp(row.origin))]
        if len(earlier) >= 10:
            historical[index] = earlier[PARAMS].median().to_numpy(np.float32)
    rows, patient_rows = [], []
    for p, parameter in enumerate(PARAMS):
        for strategy in ["nominal", "development_population_median", "patient_historical_median"]:
            theta = arrays["theta"].copy(); valid = np.ones(len(theta), bool)
            if strategy == "nominal": theta[:, p] = NOMINAL[p]
            elif strategy == "development_population_median": theta[:, p] = dev_median[p]
            else:
                valid = np.isfinite(historical[:, p]); theta[valid, p] = historical[valid, p]
            prediction = np.full_like(arrays["base_prediction_consumed"], np.nan)
            if valid.any():
                values, _ = simulate_candidates(arrays, np.flatnonzero(valid), theta[valid], "recomputed_state", "consumed")
                prediction[valid] = values
            aggregate, patients = fixing_summary(prediction, arrays, selected, strategy, parameter, strategy)
            rows += aggregate; patient_rows += patients
            print("fixing", parameter, strategy, flush=True)
    interim = pd.DataFrame(rows)
    dev = interim[(interim.split == "development") & (interim.strategy == "development_population_median")]
    selected_params = []
    for parameter in PARAMS:
        p120 = dev[(dev.parameter == parameter) & (dev.horizon_minutes == 120)].mae_change_mg_dl.iloc[0]
        p24 = dev[(dev.parameter == parameter) & (dev.horizon_minutes == 1440)].mae_change_mg_dl.iloc[0]
        if p120 <= .5 and p24 <= 1.0:
            selected_params.append(parameter)
    for strategy in ["combined_population_median", "combined_nominal"]:
        theta = arrays["theta"].copy()
        for parameter in selected_params:
            p = PARAMS.index(parameter); theta[:, p] = dev_median[p] if strategy.endswith("median") else NOMINAL[p]
        prediction, _ = simulate_candidates(arrays, np.arange(len(theta)), theta, "recomputed_state", "consumed")
        aggregate, patients = fixing_summary(prediction, arrays, selected, strategy, "combined:" + "+".join(selected_params), strategy)
        rows += aggregate; patient_rows += patients
    result = pd.DataFrame(rows); result.to_csv(RESULTS / "parameter_fixing_results.csv", index=False)
    pd.DataFrame(patient_rows).to_csv(RESULTS / "parameter_fixing_patient_results.csv", index=False)
    return result, selected_params, dev_median, historical


def grouping_experiments(arrays, selected, dev_median, historical):
    indices = [0, 1, 2]; rows = []
    for method in ["geometric_projection", "si2_anchor", "patient_historical_multiplier"]:
        theta = arrays["theta"].copy(); valid = np.ones(len(theta), bool)
        if method == "geometric_projection":
            multiplier = np.exp(np.mean(np.log(theta[:, indices] / dev_median[indices]), axis=1))
        elif method == "si2_anchor":
            multiplier = theta[:, 1] / dev_median[1]
        else:
            valid = np.isfinite(historical[:, indices]).all(axis=1)
            multiplier = np.full(len(theta), np.nan)
            multiplier[valid] = np.exp(np.mean(np.log(historical[valid][:, indices] / dev_median[indices]), axis=1))
        for parameter_index in indices:
            theta[valid, parameter_index] = dev_median[parameter_index] * multiplier[valid]
        in_bounds = ((theta >= LOWER) & (theta <= UPPER)).all(axis=1); valid &= in_bounds
        prediction = np.full_like(arrays["base_prediction_consumed"], np.nan)
        values, _ = simulate_candidates(arrays, np.flatnonzero(valid), theta[valid], "recomputed_state", "consumed")
        prediction[valid] = values
        aggregate, _ = fixing_summary(prediction, arrays, selected, method, "si1+si2+si3", method)
        rows += aggregate
    result = pd.DataFrame(rows); result.to_csv(RESULTS / "parameter_grouping_results.csv", index=False)
    return result


def autograd_crosscheck(arrays, selected):
    rows = []
    indexes = selected[selected.split == "development"].groupby("patient_id", sort=True).head(1).index[:3]
    for episode_index in indexes:
        history = torch.from_numpy(arrays["histories"][episode_index:episode_index + 1])
        future = torch.from_numpy(arrays["future_announced"][episode_index:episode_index + 1, :24])
        logtheta = torch.from_numpy(np.log(arrays["theta"][episode_index])).requires_grad_(True)
        def function(value):
            return phase05.adapter.simulate(history, future, value.exp().unsqueeze(0), 70.0, 5)[0]
        automatic = torch.autograd.functional.jacobian(function, logtheta).detach().numpy()
        plus, minus = [], []
        for p in range(7):
            high = arrays["theta"][episode_index].copy(); low = high.copy(); high[p] *= 1.01; low[p] *= .99
            with torch.no_grad():
                plus.append(phase05.adapter.simulate(history, future, torch.from_numpy(high).unsqueeze(0), 70.0, 5)[0].numpy())
                minus.append(phase05.adapter.simulate(history, future, torch.from_numpy(low).unsqueeze(0), 70.0, 5)[0].numpy())
        finite = (np.stack(plus, axis=-1) - np.stack(minus, axis=-1)) / (math.log(1.01) - math.log(.99))
        for p, parameter in enumerate(PARAMS):
            discrepancy = finite[:, p] - automatic[:, p]
            rows.append({"episode_id": selected.episode_id.iloc[episode_index], "parameter": parameter,
                         "mean_abs_autograd": float(np.abs(automatic[:, p]).mean()),
                         "mean_abs_finite_difference": float(np.abs(finite[:, p]).mean()),
                         "mean_abs_discrepancy": float(np.abs(discrepancy).mean()),
                         "maximum_abs_discrepancy": float(np.abs(discrepancy).max()),
                         "relative_mean_discrepancy": float(np.abs(discrepancy).mean() / max(np.abs(automatic[:, p]).mean(), 1e-8))})
    result = pd.DataFrame(rows); result.to_csv(RESULTS / "autograd_crosscheck.csv", index=False)
    return result


def make_figures(normalized, init_comparison, condition, correlations, similarity, singular, metrics,
                 information, compensation, global_sensitivity, fixing, selected, arrays):
    sns.set_theme(style="whitegrid", context="talk")
    def save(name): plt.tight_layout(); plt.savefig(FIGURES / name, dpi=300, bbox_inches="tight"); plt.close()
    order = PARAMS
    sens = normalized[(normalized.split == "development") & (normalized.initialization_mode == "recomputed_state") & (normalized.difference_percent == 1)]
    pivot = sens.pivot(index="parameter", columns="horizon_minutes", values="mean_abs_dg_dlogtheta").reindex(order)
    plt.figure(figsize=(12, 6)); sns.heatmap(pivot, cmap="mako", annot=True, fmt=".1f"); plt.ylabel("Parameter"); plt.xlabel("Horizon (minutes)"); save("parameter_sensitivity_heatmap.png")
    rank = sens[sens.horizon_minutes.isin([120, 240, 2880])]
    plt.figure(figsize=(11, 6)); sns.barplot(rank, x="parameter", y="mean_abs_dg_dlogtheta", hue="horizon_minutes", order=order); plt.ylabel("Mean |dG/dlogθ| (mg/dL)"); save("ranked_normalized_sensitivity.png")
    plt.figure(figsize=(11, 6)); sns.lineplot(sens, x="horizon_minutes", y="mean_abs_dg_dlogtheta", hue="parameter", hue_order=order, marker="o"); plt.xscale("log"); plt.ylabel("Mean |dG/dlogθ| (mg/dL)"); save("sensitivity_versus_time.png")
    comp = init_comparison[(init_comparison.split == "development") & (init_comparison.horizon_minutes.isin([120, 1440, 2880]))]
    plot = comp.melt(id_vars=["parameter", "horizon_minutes"], value_vars=["mean_abs_dg_dlogtheta_fixed", "mean_abs_dg_dlogtheta_recomputed"], var_name="mode", value_name="sensitivity")
    plt.figure(figsize=(12, 6)); sns.barplot(plot, x="parameter", y="sensitivity", hue="mode", order=order); plt.ylabel("Mean |dG/dlogθ|"); save("fixed_vs_recomputed_sensitivity.png")
    cp = condition[(condition.split == "development") & (condition.horizon_minutes == 120)].pivot(index="condition", columns="parameter", values="mean_abs_dg_dlogtheta")[order]
    plt.figure(figsize=(12, 7)); sns.heatmap(cp, cmap="rocket", annot=True, fmt=".1f"); save("condition_specific_sensitivity.png")
    corr = correlations[(correlations.split == "development") & (correlations.scope == "patient_centered") & (correlations.method == "pearson")].pivot(index="parameter_1", columns="parameter_2", values="correlation").loc[order, order]
    plt.figure(figsize=(8, 7)); sns.heatmap(corr, cmap="vlag", center=0, vmin=-1, vmax=1, annot=True, fmt=".2f", square=True); save("gru_parameter_correlation_heatmap.png")
    sim = similarity[(similarity.split == "development") & (similarity.horizon_hours == 24)].pivot(index="parameter_1", columns="parameter_2", values="cosine_similarity").loc[order, order]
    plt.figure(figsize=(8, 7)); sns.heatmap(sim, cmap="vlag", center=0, vmin=-1, vmax=1, annot=True, fmt=".2f", square=True); save("sensitivity_vector_similarity.png")
    sv = singular[(singular.split == "development") & (singular.scope == "pooled_shared_log_correction")]
    plt.figure(figsize=(9, 6)); sns.lineplot(sv, x="singular_index", y="relative_value", hue="horizon_hours", marker="o"); plt.yscale("log"); plt.ylabel("Relative singular value"); save("singular_value_spectrum.png")
    ranks = metrics[(metrics.split == "development") & (metrics.scope == "pooled_shared_log_correction")]
    plt.figure(figsize=(8, 5)); plt.plot(ranks.horizon_hours, ranks.rank_rel_1e_2, marker="o", label="1e-2"); plt.plot(ranks.horizon_hours, ranks.rank_rel_1e_3, marker="o", label="1e-3"); plt.plot(ranks.horizon_hours, ranks.rank_rel_1e_4, marker="o", label="1e-4"); plt.ylim(0, 7.5); plt.legend(); plt.ylabel("Effective rank"); plt.xlabel("Horizon (hours)"); save("effective_rank_across_horizons.png")
    fim = information[(information.split == "development") & (information.scope == "pooled_shared_log_correction") & (information.horizon_hours == 24)].pivot(index="parameter_1", columns="parameter_2", values="information").loc[order, order]
    normalized_fim = fim / np.sqrt(np.outer(np.diag(fim), np.diag(fim)))
    plt.figure(figsize=(8, 7)); sns.heatmap(normalized_fim, cmap="vlag", center=0, vmin=-1, vmax=1, annot=True, fmt=".2f", square=True); save("information_matrix_heatmap.png")
    pairs = compensation[(compensation.split == "development") & (compensation.horizon_hours == 24)][["parameter_1", "parameter_2"]].drop_duplicates().head(6)
    fig, axes = plt.subplots(2, 3, figsize=(16, 10));
    for ax, row in zip(axes.ravel(), pairs.itertuples()):
        data = compensation[(compensation.split == "development") & (compensation.horizon_hours == 24) & (compensation.parameter_1 == row.parameter_1) & (compensation.parameter_2 == row.parameter_2)]
        grid = data.pivot(index="parameter_2_change_percent", columns="parameter_1_change_percent", values="trajectory_mean_abs_change_mg_dl")
        sns.heatmap(grid, ax=ax, cmap="viridis", annot=True, fmt=".1f", cbar=False); ax.set_title(f"{row.parameter_1} vs {row.parameter_2}")
    plt.tight_layout(); fig.savefig(FIGURES / "parameter_compensation_contours.png", dpi=300, bbox_inches="tight"); plt.close(fig)
    glob = global_sensitivity[(global_sensitivity.split == "development") & (global_sensitivity.horizon_hours == 24)]
    plt.figure(figsize=(11, 6)); sns.barplot(glob, x="parameter", y="mu_star", hue="sampling_space", order=order); plt.ylabel("Morris-style μ* (mg/dL per log unit)"); save("global_sensitivity_results.png")
    fix = fixing[(fixing.split == "development") & (fixing.strategy == "development_population_median") & (fixing.parameter.isin(order))].pivot(index="parameter", columns="horizon_minutes", values="mae_change_mg_dl").reindex(order)
    plt.figure(figsize=(11, 6)); sns.heatmap(fix, cmap="vlag", center=0, annot=True, fmt=".2f"); save("parameter_fixing_ablation.png")
    short = sens[sens.horizon_minutes == 120].set_index("parameter").mean_abs_dg_dlogtheta
    long = sens[sens.horizon_minutes == 2880].set_index("parameter").mean_abs_dg_dlogtheta
    plt.figure(figsize=(8, 6)); plt.scatter(short, long)
    for parameter in order: plt.annotate(parameter, (short[parameter], long[parameter]))
    plt.xlabel("120-min sensitivity"); plt.ylabel("48-h sensitivity"); save("short_vs_long_importance.png")
    index = selected[selected.split == "development"].index[0]; theta = arrays["theta"][index:index + 1]
    source = []
    for parameter in order:
        p = order.index(parameter)
        for delta in [-.2, 0, .2]:
            changed = theta.copy(); changed[:, p] *= 1 + delta
            pred, _ = simulate_candidates(arrays, np.array([index]), changed, "recomputed_state", "consumed")
            for step in range(576): source.append({"parameter": parameter, "change_percent": delta * 100, "horizon_hours": (step + 1) / 12, "glucose_mg_dl": pred[0, step]})
    source = pd.DataFrame(source); source.to_csv(RESULTS / "representative_perturbation_trajectories.csv", index=False)
    plt.figure(figsize=(12, 7)); sns.lineplot(source[source.parameter.isin(["si2", "tmax_g", "egp0"])], x="horizon_hours", y="glucose_mg_dl", hue="parameter", style="change_percent"); save("representative_perturbation_trajectories.png")


def main():
    started = time.time(); RESULTS.mkdir(parents=True, exist_ok=True); FIGURES.mkdir(parents=True, exist_ok=True); LOGS.mkdir(parents=True, exist_ok=True)
    np.random.seed(42); torch.manual_seed(42); torch.set_num_threads(1)
    loaded, strict_error = phase05.authorized_load(); frame, compatibility = phase05.load_and_validate(loaded, strict_error)
    frame = frame[frame.split.isin(["development", "validation"])].copy()
    candidates = classify_candidates(frame); selected = select_episodes(candidates)
    candidates.to_parquet(RESULTS / "eligible_episode_candidates.parquet", index=False)
    selected.to_csv(RESULTS / "selected_episodes.csv", index=False)
    arrays = build_episode_arrays(frame, selected, loaded); establish_baseline(arrays)
    reproduction = reproduce_native(arrays, loaded); write_json(RESULTS / "reproduction_check.json", reproduction)
    if not reproduction["passed"]:
        raise RuntimeError(f"Baseline reproduction failed: {reproduction}")
    np.savez_compressed(RESULTS / "reference_cache.npz", **arrays)
    local, cache = local_sensitivity(arrays, selected)
    normalized, init_comparison, jacobians = normalized_sensitivity(arrays, selected, cache)
    jacobian = jacobians[("recomputed_state", .01)]
    np.savez_compressed(RESULTS / "jacobians.npz", fixed=jacobians[("fixed_state", .01)], recomputed=jacobian)
    condition = condition_sensitivity(jacobian, selected)
    dense = dense_parameter_cache(frame, loaded); correlations = parameter_correlations(dense)
    singular, ident_metrics, similarity, information = identifiability(jacobian, selected)
    compensation, pairs = compensation_experiments(arrays, selected, similarity)
    global_sensitivity = morris_screening(arrays, selected)
    fixing, fixed_subset, dev_median, historical = parameter_fixing(arrays, selected, dense)
    grouping = grouping_experiments(arrays, selected, dev_median, historical)
    autograd = autograd_crosscheck(arrays, selected)
    make_figures(normalized, init_comparison, condition, correlations, similarity, singular, ident_metrics,
                 information, compensation, global_sensitivity, fixing, selected, arrays)
    condition_counts = []
    for split in ["development", "validation"]:
        for condition_name in CONDITIONS:
            condition_counts.append({"split": split, "condition": condition_name,
                                     "eligible_candidates": int(candidates[candidates.split == split][condition_name].sum()),
                                     "selected_episodes": int(selected[selected.split == split][condition_name].sum()),
                                     "patients_covered": int(selected[(selected.split == split) & selected[condition_name]].patient_id.nunique())})
    pd.DataFrame(condition_counts).to_csv(RESULTS / "condition_sample_counts.csv", index=False)
    manifest = {
        "result_label": RESULT_LABEL, "seed": 42, "repository_commit": git("rev-parse", "HEAD"),
        "checkpoint_sha256": loaded.checkpoint_sha256, "expected_dataset_sha256": phase05.EXPECTED_DATASET_SHA,
        "actual_dataset_sha256": phase05.sha256(phase05.DATASET), "splits_used": ["development", "validation"],
        "test_rows_used": 0, "selected_episode_count": len(selected),
        "selected_by_split": selected.split.value_counts().to_dict(),
        "selected_by_patient": [
            {"split": split, "patient_id": patient, "episodes": int(count)}
            for (split, patient), count in selected.groupby(["split", "patient_id"]).size().items()
        ],
        "selection_file": "results/selected_episodes.csv", "candidate_file": "results/eligible_episode_candidates.parquet",
        "condition_definitions": {
            "fasting": "no consumed carbohydrate or bolus in preceding 4h", "overnight": "origin hour 00:00-05:59",
            "post_meal": "consumed carbohydrate >0 in preceding 2h", "recent_bolus": "bolus >0 in preceding 2h",
            "basal_dominated": "same operational criterion as fasting", "starting_low": "origin CGM <70",
            "starting_normal": "origin CGM 70-180 inclusive", "starting_high": "origin CGM >180",
            "basal_low_middle_high": "origin basal rate split by development+validation tertiles",
        },
        "patient_balance": "at most eight greedily condition-covering episodes per patient; deterministic random tie breaks",
        "future_contract": "recorded basal, bolus, consumed carbohydrate; no future CGM correction or parameter refresh",
        "fixed_subset_selected_on_development": fixed_subset, "compensation_pairs": pairs,
    }
    write_json(ROOT / "benchmark_manifest.json", manifest)
    summary = {
        "status": "complete", "result_label": RESULT_LABEL, "elapsed_seconds": time.time() - started,
        "reproduction": reproduction, "selected_episodes": len(selected), "development_episodes": int((selected.split == "development").sum()),
        "validation_episodes": int((selected.split == "validation").sum()), "test_episodes": 0,
        "fixed_subset_selected_on_development": fixed_subset, "compensation_pairs": pairs,
        "sobol_status": "not_run; Morris-style screening prioritized; independent-input Sobol would not represent correlated GRU outputs",
        "failures_or_limitations": ["No calibrated measurement-noise model", "Overlapping temporal observations remain correlated",
                                    "Global screening uses one base point per patient", "Inference-time fixing does not represent retraining"],
    }
    write_json(RESULTS / "phase_1_summary.json", summary)
    write_json(ROOT / "environment.json", {"python": sys.version, "executable": sys.executable, "torch": torch.__version__,
        "numpy": np.__version__, "pandas": pd.__version__, "platform": platform.platform(), "machine": platform.machine(),
        "cpu_count": os.cpu_count(), "git_branch": git("branch", "--show-current"), "git_commit": git("rev-parse", "HEAD"),
        "git_status_at_execution": git("status", "--short", "--branch")})
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
