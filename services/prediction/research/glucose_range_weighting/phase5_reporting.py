"""Benchmark encoders and summarize the matched Phase 5 evaluations."""
from __future__ import annotations

import platform
import statistics
import time

import pandas as pd
import torch

import run_experiment as base
from common import BASELINE, CHECKPOINTS, EXPECTED_CHECKPOINT_SHA, RANGES, ROOT, build_model, read_json, sha256, write_json
from phase2_reporting import ENDPOINT_MEASURES, aggregate_across_seeds, endpoint_results, paired_changes
from phase3_reporting import KEYS, cohort_summary
from phase4_reporting import diagnostic_report, endpoint_report
from run_experiment import format_table
from run_phase3 import SCENARIOS, WORK as PHASE3_WORK, windows
from run_phase4 import configure_torch
from run_phase5 import (
    HISTORICAL, PHASE5_PREPARATION, RESULTS, SEEDS, TABLES, WORK, checked_preparation, context, factory_for,
    historical_rows, run_identity, run_path,
)
from transition_loss import A1_MULTIPLIERS

BENCHMARK = WORK / "inference_benchmark.json"
BENCHMARK_SEED = 42


def benchmark_identity(provenance):
    return {**provenance, "preparation_sha256": sha256(PHASE5_PREPARATION), "seed": BENCHMARK_SEED}


@torch.inference_mode()
def benchmark():
    original, _, _, config, provenance = context()
    preparation = checked_preparation(provenance)
    data, validation = windows(original["window_stride_steps"], provenance, development=False)
    configure_torch(original)
    rows = []
    for name in (*HISTORICAL, *config["experiments"]):
        if name == "A0":
            checkpoint_path = BASELINE
            model = build_model(data.final)
        else:
            if name == "A1":
                directory, model = CHECKPOINTS, build_model(data.final)
            elif name == "T4":
                directory, model = PHASE3_WORK / "checkpoints", build_model(data.final)
            else:
                directory = WORK / "checkpoints"
                model = factory_for(name, config, preparation)(data.final)
            checkpoint_path = directory / f"{name}_seed{BENCHMARK_SEED}_best.pt"
            saved = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
            if saved["source_checkpoint_sha256"] != EXPECTED_CHECKPOINT_SHA:
                raise ValueError(f"Incompatible benchmark checkpoint for {name}")
            model.load_state_dict(saved["state_dict"], strict=True)
        model.eval()
        tokens = preparation["sequence_tokens"].get(name, 97)
        for batch_size in config["benchmark_batch_sizes"]:
            indexes = torch.linspace(0, len(validation.dataset) - 1, batch_size).long()
            history, future, _ = (tensor[indexes] for tensor in validation.dataset.tensors)

            def forecast():
                return base.optimize.simulate(history, future, model(history), 70.0, 5)

            if not torch.isfinite(forecast()).all():
                raise ValueError(f"Nonfinite benchmark forecast for {name}")
            repetitions = config["benchmark_measured_repetitions"]
            encoder_ms = timed_ms(lambda: model(history), repetitions)
            forecast_ms = timed_ms(forecast, repetitions)
            rows.append({
                "experiment": name, "batch_size": batch_size, "tokens": tokens, "repetitions": repetitions,
                "encoder_parameters": sum(parameter.numel() for parameter in model.parameters()),
                "encoder_median_ms": encoder_ms, "forecast_median_ms": forecast_ms,
                "forecast_ms_per_window": forecast_ms / batch_size,
                "checkpoint_sha256": sha256(checkpoint_path),
            })
    WORK.mkdir(parents=True, exist_ok=True)
    write_json(BENCHMARK, {"identity": benchmark_identity(provenance), "rows": rows,
                           "environment": {"processor": platform.processor(), "machine": platform.machine(),
                                           "torch": str(torch.__version__), "threads": original["threads"]}})
    print(f"Benchmarked {len(rows)} model/batch configurations.", flush=True)


def timed_ms(callback, repetitions):
    callback()
    callback()
    values = []
    for _ in range(repetitions):
        started = time.perf_counter()
        callback()
        values.append((time.perf_counter() - started) * 1000)
    return statistics.median(values)


def load_results(config, provenance, calibration):
    tables = {key: [historical_rows(key)] for key in TABLES}
    runs = historical_rows("training_runs").to_dict(orient="records")
    controls = historical_rows("training_runs").query("experiment == 'T4'").set_index("seed")
    diagnostics = historical_rows("diagnostic_by_seed").to_dict(orient="records")
    for name in config["experiments"]:
        for seed in SEEDS:
            control = controls.loc[seed]
            saved = read_json(run_path(name, seed))
            if saved["signature"] != run_identity(name, seed, control, provenance):
                raise ValueError(f"Incompatible Phase 5 results for {name} seed {seed}")
            run = saved["run"]
            if (run["actual_epochs"] != control.actual_epochs or run["optimizer_updates"] != control.optimizer_updates
                    or run["training_windows"] != provenance["development_windows"]
                    or run["multipliers"] != A1_MULTIPLIERS or run["shape_coefficient"] != calibration["coefficients"]["T4"]
                    or run["reference"] != "T4"):
                raise ValueError(f"Training comparison differs from T4 for {name} seed {seed}")
            runs.append(run)
            diagnostics.extend({"experiment": name, "seed": seed, **row} for row in saved["diagnostics"])
            for key in TABLES:
                tables[key].append(pd.DataFrame.from_records(saved["tables"][key]))
    return ({key: pd.concat(parts, ignore_index=True) for key, parts in tables.items()},
            pd.DataFrame(runs), pd.DataFrame(diagnostics))


def patient_comparison(patients, comparisons, pooled_deltas):
    measures = ["mae", "balanced_mae", *(f"{name}_mae" for name in RANGES)]
    keys = ["scenario", "horizon_min", "patient_id"]
    deltas = paired_changes(patients[patients.scope.eq("endpoint")], comparisons, measures, keys)
    grouped = aggregate_across_seeds(deltas, ["experiment", "reference", *keys], measures)
    rows = []
    for (name, reference, scenario, horizon), group in grouped.groupby(["experiment", "reference", *keys[:-1]]):
        pooled = pooled_deltas[
            pooled_deltas.experiment.eq(name) & pooled_deltas.reference.eq(reference)
            & pooled_deltas.scenario.eq(scenario) & pooled_deltas.horizon_min.eq(horizon)
        ]
        for metric in measures:
            values = group[f"{metric}_mean"].dropna()
            rows.append({"experiment": name, "reference": reference, "scenario": scenario, "horizon_min": horizon,
                         "metric": metric, "patients_evaluable": len(values), "patients_improved": int(values.lt(0).sum()),
                         "seeds_evaluable": int(pooled[metric].notna().sum()), "seeds_improved": int(pooled[metric].lt(0).sum()),
                         "median_patient_change": values.median()})
    return deltas, grouped, pd.DataFrame(rows)


def cost_summary(runs, cost):
    trained = runs[runs.optimizer_updates.gt(0)].copy()
    trained["wall_seconds"] = trained.training_wall_seconds.fillna(trained.runtime_seconds)
    trained["seconds_per_update"] = trained.wall_seconds / trained.optimizer_updates
    group = aggregate_across_seeds(trained, ["experiment"], ["wall_seconds", "seconds_per_update"])
    latency = cost.pivot(index="experiment", columns="batch_size", values="forecast_median_ms")
    latency = latency.rename(columns={size: f"forecast_batch_{size}_ms" for size in latency.columns})
    result = cost.groupby("experiment")[["tokens", "encoder_parameters"]].first().join(latency)
    return result.reset_index().merge(group, how="left", on="experiment", validate="one_to_one")


def write_report(endpoint, diagnostic, differences, stability, acceptance, cost, config, preparation):
    candidates = tuple(config["experiments"])
    experiments = (*HISTORICAL, *candidates)
    at60 = endpoint[endpoint.horizon_min.eq(60)].set_index(["scenario", "experiment"])
    known, deployment = (at60.loc[scenario] for scenario in SCENARIOS)
    winner = known.loc[list(candidates), "balanced_mae_mean"].idxmin()
    deploy_winner = deployment.loc[list(candidates), "balanced_mae_mean"].idxmin()
    passes = acceptance.groupby(["experiment", "scenario"]).accepted.sum().unstack()
    qualified = [name for name in candidates if passes.loc[name].eq(len(SEEDS)).all()]
    information_loss = preparation["bin_information_loss"]
    lines = [
        "# Phase 5 — preprocessing information loss", "",
        f"**{winner}** leads P1–P5 with known inputs at 60 minutes "
        f"({known.loc[winner, 'balanced_mae_mean']:.3f} mg/dL balanced MAE). "
        f"**{deploy_winner}** leads the new variants in the deployment proxy "
        f"({deployment.loc[deploy_winner, 'balanced_mae_mean']:.3f} mg/dL).", "",
        "## Audit and controls", "",
        f"Across {information_loss['completed_bins']:,} completed development history-window bins, "
        f"{100 * information_loss['bins_spanning_at_least_10_mg_dl_fraction']:.1f}% "
        "spanned at least 10 mg/dL. Averaging reduced the represented within-bin peak by "
        f"{information_loss['mean_peak_attenuation_mg_dl']:.2f} mg/dL on average. "
        f"{information_loss['event_bins']['bolus']['multiple_positive_rows']:,} bins contained multiple positive bolus rows. "
        f"Basal rate varied within {information_loss['basal_rate_varies_within_bin_count']:,} completed bins. "
        "The bin totals are recoverable using elapsed duration, while exact event placement and glucose shape are discarded. "
        "History overlap means a raw bin can appear in multiple windows.", "",
        "The archived recent_raw code path overlaps P1 tokenization. No matching T4 experiment was found for reuse. "
        "The [preprocessing audit](phase5_protocol.md) documents the original units, duration-weighted readout, and causal features.", "",
        "P4 and P5 exactly reproduced A0's inferred physiological parameters and both forecast trajectories on the 32-window development parity "
        "sample at initialization. Only the added features received newly fitted development normalization. All 15 runs matched "
        "the same-seed T4 update budgets and used the frozen T4 objective. Testing patients were excluded. "
        "The existing exploratory dataset hash override was retained.", "",
        "Threshold accuracy uses strict absolute error below 22 mg/dL for low and normal targets "
        "and below 30 mg/dL for high targets.", "",
        *endpoint_report(endpoint, experiments),
        *paired_report(differences, stability, passes, candidates),
        *diagnostic_report(diagnostic, experiments),
        "## Cost", "",
        "Training wall time sums completed epochs, including validation. Two full-resolution workers were "
        "resumed at epoch boundaries after reducing concurrency. Discarded partial epochs are excluded. "
        "Controls use archived timings and worker contention varies across runs. "
        "Inference is separately timed on a one-thread CPU, after warmup. Forecast times are milliseconds per batch "
        "for the history encoder and 120-minute simulation together.", "",
        format_table(cost.set_index("experiment").reindex(experiments).reset_index(), [
            "experiment", "tokens", "encoder_parameters", "wall_seconds_mean", "wall_seconds_std",
            "seconds_per_update_mean", "forecast_batch_1_ms", "forecast_batch_128_ms",
        ], 2), "",
        "## Interpretation", "",
        interpretation(winner, deploy_winner, known, deployment, qualified, stability, acceptance), "",
        "See [endpoint results](phase5/endpoint_mean_sd.csv) for range accuracy, recall, false alarms, misses and bias. "
        "[Diagnostic results](phase5/diagnostic_mean_sd.csv) include both modes at 30, 60 and 120 minutes. "
        "[Paired patient results](phase5/paired_patient_deltas_mean_sd.csv), "
        "[inference timings](phase5/inference_cost.csv) and [acceptance checks](phase5/acceptance_by_seed.csv) "
        "give the detailed comparisons.", "",
    ]
    (ROOT / "PHASE_5_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def paired_report(differences, stability, passes, candidates):
    at60 = differences[differences.horizon_min.eq(60)].pivot(
        index="experiment", columns=["scenario", "reference"], values="balanced_mae_mean",
    ).reindex(candidates)
    at60.columns = [f"{'known' if scenario == 'known_inputs' else 'deployment'} Δ vs {ref}"
                    for scenario, ref in at60.columns]
    for scenario in SCENARIOS:
        title = "Known passes" if scenario == "known_inputs" else "Deployment passes"
        at60[title] = passes[scenario].map(lambda count: f"{count}/3")
    per_patient = stability.query("reference == 'T4' and scenario == 'known_inputs' and horizon_min == 60")
    counts = per_patient.assign(
        patient_wins=lambda frame: frame.patients_improved.astype(str) + "/" + frame.patients_evaluable.astype(str),
        seed_wins=lambda frame: frame.seeds_improved.astype(str) + "/" + frame.seeds_evaluable.astype(str),
    )
    table = counts.pivot(index="experiment", columns="metric", values="patient_wins").reindex(candidates)
    table["pooled balanced seeds"] = counts[counts.metric.eq("balanced_mae")].set_index("experiment").seed_wins
    return [
        "## Matched effects and consistency", "",
        "60-minute balanced MAE deltas are candidate minus reference in mg/dL. "
        "Acceptance uses the original Phase 3/4 guardrails against A0 and A1.", "",
        format_table(at60.reset_index(), ["experiment", *at60.columns]), "",
        "Known-input 60-minute wins versus T4. Patient wins use each patient's seed-mean paired error. "
        "A balanced MAE comparison requires all three ranges. The last column counts pooled balanced-MAE seed wins.", "",
        table.reset_index().to_markdown(index=False), "",
    ]


def interpretation(winner, deploy_winner, known, deployment, qualified, stability, acceptance):
    texts = []
    for name, scenario, label, results in (
        (winner, SCENARIOS[0], "known-input", known),
        (deploy_winner, SCENARIOS[1], "deployment", deployment),
    ):
        mean_delta = results.loc[name, "balanced_mae_mean"] - results.loc["T4", "balanced_mae_mean"]
        paired = stability.query(
            "experiment == @name and reference == 'T4' and scenario == @scenario and horizon_min == 60"
        ).set_index("metric")
        overall = paired.loc["mae"]
        balanced = paired.loc["balanced_mae"]
        texts.append(
            f"{name}'s {label} balanced MAE changed by {mean_delta:+.3f} mg/dL versus T4, "
            f"with improvements in {balanced.seeds_improved}/{balanced.seeds_evaluable} seeds. "
            f"Its overall MAE improved for {overall.patients_improved}/{overall.patients_evaluable} patients."
        )
    richer = [name for name in ("P4", "P5") if
              known.loc[name, "balanced_mae_mean"] < known.loc["T4", "balanced_mae_mean"]
              and deployment.loc[name, "balanced_mae_mean"] < deployment.loc["T4", "balanced_mae_mean"]]
    raw = [name for name in ("P1", "P2", "P3") if
           known.loc[name, "balanced_mae_mean"] < known.loc["T4", "balanced_mae_mean"]
           and deployment.loc[name, "balanced_mae_mean"] < deployment.loc["T4", "balanced_mae_mean"]]
    if richer:
        texts.append(f"{', '.join(richer)} improved mean balanced MAE in both modes while keeping the bin layout. "
                     "This supports a contribution from glucose information discarded by averaging.")
    else:
        texts.append("The audit confirms information loss. The same-layout feature extensions did not establish "
                     "a mean balanced-MAE benefit in both modes.")
    if raw:
        texts.append(f"{', '.join(raw)} improved mean balanced MAE in both modes. Raw resolution changes "
                     "event timing, recurrent steps and the history readout together, so this comparison measures their joint effect.")
    winner_acceptance = acceptance[acceptance.experiment.eq(winner)]
    low_accuracy_failures = int((~winner_acceptance.low_accuracy_guard).sum())
    low_recall_failures = int((~winner_acceptance.low_recall_guard).sum())
    texts.append(f"{winner} missed the low-range accuracy guard in "
                 f"{low_accuracy_failures}/{len(winner_acceptance)} seed and mode checks "
                 f"and the low-recall guard in {low_recall_failures}/{len(winner_acceptance)}.")
    if qualified:
        followup = known.loc[qualified, "balanced_mae_mean"].idxmin()
        texts.append(f"{followup} is the highest-ranked variant that passed all three seeds in both modes. Keep A0 in production.")
    else:
        texts.append("Every variant missed at least one guardrail across seeds or modes. Keep A0 in production.")
    return " ".join(texts)


def generate_report():
    _, _, calibration, config, provenance = context()
    preparation = checked_preparation(provenance)
    benchmark_data = read_json(BENCHMARK)
    if benchmark_data["identity"] != benchmark_identity(provenance) or sha256(BASELINE) != EXPECTED_CHECKPOINT_SHA:
        raise ValueError("Inference benchmark or A0 provenance does not match")
    tables, runs, diagnostics = load_results(config, provenance, calibration)
    candidates = tuple(config["experiments"])
    comparisons = tuple((name, reference) for name in candidates for reference in ("A0", "T4"))
    endpoints, acceptance = endpoint_results(
        tables["metrics"], tables["event_detection_metrics"], runs,
        experiments=(*HISTORICAL, *candidates), candidates=candidates,
    )
    endpoint = aggregate_across_seeds(endpoints, KEYS, ENDPOINT_MEASURES)
    deltas = paired_changes(endpoints, comparisons, ENDPOINT_MEASURES, KEYS[1:])
    differences = aggregate_across_seeds(deltas, [*KEYS, "reference"], ENDPOINT_MEASURES)
    diagnostic, paired_diagnostic, cohort_delta = cohort_summary(diagnostics, comparisons=comparisons)
    patient_rows = tables["per_patient_metrics"]
    measures = [metric for metric in ENDPOINT_MEASURES if metric in patient_rows]
    patient = aggregate_across_seeds(patient_rows, [*KEYS, "scope", "patient_id"], measures)
    patient_deltas, patient_mean, stability = patient_comparison(patient_rows, comparisons, deltas)
    inference_cost = pd.DataFrame(benchmark_data["rows"])
    cost = cost_summary(runs, inference_cost)
    RESULTS.mkdir(exist_ok=True)
    outputs = {
        **tables, "training_runs": runs, "endpoint_by_seed": endpoints, "endpoint_mean_sd": endpoint,
        "paired_endpoint_deltas_by_seed": deltas, "paired_endpoint_deltas_mean_sd": differences,
        "diagnostic_by_seed": diagnostics, "diagnostic_mean_sd": diagnostic,
        "paired_diagnostic_deltas_by_seed": paired_diagnostic, "paired_diagnostic_deltas_mean_sd": cohort_delta,
        "per_patient_mean_sd": patient, "paired_patient_deltas_by_seed": patient_deltas,
        "paired_patient_deltas_mean_sd": patient_mean, "patient_seed_consistency": stability,
        "acceptance_by_seed": acceptance, "inference_cost": inference_cost, "cost_summary": cost,
    }
    for name, frame in outputs.items():
        frame.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(RESULTS / "provenance.json", {**benchmark_identity(provenance), **benchmark_data["environment"]})
    write_report(endpoint, diagnostic, differences, stability, acceptance, cost, config, preparation)
