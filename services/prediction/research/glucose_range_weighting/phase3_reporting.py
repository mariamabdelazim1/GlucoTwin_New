"""Phase 3 validation comparisons using the existing Phase 1/2 metric helpers."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import torch

from common import (
    BASELINE, CHECKPOINTS, EXPECTED_CHECKPOINT_SHA, HORIZON_INDEX, PREDICTIONS, RANGES,
    ROOT, build_model, build_windows, load_research_data, predict_dataset, read_json, sha256, write_json,
)
from phase2_reporting import ENDPOINT_MEASURES, aggregate_across_seeds, endpoint_results, mean_sd_matrix, paired_changes
from run_experiment import format_table
from run_phase3 import (
    CALIBRATION, CANDIDATES, HISTORICAL, PHASE2_COMMIT, RESULTS, SCENARIOS, SEEDS, TABLES, WORK,
    checked_calibration, context, run_identity, run_path,
)
from transition_loss import A1_MULTIPLIERS
from transition_metrics import CONDITIONS, TRANSITIONS, diagnostic_rows

EXPERIMENTS = (*HISTORICAL, *CANDIDATES)
REFERENCES = tuple((name, reference) for name in CANDIDATES for reference in ("A0", "A1"))
KEYS = ["experiment", "scenario", "horizon_min"]
DIAGNOSTIC_MEASURES = (
    "mae", "bias", "threshold_accuracy", "slope_mae_mg_dl_min", "opposite_direction_rate", "direction_error_rate",
)
REFERENCE_CACHE = WORK / "reference_diagnostics.json"


def evaluate_references():
    original, settings, provenance = context()
    data = load_research_data()
    validation = build_windows(data.frame, "validation", stride=original["window_stride_steps"])
    if len(validation.dataset) != provenance["validation_windows"]:
        raise ValueError("Historical validation window counts differ from Phase 3")
    validation_targets = validation.dataset.tensors[2].numpy()
    historical = historical_rows("metrics")
    torch.set_num_threads(original["threads"])
    rows = []
    counts = {"archived_trajectories": 0, "replayed_checkpoints": 0}
    for name in HISTORICAL:
        for seed in (42,) if name == "A0" else SEEDS:
            model = None
            for scenario in SCENARIOS:
                archived = PREDICTIONS / f"{name}_seed{seed}_{scenario}.npz"
                if archived.exists() and name != "S2":
                    with np.load(archived) as saved:
                        prediction, target = saved["prediction"], saved["target"]
                    counts["archived_trajectories"] += 1
                else:
                    if model is None:
                        model = build_model(data.final)
                        if name != "A0":
                            folder = CHECKPOINTS if (name == "A1" or (name == "W1" and seed == 42)) else (
                                ROOT / "outputs/phase2/checkpoints"
                            )
                            checkpoint = torch.load(folder / f"{name}_seed{seed}_best.pt",
                                                    map_location="cpu", weights_only=True)
                            if checkpoint["source_checkpoint_sha256"] != provenance["checkpoint_sha256"]:
                                raise ValueError(f"Historical checkpoint source differs for {name} seed {seed}")
                            model.load_state_dict(checkpoint["state_dict"], strict=True)
                    prediction, target, _ = predict_dataset(model, validation.dataset, scenario=scenario)
                    counts["replayed_checkpoints"] += 1
                if not np.array_equal(target, validation_targets):
                    raise ValueError(f"Historical target alignment differs for {name} seed {seed}")
                previous = historical[(historical.experiment == name) & (historical.seed == seed)
                                      & (historical.scenario == scenario) & (historical.scope == "endpoint")
                                      & (historical.aggregation == "pooled")].set_index("horizon_min")
                for minutes, index in HORIZON_INDEX.items():
                    measured = np.abs(prediction[:, index].astype(np.float64) - target[:, index]).mean()
                    if abs(measured - previous.loc[minutes, "mae"]) > 0.00003:
                        raise ValueError(f"Historical replay disagrees with committed MAE for {name} seed {seed}")
                rows.extend({"experiment": name, "seed": seed, **row} for row in diagnostic_rows(
                    scenario, prediction, target, validation, settings["evaluation"],
                ))
    WORK.mkdir(parents=True, exist_ok=True)
    write_json(REFERENCE_CACHE, {"identity": reference_identity(provenance), "counts": counts, "diagnostics": rows})
    print(f"Historical diagnostics verified for {len(historical_rows('training_runs'))} configurations/seeds.", flush=True)


def reference_identity(provenance):
    return {**provenance, "phase2_base_commit": PHASE2_COMMIT,
            "phase3_calibration_sha256": sha256(CALIBRATION),
            "reference_metrics_sha256": sha256(ROOT / "phase2/metrics.csv")}


def historical_rows(name):
    frame = pd.read_csv(ROOT / "phase2" / f"{name}.csv")
    return frame[frame.experiment.isin(HISTORICAL)].copy()


def load_results(original, provenance):
    saved_references = read_json(REFERENCE_CACHE)
    if saved_references["identity"] != reference_identity(provenance):
        raise ValueError("Historical diagnostics have incompatible provenance")
    tables = {key: [historical_rows(key)] for key in TABLES}
    runs = historical_rows("training_runs").to_dict(orient="records")
    controls = historical_rows("training_runs").query("experiment == 'A1'").set_index("seed")
    diagnostics = saved_references["diagnostics"]
    for name in CANDIDATES:
        for seed in SEEDS:
            control = controls.loc[seed]
            saved = read_json(run_path(name, seed))
            if saved["signature"] != run_identity(name, seed, control, provenance):
                raise ValueError(f"Incompatible Phase 3 evaluation for {name} seed {seed}")
            run = saved["run"]
            if (run["actual_epochs"] != control.actual_epochs or run["optimizer_updates"] != control.optimizer_updates
                    or run["training_windows"] != provenance["development_windows"]
                    or run["multipliers"] != A1_MULTIPLIERS
                    or run["optimizer_updates"] != run["actual_epochs"] * math.ceil(
                        provenance["development_windows"] / original["batch_size"]
                    )):
                raise ValueError(f"Training comparison differs from A1 for {name} seed {seed}")
            runs.append(run)
            diagnostics.extend({"experiment": name, "seed": seed, **row} for row in saved["diagnostics"])
            for key in TABLES:
                tables[key].append(pd.DataFrame.from_records(saved["tables"][key]))
    return ({key: pd.concat(frames, ignore_index=True) for key, frames in tables.items()},
            pd.DataFrame(runs), pd.DataFrame(diagnostics), saved_references["counts"])


def cohort_summary(diagnostics, *, comparisons=REFERENCES):
    keys = ["scenario", "horizon_min", "cohort"]
    if diagnostics.duplicated(["experiment", "seed", *keys]).any():
        raise AssertionError("Duplicate diagnostic cohort")
    counts = diagnostics.groupby(keys)[["n", "direction_n"]]
    if not counts.nunique().eq(1).all().all():
        raise AssertionError("Diagnostic cohorts differ between evaluations")
    paired = paired_changes(diagnostics, comparisons, DIAGNOSTIC_MEASURES, keys)
    means = aggregate_across_seeds(diagnostics, [*KEYS, "cohort"], DIAGNOSTIC_MEASURES)
    means = means.merge(counts.first().reset_index(), on=keys, validate="many_to_one")
    return means, paired, aggregate_across_seeds(paired, [*KEYS, "cohort", "reference"], DIAGNOSTIC_MEASURES)


def write_report(endpoint, diagnostic, acceptance, calibration, runs):
    known60 = select(endpoint, "known_inputs")
    deploy60 = select(endpoint, "deployment_no_new_events")
    winner = known60.loc[list(CANDIDATES), "balanced_mae_mean"].idxmin()
    deployment_winner = deploy60.loc[list(CANDIDATES), "balanced_mae_mean"].idxmin()
    known_acceptance = acceptance[acceptance.scenario.eq("known_inputs")]
    deployment_acceptance = acceptance[acceptance.scenario.eq("deployment_no_new_events")]
    passed = known_acceptance.groupby("experiment").accepted.sum()
    deployment_passed = deployment_acceptance.groupby("experiment").accepted.sum()
    eligible = [name for name in CANDIDATES if passed[name] == deployment_passed[name] == len(SEEDS)]
    lines = [
        "# Phase 3 — transition-aware training", "",
        f"**{winner}** ranks first among T1–T4 on mean known-input 60-minute balanced MAE "
        f"({known60.loc[winner, 'balanced_mae_mean']:.3f} mg/dL). "
        f"**{deployment_winner}** leads the new candidates in the no-new-events deployment proxy "
        f"({deploy60.loc[deployment_winner, 'balanced_mae_mean']:.3f} mg/dL).",
        "",
        "## Setup", "",
        "Exploratory results use the existing dataset hash override and the original 36,499 development and "
        "10,881 validation windows. Testing patients were excluded. All 12 runs started independently from A0 "
        "and matched the total optimizer updates of their same-seed A1 control. Checkpoint selection still uses "
        "unmodified first-hour validation balanced MAE, so the selected epoch may differ from A1.",
        "",
        "T1 multiplies the existing pointwise weight by 2 only for a normal origin and an out-of-range "
        "actual target at that step. T2, T3 and T4 add one auxiliary loss each. Their coefficients were "
        "set using 2,048 development windows before training. Each weighted auxiliary was 20% of the A1 "
        "forecast loss at frozen A0 on that calibration sample.",
        "",
        " | ".join(["T1 transition multiplier 2.0", *[
            f"{name} coefficient {value:.5f}" for name, value in calibration["coefficients"].items()
        ]]),
        "",
        "## Forecast accuracy", "",
        "Accuracy uses strict absolute errors below 22 mg/dL for low and normal targets and below 30 mg/dL "
        "for high targets. Balanced metrics average each range equally. A0 has one deterministic evaluation.",
        "",
    ]
    for scenario, comparison in zip(SCENARIOS, (known60, deploy60)):
        subset = endpoint[endpoint.scenario.eq(scenario)]
        overall = subset.pivot(index="experiment", columns="horizon_min", values="mae_mean").reindex(EXPERIMENTS)
        lines.extend([f"### {scenario.replace('_', ' ').capitalize()}", "",
                      "Overall MAE in mg/dL (mean ± SD).", "", mean_sd_matrix(overall, subset, "mae"), "",
                      "60-minute MAE in mg/dL by range.", "",
                      format_table(comparison.reset_index(), ["experiment", "low_mae_mean", "normal_mae_mean",
                                                             "high_mae_mean", "balanced_mae_mean"], 3), "",
                      "60-minute threshold accuracy by range (%).", "",
                      accuracy_table(comparison), ""])
    lines.extend(["## Transitions and rapid changes", "",
                  "Groups use the measured origin and actual endpoint. Post-event windows start within 30 minutes of the last "
                  "meal or bolus. Rapid recent change uses the observed 15-minute pre-origin slope. Rapid future change "
                  "is an evaluation-only grouping of the observed origin-to-endpoint slope. "
                  "Rates near zero are excluded from direction errors as specified in the protocol.", ""])
    cohort_counts = diagnostic[
        diagnostic.horizon_min.eq(60) & diagnostic.scenario.eq("known_inputs") & diagnostic.experiment.eq("A0")
    ].set_index("cohort").n
    lines.extend(["60-minute transition window counts are " + ", ".join(
        f"{name.replace('_to_', ' → ')} {cohort_counts.loc[name]:,}" for name in TRANSITIONS
    ) + ".", ""])
    for scenario in SCENARIOS:
        data = diagnostic[diagnostic.scenario.eq(scenario) & diagnostic.horizon_min.eq(60)]
        transitions = data.pivot(index="experiment", columns="cohort", values="mae_mean").reindex(EXPERIMENTS)
        lines.extend([f"### {scenario.replace('_', ' ').capitalize()}", "",
                      "Mean 60-minute transition MAE in mg/dL.", "",
                      format_table(transitions.reset_index(), ["experiment", *TRANSITIONS], 2), "",
                      "Mean 60-minute MAE in mg/dL for rapid changes and post-event windows.", "",
                      format_table(transitions.reset_index(), ["experiment", *CONDITIONS], 2), ""])
    path_metrics = diagnostic[diagnostic.horizon_min.eq(60) & diagnostic.cohort.eq("all")]
    direction = path_metrics.pivot(index="experiment", columns="scenario", values="direction_error_rate_mean").mul(100)
    slope = path_metrics.pivot(index="experiment", columns="scenario", values="slope_mae_mg_dl_min_mean")
    dynamics = pd.DataFrame({
        "Known slope MAE": slope["known_inputs"],
        "Deployment slope MAE": slope["deployment_no_new_events"],
        "Known direction error (%)": direction["known_inputs"],
        "Deployment direction error (%)": direction["deployment_no_new_events"],
    }).reindex(EXPERIMENTS)
    lines.extend(["### Five-minute changes through 60 minutes", "",
                  "Slope MAE is in mg/dL per minute. Direction errors include flat predictions on eligible actual moves.", "",
                  format_table(dynamics.reset_index(), ["experiment", *dynamics.columns], 3), ""])
    lines.extend(["## Acceptance and recommendation", "",
                  "Known-input passes out of three seeds: " + ", ".join(f"{n} {int(passed[n])}/3" for n in CANDIDATES) + ".",
                  "",
                  "Deployment passes out of three seeds: " + ", ".join(f"{n} {int(deployment_passed[n])}/3" for n in CANDIDATES) + ".",
                  "",
                  outcome_text(winner, known60, diagnostic, known_acceptance), ""])
    if eligible:
        recommended = min(eligible, key=lambda name: known60.loc[name, "balanced_mae_mean"])
        lines.extend([
            f"**{recommended} is the recommended research candidate.** It passed every guardrail on all "
            "three seeds in both modes. Keep A0 in production.",
            "",
        ])
    else:
        lines.extend(["Keep A0 in production. Every candidate missed at least one guardrail across the seeds and input modes.", ""])
    lines.extend([
                  "See the [seed-level acceptance checks](phase3/acceptance_by_seed.csv) for all guardrails.", "",
                  "See [all endpoint metrics](phase3/endpoint_mean_sd.csv) for 30-, 60- and 120-minute metrics, including "
                  "event recall, false alarms, misses and signed bias. [Diagnostic metrics](phase3/diagnostic_mean_sd.csv) "
                  "include counts, 5-minute slope MAE and direction errors by cohort and horizon, in both modes. "
                  "[Patient results](phase3/per_patient_mean_sd.csv) report mean and sample SD across the same seeds.", "",
                  "Training used the same batch sizes and "+"/".join(
                      str(int(value)) for value in runs.query("experiment == 'A1'").sort_values("seed").optimizer_updates
                  ) + " optimizer updates for seeds 42/123/2026, respectively.", ""])
    (ROOT / "PHASE_3_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def select(endpoint, scenario):
    return endpoint[endpoint.scenario.eq(scenario) & endpoint.horizon_min.eq(60)].set_index("experiment").reindex(EXPERIMENTS)


def accuracy_table(comparison):
    columns = [f"{name}_threshold_accuracy_mean" for name in (*RANGES, "balanced")]
    table = comparison[columns].mul(100).rename(columns=dict(zip(columns, (*RANGES, "balanced"))))
    return format_table(table.reset_index(), ["experiment", *RANGES, "balanced"], 2)


def outcome_text(winner, scores, diagnostic, acceptance):
    candidate = acceptance[acceptance.experiment.eq(winner)]
    failed = [key for key in candidate.columns if key not in {"experiment", "seed", "scenario", "accepted"}
              and not candidate[key].all()]
    ma = scores.loc[winner, "normal_mae_mean"] - scores.loc["A1", "normal_mae_mean"]
    rows = diagnostic[diagnostic.scenario.eq("known_inputs") & diagnostic.horizon_min.eq(60)]
    cohorts = rows.pivot(index="experiment", columns="cohort", values="mae_mean")
    delta = cohorts.loc[winner] - cohorts.loc["A1"]
    best_high = cohorts.loc[list(CANDIDATES), "normal_to_high"].idxmin()
    best_low = cohorts.loc[list(CANDIDATES), "normal_to_low"].idxmin()
    steps = rows[rows.cohort.eq("all")].set_index("experiment")
    slope_delta = steps.loc[winner, "slope_mae_mg_dl_min_mean"] - steps.loc["A1", "slope_mae_mg_dl_min_mean"]
    direction_delta = 100 * (steps.loc[winner, "direction_error_rate_mean"] - steps.loc["A1", "direction_error_rate_mean"])
    text = (
        f"Relative to A1, {winner} changed normal-to-high MAE by {delta.normal_to_high:+.2f} mg/dL and "
        f"normal-to-low MAE by {delta.normal_to_low:+.2f} mg/dL. On all 60-minute windows "
        f"the changes were {ma:+.2f} mg/dL for normal-range MAE, {slope_delta:+.3f} mg/dL/min for slope MAE, "
        f"and {direction_delta:+.2f} percentage points for direction errors."
    )
    if failed:
        text += " Its known-input failures across seeds were " + ", ".join(key.replace("_", " ") for key in failed) + "."
    text += f" Among the new objectives, {best_high} had the lowest normal-to-high MAE and {best_low} had the lowest normal-to-low MAE."
    return text


def generate_report():
    original, _, provenance = context()
    calibration = checked_calibration(provenance)
    if sha256(BASELINE) != EXPECTED_CHECKPOINT_SHA:
        raise ValueError("A0 integrity check failed")
    tables, runs, diagnostics, reference_counts = load_results(original, provenance)
    endpoints, acceptance = endpoint_results(
        tables["metrics"], tables["event_detection_metrics"], runs,
        experiments=EXPERIMENTS, candidates=CANDIDATES,
    )
    endpoint = aggregate_across_seeds(endpoints, KEYS, ENDPOINT_MEASURES)
    paired = paired_changes(endpoints, REFERENCES, ENDPOINT_MEASURES, KEYS[1:])
    diagnostic, cohort_pairs, cohort_delta = cohort_summary(diagnostics)
    measures = [metric for metric in ENDPOINT_MEASURES if metric in tables["per_patient_metrics"]]
    patient = aggregate_across_seeds(tables["per_patient_metrics"], [*KEYS, "scope", "patient_id"], measures)
    RESULTS.mkdir(exist_ok=True)
    outputs = {
        **tables, "training_runs": runs, "endpoint_by_seed": endpoints, "endpoint_mean_sd": endpoint,
        "paired_endpoint_deltas_by_seed": paired,
        "paired_endpoint_deltas_mean_sd": aggregate_across_seeds(paired, [*KEYS, "reference"], ENDPOINT_MEASURES),
        "diagnostic_by_seed": diagnostics, "diagnostic_mean_sd": diagnostic,
        "paired_diagnostic_deltas_by_seed": cohort_pairs, "paired_diagnostic_deltas_mean_sd": cohort_delta,
        "per_patient_mean_sd": patient, "acceptance_by_seed": acceptance,
    }
    for name, frame in outputs.items():
        frame.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(RESULTS / "provenance.json", {**reference_identity(provenance), **reference_counts})
    write_report(endpoint, diagnostic, acceptance, calibration, runs)
