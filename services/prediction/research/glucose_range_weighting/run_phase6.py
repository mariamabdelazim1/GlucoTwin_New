"""Run matched physiological sensitivity and retrospective oracle diagnostics."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256 as digest_bytes
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import run_phase5 as phase5
import run_phase5_5 as phase55
from common import EXPECTED_CHECKPOINT_SHA, FEATURES, REPO, ROOT, build_model, deployment_inputs, load_research_data
from common import optimize, range_labels, read_json, sha256, write_json
from physiology_diagnostics import oracle_window, simulate_batch
from run_phase3 import SCENARIOS, SEEDS, WORK as PHASE3_WORK
from run_phase4 import configure_torch

CONFIG = ROOT / "phase6_config.json"
RESULTS = ROOT / "phase6"
ARCHIVE = phase55.RESULTS
WEIGHT_EXPORT = REPO.parent / "attempts/GlucoTwin_Padova/model_ready_5min_with_weights.parquet"
ORACLE_MODE = "retrospective_oracle"
PARAMETERS = optimize.PARAM_NAMES
KEYS = ["dataset", "patient_id", "timestamp"]
REFERENCE_NAMES = ("A0", "T4", "P3", "R3")


def matched_weights(path, data, validation, config):
    """Verify the generating run and export before joining virtual-patient mass."""
    scope = data.frame[data.frame.split.eq("validation")]
    expected = config["weight_source"]
    audit_path = path.with_name(path.stem + "_audit.json")
    if not path.is_file() or not audit_path.is_file():
        return None, {"trusted": False, "reason": "matching weighted export and audit unavailable"}
    audit = read_json(audit_path)
    digest = sha256(path)
    if (digest != expected["export_sha256"] or digest != audit["output"]["sha256"]
            or audit["source"]["weight_parameters"]["sha256"] != expected["parameter_file_sha256"]
            or set(scope.source_run_id) != {audit["source"]["run_id"]}
            or set(scope.dataset) != {audit["dataset"]}):
        raise ValueError("Weighted export provenance differs from the validation generator")
    values = [*FEATURES, "consumed_carbs_g", "source_minute_count"]
    source = pd.read_parquet(path, columns=[*KEYS, *values, "weight_kg"], filters=[("split", "=", "validation")])
    scope = scope[[*KEYS, *values]].copy()
    scope.timestamp = scope.timestamp.astype(source.timestamp.dtype)
    matched = scope.merge(source, on=KEYS, suffixes=("_research", "_source"), how="outer",
                          validate="one_to_one", indicator=True)
    both = matched[matched._merge.eq("both")]
    np.testing.assert_allclose(both[[column + "_research" for column in values]],
                               both[[column + "_source" for column in values]], rtol=0, atol=1e-12)
    if matched._merge.eq("right_only").any() or not matched.loc[
        matched._merge.eq("left_only"), "source_minute_count_research",
    ].lt(5).all():
        raise ValueError("Weighted validation export differs on complete source rows")
    weight_by_patient = both.groupby(["dataset", "patient_id"]).weight_kg
    if not weight_by_patient.nunique().eq(1).all():
        raise ValueError("Virtual patient mass varies within a source profile")
    weights = weight_by_patient.first()
    records = validation.records
    per_window = records.set_index(["dataset", "patient_id"]).index.map(weights).to_numpy(np.float64)
    if not (np.isfinite(per_window) & (per_window > 0)).all():
        raise ValueError("Missing or invalid source weight for a validation patient")
    return per_window, {"trusted": True, "generator": audit["source"]["run_id"], "version": expected["version"],
                        "weighted_export_sha256": digest, "parameter_file_sha256": expected["parameter_file_sha256"],
                        "matched_rows": len(both), "unmatched_partial_rows": int(matched._merge.eq("left_only").sum()),
                        "virtual_weights_kg": {str(key[1]): float(value) for key, value in weights.items()}}


def consumed_windows(data, records):
    consumed = np.empty((len(records), 97), dtype=np.float64)
    for key, frame in data.frame[data.frame.split.eq("validation")].groupby(["dataset", "patient_id"]):
        matched = records[records.dataset.eq(key[0]) & records.patient_id.eq(key[1])]
        indexes = matched.local_index.to_numpy()[:, None] + np.arange(-72, 25)
        # Retain only origin through +115 min as future interval-start inputs.
        consumed[matched.index] = frame.consumed_carbs_g.to_numpy()[indexes]
    return consumed[:, :73], consumed[:, 72:96]


def oracle_sample(records, target, settings, speed, seed):
    origin = records.origin_glucose_mg_dl.to_numpy()
    actual = target[:, 11]
    trend = (actual - origin) / 60.0
    strata = records[["dataset", "patient_id", "origin"]].assign(
        range_60m=range_labels(actual), trend_60m=np.where(trend > speed, "rise", np.where(trend <= -speed, "fall", "other")),
    )
    rng = np.random.default_rng(seed)
    chosen = []
    for _, group in strata.groupby(["dataset", "patient_id", "range_60m", "trend_60m"], sort=True):
        count = min(len(group), settings["windows_per_patient_range_trend"])
        chosen.extend(rng.choice(group.index.to_numpy(), size=count, replace=False))
    indexes = np.sort(np.asarray(chosen))
    counts = pd.concat([
        strata.value_counts(["dataset", "patient_id", "range_60m", "trend_60m"]).rename("available"),
        strata.loc[indexes].value_counts(["dataset", "patient_id", "range_60m", "trend_60m"]).rename("sampled"),
    ], axis=1).fillna(0).astype(int).reset_index()
    return indexes, counts


@torch.inference_mode()
def estimate_reference(name, seed, data, protocol, histories):
    if name == "A0":
        model = data.final.model
        checkpoint_hash = EXPECTED_CHECKPOINT_SHA
    else:
        folder = {"T4": PHASE3_WORK, "P3": phase5.WORK, "R3": phase55.WORK}[name]
        path = folder / "checkpoints" / f"{name}_seed{seed}_best.pt"
        checkpoint_hash = sha256(path)
        saved = torch.load(path, map_location="cpu", weights_only=True)
        if (saved["source_checkpoint_sha256"] != EXPECTED_CHECKPOINT_SHA
                or saved["summary"]["run_id"] != f"{name}_seed{seed}"):
            raise ValueError(f"Invalid reference checkpoint: {path.name}")
        model = build_model(data.final) if name == "T4" else protocol.model_factory(data.final)
        model.load_state_dict(saved["state_dict"], strict=True)
    model.eval()
    theta = torch.cat([model(batch) for batch in histories.split(2048)]).numpy()
    if not (np.isfinite(theta).all() and (theta >= optimize.LOWER).all() and (theta <= optimize.UPPER).all()):
        raise ValueError(f"Out-of-contract physiological output from {name} seed {seed}")
    return theta, checkpoint_hash


@torch.inference_mode()
def native_forecast(history, future, theta):
    arrays = [torch.from_numpy(np.asarray(x, dtype=np.float32)) for x in (history, future, theta)]
    return torch.cat([optimize.simulate(h, u, p, 70.0, 5)
                      for h, u, p in zip(*(a.split(2048) for a in arrays), strict=True)]).numpy()


def checked_kernel(history, future, theta, native):
    alternative = simulate_batch(history, future, theta, np.full(len(theta), 70.0))[0]
    difference = float(np.max(np.abs(native - alternative)))
    np.testing.assert_allclose(alternative, native, rtol=0, atol=0.003)
    return difference


def parameter_variant(theta, parameter, factor):
    altered = theta.copy()
    index = PARAMETERS.index(parameter)
    altered[:, index] = np.clip(theta[:, index] * factor, optimize.LOWER[index], optimize.UPPER[index])
    return altered


def delay_meals(future, steps):
    """Move already supplied announcements, recording grams beyond the horizon."""
    altered = future.copy()
    altered[:, :steps, 2] = 0.0
    altered[:, steps:, 2] = future[:, :-steps, 2]
    return altered, float(future[:, -steps:, 2].sum())


def sensitivities(history, future, theta, weights, consumed, settings, scenario):
    """Each simulation changes one setting relative to the R3 anchor."""
    unit_weight = np.full(len(theta), 70.0)
    if weights is not None:
        yield "S1_recorded_weight", simulate_batch(history, future, theta, weights), {}
    else:
        for weight in (55.0, 85.0):
            yield f"S1_{int(weight)}kg", simulate_batch(history, future, theta, np.full(len(theta), weight)), {}
    consumed_history = history.copy()
    consumed_history[:, :, 3] = consumed[0]
    yield "S2_consumed_history", simulate_batch(consumed_history, future, theta, unit_weight), {}
    if scenario == SCENARIOS[0]:
        observed_future = future.copy()
        observed_future[:, :, 2] = consumed[1]
        yield "S2_recorded_future_consumption", simulate_batch(history, observed_future, theta, unit_weight), {}
    delayed, deferred = delay_meals(future, settings["meal_delay_steps"])
    yield "S2_delay_meal", simulate_batch(history, delayed, theta, unit_weight), {"deferred_carbs_g": deferred}
    for parameter in ("tmax_g", "tmax_i", "si1", "si2", "si3"):
        family = "S2" if parameter == "tmax_g" else "S3"
        for factor in settings["parameter_factors"]:
            altered = parameter_variant(theta, parameter, factor)
            yield f"{family}_{parameter}_{factor:g}x", simulate_batch(history, future, altered, unit_weight), {}
    partial = settings["partial_alignment"]
    for name, during, at_origin in (("S4_none", 0., 0.), ("S4_partial", partial, partial), ("S4_origin_only", 0., 1.)):
        yield name, simulate_batch(history, future, theta, unit_weight, 5, during, at_origin), {}


def fit_oracles(history, future, target, r3_thetas, settings, seed, workers):
    lower, upper = np.asarray(optimize.LOWER), np.asarray(optimize.UPPER)
    expanded = np.asarray([settings["bounds"][key] for key in PARAMETERS])
    outer_lower, outer_upper = expanded.T
    if not ((0 < outer_lower).all() and (outer_lower < lower).all() and (outer_upper > upper).all()):
        raise ValueError("Expected a strict positive expansion of each original interval")
    rng = np.random.default_rng(seed)
    starts = np.exp(rng.uniform(np.log(lower), np.log(upper), size=(len(target), len(lower))))
    inputs = zip(history, future, target, np.stack(r3_thetas, axis=1), starts, strict=True)
    fit = partial(oracle_window, settings=settings, lower=lower, upper=upper, outer_lower=outer_lower,
                  outer_upper=outer_upper, nominal=np.asarray(optimize.NOMINAL))
    simulate_batch(history[:1], future[:1], r3_thetas[0][:1], np.array([70.0]))
    with threadpool_limits(limits=1, user_api="blas"), ThreadPoolExecutor(max_workers=workers) as pool:
        for index, fit_set in enumerate(pool.map(fit, inputs), start=1):
            if index % 48 == 0 or index == len(target):
                print(f"Oracle fit {index}/{len(target)} windows.", flush=True)
            yield fit_set


def collect(weight_export, workers):
    from phase6_reporting import Results

    config = read_json(CONFIG)
    protocol = phase55.context()
    configure_torch(protocol.original)
    data = load_research_data()
    validation, audit = phase55.load_validation(protocol, data)
    primary_audit = read_json(ARCHIVE / "validation_audit.json")
    if phase55.validation_digests(audit) != phase55.validation_digests(primary_audit):
        raise ValueError("Validation windows and inputs differ from Phase 5.5")
    if protocol.original["substeps"] != 5:
        raise ValueError("Oracle kernel requires the frozen five-substep solver")
    weights, metadata = matched_weights(weight_export, data, validation, config)
    records = validation.records
    history, known, target_tensor = validation.dataset.tensors
    replay = history[:, -73:].contiguous().numpy()
    futures = {SCENARIOS[0]: known.numpy(), SCENARIOS[1]: deployment_inputs(known).numpy()}
    target = target_tensor.numpy()
    consumed = consumed_windows(data, records)
    diagnostic = protocol.phase3["evaluation"]
    chosen, counts = oracle_sample(records, target, config["oracle"], diagnostic["rapid_slope_mg_dl_min"], config["seed"])
    RESULTS.mkdir(exist_ok=True)
    counts.to_csv(RESULTS / "oracle_sample_counts.csv", index=False)
    from run_phase5_5 import tensor_digest
    result = Results(config, diagnostic, records, target, chosen)
    print(f"Audited {len(records):,} validation windows and selected {len(chosen)} for the oracle.", flush=True)
    r3_thetas = []
    checkpoint_hashes, parity, reference_errors = {}, {}, {}
    for name in REFERENCE_NAMES:
        for seed in (42,) if name == "A0" else SEEDS:
            theta, checksum = estimate_reference(name, seed, data, protocol, history)
            checkpoint_hashes[f"{name}_{seed}"] = checksum
            if name == "R3":
                r3_thetas.append(theta[chosen])
            for scenario, future in futures.items():
                native = native_forecast(replay, future, theta)
                key = f"{name}_{seed}_{scenario}"
                parity[key] = checked_kernel(replay, future, theta, native)
                reference_errors[key] = result.reference(name, seed, scenario, native, theta)
                if name == "R3":
                    for label, batch, extra in sensitivities(replay, future, theta, weights, consumed, config["sensitivity"], scenario):
                        result.sensitivity(label, seed, scenario, batch, extra)
        print(f"Reproduced {name} and finished its parameter audit.", flush=True)

    native_errors = result.oracle(
        list(fit_oracles(replay[chosen], futures[SCENARIOS[0]][chosen], target[chosen], r3_thetas,
                         config["oracle"], config["seed"], workers)),
        replay[chosen], futures[SCENARIOS[0]][chosen],
    )
    result.save()
    write_json(RESULTS / "provenance.json", {
        "phase5_5_commit": "1363f9bf2e6b759927fa016aaee742587a2b15d6",
        "config_sha256": sha256(CONFIG), "phase5_5_provenance": protocol.provenance,
        "validation": audit, "weight_metadata": metadata, "checkpoints": checkpoint_hashes,
        "oracle_sample_size": len(chosen), "oracle_target_sha256": tensor_digest(target[chosen]),
        "oracle_indices_sha256": digest_bytes(np.asarray(chosen, dtype="<i8").tobytes()).hexdigest(),
        "oracle_strata_sha256": sha256(RESULTS / "oracle_sample_counts.csv"),
        "reference_max_endpoint_mae_delta": reference_errors,
        "production_parity_max_mg_dl": parity, "oracle_parity_max_mg_dl": native_errors,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weight-export", type=Path, default=WEIGHT_EXPORT)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    if not args.report_only:
        collect(args.weight_export, args.workers)
    from phase6_reporting import write_report
    write_report()


if __name__ == "__main__":
    main()
