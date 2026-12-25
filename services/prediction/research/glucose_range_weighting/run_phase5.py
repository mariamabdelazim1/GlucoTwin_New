"""Train and evaluate research-only preprocessing variants with the T4 loss."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import fcntl
import json
import math

import numpy as np
import torch

import run_experiment as base
from common import OUTPUTS, ROOT, build_model, build_windows, deployment_inputs, read_json, sha256, write_json
from history_preprocessing import PreprocessingFactory, SLOPE_MINUTES, fit_extension, token_durations
from run_phase3 import CALIBRATION, SEEDS, TABLES, windows
from run_phase4 import configure_torch, context as phase4_context, historical_rows
from transition_loss import A1_MULTIPLIERS, TransitionObjective
from transition_metrics import diagnostic_rows

PHASE5_CONFIG = ROOT / "phase5_config.json"
PHASE5_PREPARATION = ROOT / "phase5_preparation.json"
PHASE4_COMMIT = "3dbf1960aea097eba6a2daf1265435fbe56bf4eb"
WORK = OUTPUTS / "phase5"
RESULTS = ROOT / "phase5"
HISTORICAL = ("A0", "A1", "T4")


def context():
    original, phase3, calibration, _, earlier = phase4_context()
    committed = read_json(ROOT / "phase4/provenance.json")
    if any(committed.get(key) != value for key, value in earlier.items()):
        raise ValueError("Phase 4 benchmark provenance differs")
    config = read_json(PHASE5_CONFIG)
    if tuple(config["slopes_minutes"]) != SLOPE_MINUTES or (config["raw_step_minutes"], config["bin_minutes"]) != (5, 15):
        raise ValueError("Configured preprocessing units differ from the implementation")
    return original, phase3, calibration, config, {
        **earlier, "phase4_base_commit": PHASE4_COMMIT,
        "phase5_config_sha256": sha256(PHASE5_CONFIG),
    }


def checked_preparation(provenance):
    value = read_json(PHASE5_PREPARATION)
    if value["provenance"] != provenance:
        raise ValueError("Phase 5 preparation does not match the benchmark")
    return value


def factory_for(name, config, preparation):
    return PreprocessingFactory(
        config["experiments"][name], preparation["normalization"].get(name),
        {"preparation_sha256": sha256(PHASE5_PREPARATION)},
    )


@torch.inference_mode()
def audit_bins(histories, batch_size):
    """Measure lost variation on the completed bins actually seen in development windows."""
    spans = []
    lost_max = 0.0
    lost_min = 0.0
    basal_varies = 0
    counts = {name: np.zeros(2, dtype=int) for name in ("bolus", "carbs")}
    for batch in histories.split(batch_size):
        bins = batch[:, :-1].reshape(len(batch), 96, 3, 4)
        glucose = bins[..., 0]
        high, low, mean = glucose.amax(dim=2), glucose.amin(dim=2), glucose.mean(dim=2)
        spans.append((high - low).ravel().numpy())
        lost_max += float((high - mean).double().sum())
        lost_min += float((mean - low).double().sum())
        basal = bins[..., 1]
        basal_varies += int((basal.amax(dim=2) > basal.amin(dim=2)).sum())
        for column, name in ((2, "bolus"), (3, "carbs")):
            events = (bins[..., column] > 0).sum(dim=2)
            counts[name] += [int((events > 0).sum()), int((events > 1).sum())]
    spans = np.concatenate(spans)
    n = len(spans)
    return {
        "scope": "development history-window bins including repeated history overlap",
        "completed_bins": n, "median_bin_glucose_span_mg_dl": float(np.median(spans)),
        "p90_bin_glucose_span_mg_dl": float(np.quantile(spans, 0.9)),
        "bins_spanning_at_least_10_mg_dl_fraction": float((spans >= 10).mean()),
        "bins_spanning_at_least_20_mg_dl_fraction": float((spans >= 20).mean()),
        "mean_peak_attenuation_mg_dl": lost_max / n, "mean_trough_attenuation_mg_dl": lost_min / n,
        "basal_rate_varies_within_bin_count": basal_varies,
        "event_bins": {name: {"any_positive_row": int(value[0]), "multiple_positive_rows": int(value[1])}
                       for name, value in counts.items()},
    }


@torch.inference_mode()
def parity_check(final, development, config, normalization):
    reference = build_model(final).eval()
    sample_count = config["parity_development_windows"]
    indexes = np.linspace(0, len(development.dataset) - 1, sample_count, dtype=int)
    history, known, _ = (tensor[indexes] for tensor in development.dataset.tensors)
    theta = reference(history)
    futures = {"known_inputs": known, "deployment_no_new_events": deployment_inputs(known)}
    expected = {scenario: base.optimize.simulate(history, values, theta, 70.0, 5)
                for scenario, values in futures.items()}
    result = {}
    for name, stats in normalization.items():
        model = PreprocessingFactory(config["experiments"][name], stats, {})(final).eval()
        assert not model.core.gru.weight_ih_l0[:, 4:].count_nonzero()
        actual_theta = model(history)
        torch.testing.assert_close(actual_theta, theta, rtol=1e-5, atol=1e-6)
        row = {"max_parameter_abs_delta": float((actual_theta - theta).abs().max())}
        for scenario, values in futures.items():
            actual = base.optimize.simulate(history, values, actual_theta, 70.0, 5)
            torch.testing.assert_close(actual, expected[scenario], rtol=1e-5, atol=1e-4)
            row[f"{scenario}_max_forecast_abs_delta_mg_dl"] = float((actual - expected[scenario]).abs().max())
        result[name] = row
    return result


def prepare():
    original, _, _, config, provenance = context()
    if PHASE5_PREPARATION.exists():
        checked_preparation(provenance)
        return
    data, development = windows(original["window_stride_steps"], provenance, development=True)
    torch.set_num_threads(original["threads"])
    if data.final.checkpoint["config"].get("recent_raw", False):
        raise ValueError("Frozen A0 unexpectedly uses native recent_raw history")
    normalization = {name: fit_extension(development, variant["extra"], original["batch_size"])
                     for name, variant in config["experiments"].items() if variant["extra"] is not None}
    audit = audit_bins(development.dataset.tensors[0], original["batch_size"])
    parity = parity_check(data.final, development, config, normalization)
    write_json(PHASE5_PREPARATION, {
        "provenance": provenance, "normalization": normalization, "bin_information_loss": audit,
        "zero_initialized_prediction_parity": parity,
        "sequence_tokens": {name: len(token_durations(variant["raw_completed_steps"]))
                            for name, variant in config["experiments"].items()},
        "parity_windows": config["parity_development_windows"],
    })
    print(f"Fit development-only features and verified P4/P5 forecast parity on {config['parity_development_windows']} windows.",
          flush=True)


def run_path(name, seed):
    return WORK / f"{name}_seed{seed}.json"


def run_identity(name, seed, control, provenance):
    return {**provenance, "experiment": name, "seed": seed,
            "reference_epochs": int(control.actual_epochs), "reference_updates": int(control.optimizer_updates),
            "preparation_sha256": sha256(PHASE5_PREPARATION)}


def train_seed(seed, variants):
    original, phase3, calibration, config, provenance = context()
    preparation = checked_preparation(provenance)
    control = historical_rows("training_runs").query("experiment == 'T4' and seed == @seed").iloc[0]
    data, development = windows(original["window_stride_steps"], provenance, development=True)
    validation = build_windows(data.frame, "validation", stride=original["window_stride_steps"])
    if len(validation.dataset) != provenance["validation_windows"]:
        raise ValueError("Validation window counts differ from T4")
    configure_torch(original)
    WORK.mkdir(parents=True, exist_ok=True)
    for name in variants or config["experiments"]:
        identity = run_identity(name, seed, control, provenance)
        path = run_path(name, seed)
        if path.exists():
            if read_json(path)["signature"] != identity:
                raise ValueError(f"Incompatible cached evaluation for {name} seed {seed}")
            continue
        coefficient = calibration["coefficients"]["T4"]
        objective = TransitionObjective("T4", phase3["experiments"]["T4"], coefficient, sha256(CALIBRATION))
        model, history, summary = base.train_one(
            name, A1_MULTIPLIERS, seed, data, development, validation,
            checkpoint_dir=WORK / "checkpoints", fixed_epochs=int(control.actual_epochs), objective=objective,
            model_factory=factory_for(name, config, preparation),
        )
        budget = int(control.actual_epochs) * math.ceil(len(development.dataset) / original["batch_size"])
        last = torch.load(WORK / "checkpoints" / f"{name}_seed{seed}_last.pt", map_location="cpu", weights_only=True)
        steps = {int(state["step"].item()) for state in last["optimizer"]["state"].values()}
        if steps != {budget} or summary["optimizer_updates"] != control.optimizer_updates:
            raise AssertionError("Preprocessing training does not match the T4 update budget")
        diagnostics = []

        def observe(scenario, prediction, target):
            diagnostics.extend(diagnostic_rows(scenario, prediction, target, validation, phase3["evaluation"]))

        tables = base.evaluate_model(name, seed, model, validation, prediction_dir=None, observe=observe)
        training_seconds = sum(row["epoch_seconds"] for row in history)
        payload = {
            "signature": identity,
            "run": {**summary, "source": "phase5", "reference": "T4", "shape_coefficient": coefficient,
                    "history_tokens": preparation["sequence_tokens"][name],
                    "encoder_parameters": sum(p.numel() for p in model.parameters()),
                    "training_wall_seconds": training_seconds},
            "diagnostics": diagnostics,
            "tables": {key: json.loads(frame.to_json(orient="records", double_precision=15))
                       for key, frame in zip(TABLES, tables)},
        }
        temp = path.with_suffix(".tmp")
        write_json(temp, payload)
        temp.replace(path)
        print(f"{name} seed {seed} complete ({budget} updates)", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare", action="store_true")
    action.add_argument("--train-seed", type=int, choices=SEEDS)
    action.add_argument("--benchmark", action="store_true")
    action.add_argument("--report", action="store_true")
    parser.add_argument("--variant", action="append", choices=tuple(read_json(PHASE5_CONFIG)["experiments"]))
    args = parser.parse_args()
    if args.prepare:
        prepare()
    elif args.train_seed is not None:
        variants = args.variant or list(read_json(PHASE5_CONFIG)["experiments"])
        WORK.mkdir(parents=True, exist_ok=True)
        # Independent workers may request an overlapping seed/variant grid.
        with ExitStack() as locks:
            for variant in sorted(set(variants)):
                lock = locks.enter_context((WORK / f"{variant}_seed{args.train_seed}.lock").open("a"))
                fcntl.flock(lock, fcntl.LOCK_EX)
            train_seed(args.train_seed, variants)
    else:
        from phase5_reporting import benchmark, generate_report
        (benchmark if args.benchmark else generate_report)()


if __name__ == "__main__":
    main()
