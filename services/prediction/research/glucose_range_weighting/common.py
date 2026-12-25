"""Shared, research-only infrastructure for glucose-range weighting."""
from __future__ import annotations

import ast
import copy
import hashlib
import json
import math
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping

import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset


HERE = Path(__file__).resolve()
ROOT = HERE.parent
PREDICTION = HERE.parents[2]
REPO = HERE.parents[4]
OUTPUTS = ROOT / "outputs"
CHECKPOINTS = OUTPUTS / "checkpoints"
PREDICTIONS = OUTPUTS / "predictions"
FIGURES = ROOT / "figures"
for directory in (OUTPUTS, CHECKPOINTS, PREDICTIONS, FIGURES):
    directory.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(PREDICTION))
import final_model_adapter as adapter  # noqa: E402
import optimize  # noqa: E402


CONFIG_PATH = ROOT / "experiment_config.json"
DATASET = PREDICTION / "model_ready_5min.parquet"
BASELINE = PREDICTION / "baseline/model.pt"
EXPECTED_CHECKPOINT_SHA = "0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac"
EXPECTED_DATASET_SHA = "95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d"
AUTHORIZED_DATASET_SHA = "21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017"
MODEL_SOURCE_SHA = "7b2dfb7850b846ae8c480cccf58b968ea4e54a8953d5b7a66aaaea808dbe9c28"
FEATURES = list(optimize.FEATURES)
INDEPENDENT_SPLIT = "independent"
HORIZON_INDEX = {30: 5, 60: 11, 120: 23}
RANGES = ("low", "normal", "high")
BASE_RANGE_WEIGHTS = {"low": 1.0, "normal": 1.0, "high": 2.0}


def sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: str | Path):
    return json.loads(Path(path).read_text())


def write_json(path: str | Path, value) -> None:
    Path(path).write_text(json.dumps(value, indent=2, default=_json_default, allow_nan=False) + "\n")


def _json_default(value):
    if isinstance(value, (np.integer, np.floating)):
        value = value.item()
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return value
    if isinstance(value, (pd.Timestamp, Path)):
        return str(value)
    raise TypeError(type(value).__name__)


def seed_all(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True, warn_only=True)


def range_masks(target) -> dict[str, torch.Tensor | np.ndarray]:
    low = target < 70
    high = target > 180
    return {"low": low, "normal": ~(low | high), "high": high}


def range_labels(target: np.ndarray) -> np.ndarray:
    target = np.asarray(target)
    return np.where(target < 70, "low", np.where(target > 180, "high", "normal"))


def range_weight_tensor(
    target: torch.Tensor,
    multipliers: Mapping[str, float],
    *,
    include_existing: bool = True,
) -> torch.Tensor:
    masks = range_masks(target)
    result = torch.ones_like(target)
    for name in RANGES:
        effective = float(multipliers[name])
        if include_existing:
            effective *= BASE_RANGE_WEIGHTS[name]
        result = torch.where(masks[name], torch.as_tensor(effective, device=target.device, dtype=target.dtype), result)
    return result


def pointwise_forecast_loss(prediction: torch.Tensor, target: torch.Tensor) -> torch.Tensor:
    """Preserved parent pointwise squared-plus-Huber objective."""
    error = (prediction - target) / 50.0
    return 0.5 * error.square() + 0.5 * nn.functional.smooth_l1_loss(
        prediction / 50.0, target / 50.0, beta=1.0, reduction="none"
    )


def weighted_forecast_loss(
    prediction: torch.Tensor,
    target: torch.Tensor,
    multipliers: Mapping[str, float],
) -> torch.Tensor:
    weights = range_weight_tensor(target, multipliers, include_existing=True)
    horizon = torch.ones(target.shape[-1], device=target.device, dtype=target.dtype)
    combined = weights * horizon
    return (combined * pointwise_forecast_loss(prediction, target)).sum() / combined.sum().clamp_min(1e-8)


def parameter_prior(theta: torch.Tensor) -> torch.Tensor:
    nominal = torch.as_tensor(optimize.NOMINAL, device=theta.device, dtype=theta.dtype)
    return 1e-4 * torch.log(theta / nominal).square().mean()


def research_loss(
    prediction: torch.Tensor,
    target: torch.Tensor,
    theta: torch.Tensor,
    multipliers: Mapping[str, float],
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    forecast = weighted_forecast_loss(prediction, target, multipliers)
    prior = parameter_prior(theta)
    return forecast + prior, forecast, prior


@dataclass
class ResearchData:
    final: adapter.FinalModel
    frame: pd.DataFrame
    compatibility: dict


def _checkpoint_split_map(checkpoint: Mapping) -> dict[tuple[str, str], str]:
    return {tuple(ast.literal_eval(key)): value for key, value in checkpoint["patient_splits"].items()}


def verify_research_assets() -> tuple[adapter.FinalModel, str]:
    """Verify the existing exact mismatch authorization without reading patient rows."""
    final = adapter.load_final_model(BASELINE)
    strict_error = None
    try:
        adapter.verify_dataset(DATASET, final.checkpoint)
    except ValueError as exc:
        strict_error = str(exc)
    if strict_error is None:
        raise ValueError("Expected the protected verifier to reject the exploratory dataset")
    if final.checkpoint_sha256 != EXPECTED_CHECKPOINT_SHA or sha256(BASELINE) != EXPECTED_CHECKPOINT_SHA:
        raise ValueError("Baseline checkpoint identity changed")
    if final.checkpoint["data_sha256"] != EXPECTED_DATASET_SHA:
        raise ValueError("Checkpoint dataset provenance changed")
    if sha256(DATASET) != AUTHORIZED_DATASET_SHA:
        raise ValueError("Available dataset is not the one authorized for this research experiment")
    if sha256(PREDICTION / "optimize.py") != MODEL_SOURCE_SHA:
        raise ValueError("Protected model source identity changed")

    return final, strict_error


def load_research_data() -> ResearchData:
    """Load development/validation only under one exact, local override."""
    final, strict_error = verify_research_assets()
    frame = pd.read_parquet(DATASET, filters=[("split", "in", ["development", "validation"])])
    frame["timestamp"] = pd.to_datetime(frame["timestamp"])
    required = [
        "dataset", "patient_id", "split", "timestamp", *FEATURES,
        "consumed_carbs_g", "source_minute_count", "cgm_measurement_timestamp",
    ]
    missing = sorted(set(required).difference(frame.columns))
    if missing:
        raise ValueError(f"Missing research columns: {missing}")
    if frame[required].isna().any().any():
        raise ValueError("Missing development/validation values")
    numeric = FEATURES + ["consumed_carbs_g"]
    if not np.isfinite(frame[numeric].to_numpy()).all():
        raise ValueError("Nonfinite development/validation values")
    if (frame[["basal_rate_u_per_hour", "bolus_u", "carbs_g", "consumed_carbs_g"]] < 0).any().any():
        raise ValueError("Negative therapy or carbohydrate value")
    if (frame.cgm_mg_dl <= 0).any():
        raise ValueError("Nonpositive CGM")
    frame = frame.sort_values(["dataset", "patient_id", "timestamp"]).reset_index(drop=True)
    if frame.duplicated(["dataset", "patient_id", "timestamp"]).any():
        raise ValueError("Duplicate timestamps")
    gaps = frame.groupby(["dataset", "patient_id"]).timestamp.diff().dropna()
    if (gaps != pd.Timedelta(minutes=5)).any():
        raise ValueError("Non-five-minute timestamp gap")
    observed = {
        (row.dataset, row.patient_id): row.split
        for row in frame[["dataset", "patient_id", "split"]].drop_duplicates().itertuples()
    }
    expected = {key: value for key, value in _checkpoint_split_map(final.checkpoint).items() if value != "testing"}
    if observed != expected:
        raise ValueError("Development/validation patient splits differ from checkpoint")
    overlap = set(frame.loc[frame.split == "development", "patient_id"]) & set(
        frame.loc[frame.split == "validation", "patient_id"]
    )
    if overlap:
        raise ValueError(f"Patient split overlap: {sorted(overlap)}")
    compatibility = {
        "result_label": "exploratory_dataset_hash_override",
        "strict_production_verification": "rejected_as_expected",
        "strict_error": strict_error,
        "override_scope": "only expected 95b201... to actual 21e9fd... dataset SHA-256 pair",
        "checkpoint_sha256": final.checkpoint_sha256,
        "expected_dataset_sha256": EXPECTED_DATASET_SHA,
        "actual_dataset_sha256": sha256(DATASET),
        "loaded_splits": sorted(frame.split.unique()),
        "testing_rows_loaded": False,
        "rows": int(len(frame)),
        "patient_counts": {k: int(v) for k, v in frame.groupby("split").patient_id.nunique().items()},
        "partial_source_intervals": int((frame.source_minute_count != 5).sum()),
        "feature_order": FEATURES,
        "timestamp_spacing_minutes": 5,
        "split_map_matches_checkpoint": True,
    }
    return ResearchData(final, frame, compatibility)


def build_model(final: adapter.FinalModel) -> nn.Module:
    state = final.checkpoint["state_dict"]
    model = optimize.ParameterGRU(
        state["mean"], state["scale"], recent_raw=bool(final.checkpoint["config"].get("recent_raw", False))
    )
    model.load_state_dict(copy.deepcopy(state), strict=True)
    model.requires_grad_(True)
    return model


@dataclass
class WindowBundle:
    dataset: TensorDataset
    records: pd.DataFrame
    exclusions: pd.DataFrame


def _last_event(values: np.ndarray, index: int, column: int) -> tuple[float, float]:
    start = max(0, index - optimize.HISTORY)
    positions = np.flatnonzero(values[start:index + 1, column] > 0)
    if not len(positions):
        return math.inf, 0.0
    absolute = start + int(positions[-1])
    return float((index - absolute) * 5), float(values[absolute, column])


def build_windows(frame: pd.DataFrame, split: str, *, stride: int = 24, segment_column: str | None = None) -> WindowBundle:
    histories: list[np.ndarray] = []
    known_inputs: list[np.ndarray] = []
    targets: list[np.ndarray] = []
    records: list[dict] = []
    exclusions: list[dict] = []
    selected = frame[frame.split == split]
    if selected.empty:
        raise ValueError(f"Split {split!r} is not loaded")
    keys = ["dataset", "patient_id"] + ([segment_column] if segment_column else [])
    for (dataset, patient, *segment), group in selected.groupby(keys, sort=True):
        group = group.reset_index(drop=True)
        values = group[FEATURES].to_numpy(np.float32)
        for index in range(optimize.HISTORY, len(group) - optimize.HORIZON, stride):
            used = group.iloc[index - optimize.HISTORY:index + optimize.HORIZON + 1]
            if not used.source_minute_count.eq(5).all():
                exclusions.append({
                    "dataset": dataset, "patient_id": patient,
                    "origin": group.timestamp.iloc[index], "reason": "partial_source_interval",
                })
                continue
            history = values[index - optimize.HISTORY:index + 1]
            future = values[index:index + optimize.HORIZON, 1:]
            target = values[index + 1:index + optimize.HORIZON + 1, 0]
            if history.shape != (289, 4) or future.shape != (24, 3) or target.shape != (24,):
                raise AssertionError("Window construction shape failure")
            meal_minutes, meal_size = _last_event(values, index, 3)
            bolus_minutes, bolus_size = _last_event(values, index, 2)
            histories.append(history)
            known_inputs.append(future)
            targets.append(target)
            records.append({
                "dataset": str(dataset), "patient_id": str(patient), "split": split,
                "origin": group.timestamp.iloc[index], "local_index": index,
                "origin_glucose_mg_dl": float(values[index, 0]),
                "recent_slope_mg_dl_min": float((values[index, 0] - values[index - 3, 0]) / 15.0),
                "minutes_since_last_meal": meal_minutes, "last_meal_size_g": meal_size,
                "minutes_since_last_bolus": bolus_minutes, "last_bolus_size_u": bolus_size,
                "future_meal_120m_g": float(future[:, 2].sum()),
                "future_bolus_120m_u": float(future[:, 1].sum()),
            })
    if not histories:
        raise ValueError(f"No eligible windows for {split}")
    tensors = TensorDataset(*[
        torch.from_numpy(np.stack(items)) for items in (histories, known_inputs, targets)
    ])
    return WindowBundle(tensors, pd.DataFrame(records), pd.DataFrame(exclusions))


def deployment_inputs(known: torch.Tensor) -> torch.Tensor:
    """Existing deployment protocol: scheduled basal, only origin-known events."""
    result = known.clone()
    result[:, 1:, 1:] = 0.0
    return result


@torch.inference_mode()
def predict_dataset(
    model: nn.Module,
    dataset: TensorDataset,
    *,
    scenario: str,
    batch_size: int = 2048,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    model.eval()
    predictions, targets, parameters = [], [], []
    for history, known, target in DataLoader(dataset, batch_size=batch_size, shuffle=False):
        future = known if scenario == "known_inputs" else deployment_inputs(known)
        theta = model(history)
        prediction = optimize.simulate(history, future, theta, 70.0, 5)
        if not torch.isfinite(prediction).all() or not torch.isfinite(theta).all():
            raise RuntimeError("Nonfinite model output")
        if (prediction <= 0).any():
            raise RuntimeError("Nonpositive glucose prediction")
        lower = torch.as_tensor(optimize.LOWER, dtype=theta.dtype)
        upper = torch.as_tensor(optimize.UPPER, dtype=theta.dtype)
        if ((theta < lower) | (theta > upper)).any():
            raise RuntimeError("Physiological parameter bound violation")
        predictions.append(prediction.cpu().numpy())
        targets.append(target.cpu().numpy())
        parameters.append(theta.cpu().numpy())
    return np.concatenate(predictions), np.concatenate(targets), np.concatenate(parameters)


def threshold_correct(prediction: np.ndarray, target: np.ndarray) -> np.ndarray:
    error = np.abs(np.asarray(prediction) - np.asarray(target))
    threshold = np.where(np.asarray(target) > 180, 30.0, 22.0)
    return error < threshold


def safe_ratio(numerator: int | float, denominator: int | float):
    return float(numerator / denominator) if denominator else None


def regression_metrics(prediction: np.ndarray, target: np.ndarray) -> dict:
    prediction = np.asarray(prediction, dtype=np.float64).reshape(-1)
    target = np.asarray(target, dtype=np.float64).reshape(-1)
    if prediction.shape != target.shape or not len(target):
        raise ValueError("Metric arrays must be nonempty and have equal shapes")
    error = prediction - target
    absolute = np.abs(error)
    masks = range_masks(target)
    result = {
        "n": int(len(target)), "mae": float(absolute.mean()),
        "rmse": float(np.sqrt(np.mean(np.square(error)))),
        "threshold_accuracy": float(threshold_correct(prediction, target).mean()),
        "bias": float(error.mean()), "median_absolute_error": float(np.median(absolute)),
        "p90_absolute_error": float(np.quantile(absolute, 0.90)),
        "p95_absolute_error": float(np.quantile(absolute, 0.95)),
        "severe_low_n": int((target < 54).sum()), "extreme_high_n": int((target > 250).sum()),
        "nonfinite_prediction_n": int((~np.isfinite(prediction)).sum()),
    }
    for name in RANGES:
        mask = np.asarray(masks[name])
        result[f"{name}_n"] = int(mask.sum())
        result[f"{name}_mae"] = float(absolute[mask].mean()) if mask.any() else None
        result[f"{name}_rmse"] = float(np.sqrt(np.mean(np.square(error[mask])))) if mask.any() else None
        result[f"{name}_threshold_accuracy"] = float(threshold_correct(prediction[mask], target[mask]).mean()) if mask.any() else None
        result[f"{name}_bias"] = float(error[mask].mean()) if mask.any() else None
    available_mae = [result[f"{name}_mae"] for name in RANGES if result[f"{name}_mae"] is not None]
    available_accuracy = [result[f"{name}_threshold_accuracy"] for name in RANGES if result[f"{name}_threshold_accuracy"] is not None]
    result["balanced_mae"] = float(np.mean(available_mae)) if len(available_mae) == len(RANGES) else None
    result["balanced_threshold_accuracy"] = float(np.mean(available_accuracy)) if len(available_accuracy) == len(RANGES) else None
    return result


def detection_metrics(prediction: np.ndarray, target: np.ndarray, event: str) -> dict:
    prediction = np.asarray(prediction).reshape(-1)
    target = np.asarray(target).reshape(-1)
    compare, limit = {
        "low": (np.less, 70),
        "high": (np.greater, 180),
        "severe_low": (np.less, 54),
        "extreme_high": (np.greater, 250),
    }[event]
    actual = compare(target, limit)
    called = compare(prediction, limit)
    tp = int((actual & called).sum())
    tn = int((~actual & ~called).sum())
    fp = int((~actual & called).sum())
    fn = int((actual & ~called).sum())
    return {
        "event": event, "tp": tp, "tn": tn, "fp": fp, "fn": fn,
        "precision": safe_ratio(tp, tp + fp), "recall": safe_ratio(tp, tp + fn),
        "specificity": safe_ratio(tn, tn + fp), "f1": safe_ratio(2 * tp, 2 * tp + fp + fn),
        "false_positive_rate": safe_ratio(fp, fp + tn),
        "false_negative_rate": safe_ratio(fn, fn + tp),
        "missed_readings": fn, "false_alarms": fp,
    }


def endpoint_arrays(prediction: np.ndarray, target: np.ndarray, horizon: int) -> tuple[np.ndarray, np.ndarray]:
    index = HORIZON_INDEX[horizon]
    return np.asarray(prediction)[:, index], np.asarray(target)[:, index]


def first_hour_balanced_mae(prediction: np.ndarray, target: np.ndarray) -> float:
    return float(regression_metrics(prediction[:, :12], target[:, :12])["balanced_mae"])


def patient_macro_metrics(prediction: np.ndarray, target: np.ndarray, records: pd.DataFrame) -> dict:
    rows = []
    for patient, indexes in records.groupby("patient_id").groups.items():
        rows.append({"patient_id": patient, **regression_metrics(prediction[list(indexes)], target[list(indexes)])})
    table = pd.DataFrame(rows)
    numeric = [column for column in table if column != "patient_id" and pd.api.types.is_numeric_dtype(table[column])]
    return {column: float(table[column].mean()) for column in numeric}


def bootstrap_patient_mean(values: Mapping[str, float], *, seed: int, samples: int = 10000) -> tuple[float, float]:
    array = np.asarray(list(values.values()), dtype=np.float64)
    rng = np.random.default_rng(seed)
    means = array[rng.integers(0, len(array), size=(samples, len(array)))].mean(axis=1)
    return float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))


def effective_weights(multipliers: Mapping[str, float]) -> dict[str, float]:
    return {name: float(multipliers[name]) * BASE_RANGE_WEIGHTS[name] for name in RANGES}
