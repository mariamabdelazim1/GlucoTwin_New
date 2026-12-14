"""Shared Phase 2 research infrastructure. No production imports depend on this file."""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import random
import sys
import time

import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.utils.data import DataLoader, Subset, TensorDataset

HERE = Path(__file__).resolve()
ROOT = HERE.parents[1]
PREDICTION = HERE.parents[3]
REPO = HERE.parents[5]
RESULTS = ROOT / "results"
CHECKPOINTS = ROOT / "checkpoints"
LOGS = ROOT / "logs"
FIGURES = ROOT / "figures"
CACHE = ROOT / "cache"
for directory in (RESULTS, CHECKPOINTS, LOGS, FIGURES, CACHE):
    directory.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(PREDICTION))
sys.path.insert(0, str(PREDICTION / "research/phase_0_5_baseline/scripts"))
sys.path.insert(0, str(PREDICTION / "research/phase_1_sensitivity/scripts"))

import optimize  # noqa: E402
import evaluate_baseline as phase05  # noqa: E402
from architectures import OriginalControl, SharedSI, SharedSIResidual  # noqa: E402
from architectures.population_regularized import population_penalty, weak_direction_penalty  # noqa: E402

PARAMS = list(optimize.PARAM_NAMES)
LOWER = np.asarray(optimize.LOWER, np.float32)
UPPER = np.asarray(optimize.UPPER, np.float32)
NOMINAL = np.asarray(optimize.NOMINAL, np.float32)
DATASET = PREDICTION / "model_ready_5min.parquet"
BASELINE = PREDICTION / "baseline/model.pt"
EXPECTED_CHECKPOINT_SHA = "0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac"
AUTHORIZED_DATASET_SHA = "21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017"
EXPECTED_DATASET_SHA = "95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2, default=str, allow_nan=False) + "\n")


def seed_everything(seed: int) -> None:
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True, warn_only=True)


def load_contract():
    loaded, strict_error = phase05.authorized_load()
    frame, compatibility = phase05.load_and_validate(loaded, strict_error)
    if sha256(BASELINE) != EXPECTED_CHECKPOINT_SHA or sha256(DATASET) != AUTHORIZED_DATASET_SHA:
        raise ValueError("Phase 2 checkpoint/dataset hashes differ from the explicitly authorized pair")
    if loaded.checkpoint["data_sha256"] != EXPECTED_DATASET_SHA:
        raise ValueError("Checkpoint dataset provenance changed")
    return loaded, frame, compatibility


def build_windows(frame: pd.DataFrame, split: str, horizon_steps: int, per_patient: int, seed: int, stride: int = 24):
    histories, futures, targets, records = [], [], [], []
    rng = np.random.default_rng(seed)
    for (dataset, patient), group in frame[frame.split == split].groupby(["dataset", "patient_id"], sort=True):
        group = group.reset_index(drop=True)
        values = group[list(optimize.FEATURES)].to_numpy(np.float32)
        candidates = []
        for index in range(optimize.HISTORY, len(group) - horizon_steps, stride):
            window = group.iloc[index - optimize.HISTORY:index + horizon_steps + 1]
            if "source_minute_count" in window and not window.source_minute_count.eq(5).all():
                continue
            candidates.append(index)
        if per_patient and len(candidates) > per_patient:
            candidates = sorted(rng.choice(candidates, per_patient, replace=False).tolist())
        for index in candidates:
            histories.append(values[index - optimize.HISTORY:index + 1])
            futures.append(values[index:index + horizon_steps, 1:])
            targets.append(values[index + 1:index + horizon_steps + 1, 0])
            records.append({"dataset": dataset, "patient_id": patient, "split": split, "origin": group.timestamp.iloc[index]})
    tensors = [torch.from_numpy(np.stack(value)) for value in (histories, futures, targets)]
    return TensorDataset(*tensors), pd.DataFrame(records)


def split_indices(records: pd.DataFrame):
    patients = sorted(records.patient_id.unique())
    inner_validation = patients[::4][:4]
    val = np.flatnonzero(records.patient_id.isin(inner_validation).to_numpy())
    train = np.flatnonzero(~records.patient_id.isin(inner_validation).to_numpy())
    return train, val, inner_validation


@torch.inference_mode()
def predict_parameters(model, dataset, batch_size=512):
    values = []
    model.eval()
    for history, _, _ in DataLoader(dataset, batch_size=batch_size):
        values.append(model(history).cpu().numpy())
    return np.concatenate(values)


def prepare_references(frame, loaded, per_patient=128):
    dataset, records = build_windows(frame, "development", 24, per_patient, 42)
    baseline = optimize.ParameterGRU(loaded.checkpoint["state_dict"]["mean"], loaded.checkpoint["state_dict"]["scale"])
    baseline.load_state_dict(loaded.checkpoint["state_dict"]); baseline.eval()
    theta = predict_parameters(baseline, dataset)
    table = pd.concat((records.reset_index(drop=True), pd.DataFrame(theta, columns=PARAMS)), axis=1)
    logs = np.log(theta)
    rows = []
    for j, parameter in enumerate(PARAMS):
        patient_means = table.assign(value=np.log(table[parameter])).groupby("patient_id").value.mean()
        within = table.assign(value=np.log(table[parameter])).groupby("patient_id").value.std(ddof=1)
        pooled = logs[:, j]
        rows.append({
            "parameter": parameter, "lower_bound": LOWER[j], "upper_bound": UPPER[j],
            "patient_balanced_log_mean": patient_means.mean(), "patient_balanced_geometric_mean": np.exp(patient_means.mean()),
            "median": np.median(theta[:, j]), "log_median": np.median(pooled), "log_sd": pooled.std(ddof=1),
            "log_mad": np.median(np.abs(pooled - np.median(pooled))), "log_iqr": np.subtract(*np.percentile(pooled, [75, 25])),
            "between_patient_log_sd": patient_means.std(ddof=1), "within_patient_log_sd_mean": within.mean(),
            "patients": table.patient_id.nunique(), "windows": len(table), "source": "development-only existing-GRU empirical distribution; not physiological ground truth",
        })
    stats = pd.DataFrame(rows)
    covariance = np.zeros((7, 7))
    for patient, group in table.groupby("patient_id"):
        x = np.log(group[PARAMS].to_numpy()); covariance += np.cov(x, rowvar=False) / table.patient_id.nunique()
    stats.to_csv(RESULTS / "population_references.csv", index=False)
    pd.DataFrame(covariance, index=PARAMS, columns=PARAMS).to_csv(RESULTS / "population_log_covariance.csv")
    return dataset, records, table, stats, covariance


def weak_matrix(training_patients):
    selected = pd.read_csv(PREDICTION / "research/phase_1_sensitivity/results/selected_episodes.csv")
    jac = np.load(PREDICTION / "research/phase_1_sensitivity/results/jacobians.npz")["recomputed"]
    mask = (selected.split == "development") & selected.patient_id.isin(training_patients)
    # Equal episode contribution, horizons sampled at six fixed endpoints rather than stacked lengths.
    endpoints = np.array([23, 47, 71, 143, 287, 575])
    matrix = jac[mask.to_numpy()][:, endpoints].reshape(-1, 7) / 10.0
    information = matrix.T @ matrix / len(matrix)
    eigval, eigvec = np.linalg.eigh(information)
    normalized = eigval / max(eigval.max(), 1e-12)
    weights = np.clip((0.25 - normalized) / 0.25, 0, 1)
    regularizer = eigvec @ np.diag(weights) @ eigvec.T
    return information.astype(np.float32), regularizer.astype(np.float32), eigval.astype(np.float32), eigvec.astype(np.float32), weights.astype(np.float32)


def native_baseline(loaded):
    model = optimize.ParameterGRU(loaded.checkpoint["state_dict"]["mean"], loaded.checkpoint["state_dict"]["scale"])
    model.load_state_dict(loaded.checkpoint["state_dict"])
    return model


def build_model(kind, loaded, references):
    baseline = native_baseline(loaded)
    si_reference = references.set_index("parameter").loc[PARAMS[:3], "median"].to_numpy(np.float32)
    if kind in ("A1", "B1", "B2", "B3"):
        return OriginalControl(baseline)
    if kind == "C":
        return SharedSI(baseline, si_reference, LOWER, UPPER)
    if kind in ("D0", "D1", "D2"):
        return SharedSIResidual(baseline, si_reference, LOWER, UPPER)
    raise ValueError(kind)


def original_loss(prediction, target, theta):
    forecast = 0.5 * ((prediction - target) / 50).square().mean() + 0.5 * nn.functional.smooth_l1_loss(prediction / 50, target / 50, beta=1.0)
    prior = 1e-4 * torch.log(theta / torch.as_tensor(NOMINAL, device=theta.device)).square().mean()
    return forecast, prior


@torch.inference_mode()
def evaluate_loss(model, dataset, references, weak, config, batch_size=256):
    model.eval(); sums = np.zeros(6); count = 0
    center = torch.tensor(references.patient_balanced_log_mean.to_numpy(np.float32))
    scale = torch.tensor(np.maximum(references.log_iqr.to_numpy(np.float32) / 1.349, 0.05))
    matrix = torch.tensor(weak)
    for history, future, target in DataLoader(dataset, batch_size=batch_size):
        theta, aux = model.forward_with_aux(history); prediction = optimize.simulate(history, future, theta, 70., 5)
        forecast, prior = original_loss(prediction, target, theta)
        pop = population_penalty(theta, center, scale); weak_loss = weak_direction_penalty(theta, center, matrix)
        residual = aux["residuals"].square().sum(1).mean()
        total = forecast + prior + config.get("lambda_population", 0) * pop + config.get("lambda_weak", 0) * weak_loss + config.get("lambda_residual", 0) * residual
        n = len(history); sums += n * np.array([total.item(), forecast.item(), prior.item(), pop.item(), weak_loss.item(), residual.item()]); count += n
    return sums / count


def train_run(kind, seed, dataset, records, train_indexes, selection_indexes, loaded, references, weak, config, epochs, stage, resume=True):
    run_id = f"{stage}_{kind}_seed{seed}_p{config.get('lambda_population',0):g}_w{config.get('lambda_weak',0):g}_r{config.get('lambda_residual',0):g}"
    path = CHECKPOINTS / f"{run_id}.pt"
    if path.exists() and resume:
        payload = torch.load(path, map_location="cpu", weights_only=False)
        return payload["model"], payload["history"], payload["summary"], path
    seed_everything(seed); torch.set_num_threads(1)
    model = build_model(kind, loaded, references)
    optimizer = torch.optim.AdamW(model.parameters(), lr=2.5e-4, weight_decay=1e-5)
    center = torch.tensor(references.patient_balanced_log_mean.to_numpy(np.float32))
    scale = torch.tensor(np.maximum(references.log_iqr.to_numpy(np.float32) / 1.349, 0.05))
    matrix = torch.tensor(weak)
    train_loader = DataLoader(Subset(dataset, train_indexes.tolist()), batch_size=256, shuffle=True, generator=torch.Generator().manual_seed(seed))
    selection = Subset(dataset, selection_indexes.tolist()) if len(selection_indexes) else Subset(dataset, train_indexes[:min(512, len(train_indexes))].tolist())
    history_rows = []; best_state = None; best = math.inf; started = time.time()
    for epoch in range(1, epochs + 1):
        model.train(); totals = np.zeros(6); count = 0
        for history, future, target in train_loader:
            optimizer.zero_grad(set_to_none=True)
            theta, aux = model.forward_with_aux(history); prediction = optimize.simulate(history, future, theta, 70., 5)
            forecast, prior = original_loss(prediction, target, theta)
            pop = population_penalty(theta, center, scale); weak_loss = weak_direction_penalty(theta, center, matrix)
            residual = aux["residuals"].square().sum(1).mean()
            total = forecast + prior + config.get("lambda_population", 0) * pop + config.get("lambda_weak", 0) * weak_loss + config.get("lambda_residual", 0) * residual
            if not torch.isfinite(total): raise RuntimeError(f"Nonfinite training loss in {run_id}")
            total.backward(); torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0); optimizer.step()
            n = len(history); totals += n * np.array([x.detach().item() for x in (total, forecast, prior, pop, weak_loss, residual)]); count += n
        selected = evaluate_loss(model, selection, references, weak, config)
        row = {"run_id": run_id, "stage": stage, "model": kind, "seed": seed, "epoch": epoch, "elapsed_seconds": time.time()-started,
               "train_total": totals[0]/count, "train_forecast": totals[1]/count, "train_original_prior": totals[2]/count,
               "train_population": totals[3]/count, "train_weak": totals[4]/count, "train_residual": totals[5]/count,
               "selection_total": selected[0], "selection_forecast": selected[1], **config}
        history_rows.append(row)
        if selected[0] < best: best = selected[0]; best_state = {k:v.detach().cpu().clone() for k,v in model.state_dict().items()}; best_epoch = epoch
        print(f"{run_id} epoch {epoch}/{epochs} train={row['train_forecast']:.5f} select={row['selection_forecast']:.5f} pop={row['train_population']:.3f} weak={row['train_weak']:.3f} residual={row['train_residual']:.3f} elapsed={row['elapsed_seconds']:.1f}s", flush=True)
    model.load_state_dict(best_state)
    summary = {"run_id": run_id, "model": kind, "seed": seed, "best_epoch": best_epoch, "best_selection_total": best,
               "epochs": epochs, "runtime_seconds": time.time()-started, "config": config, "training_windows": len(train_indexes), "selection_windows": len(selection_indexes)}
    payload = {"kind": kind, "state_dict": model.state_dict(), "history": history_rows, "summary": summary,
               "checkpoint_sha256_source": EXPECTED_CHECKPOINT_SHA, "model": model}
    torch.save(payload, path)
    return model, history_rows, summary, path


def checkpoint_hash(path): return sha256(path)
