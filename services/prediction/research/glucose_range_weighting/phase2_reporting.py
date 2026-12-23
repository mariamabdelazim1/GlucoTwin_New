"""Aggregate Phase 2 runs and compare each sampler with its paired control."""
from __future__ import annotations

import math

import pandas as pd

from common import BASELINE, CONFIG_PATH, EXPECTED_CHECKPOINT_SHA, RANGES, ROOT, read_json, sha256, write_json
from run_experiment import acceptance_table, build_comparison, format_table
from run_phase2 import (
    EXPERIMENTS, RESULTS, REUSED, SAMPLING, SEEDS, TABLES,
    phase1_provenance, reuse_runs, run_path, signature,
)

SCENARIOS = ("known_inputs", "deployment_no_new_events")
REFERENCES = {"W1": "A1", **{name: reference for name, (reference, _) in SAMPLING.items()}}
ENDPOINT_MEASURES = (
    "mae", "threshold_accuracy", "balanced_mae", "balanced_threshold_accuracy", "bias",
    *(f"{name}_{metric}" for name in RANGES for metric in ("mae", "threshold_accuracy", "bias")),
    "low_recall", "high_recall", "low_false_positive_rate", "high_false_positive_rate",
    "false_low_count", "missed_low_count", "false_high_count", "missed_high_count",
)


def load_results(config: dict, provenance: dict):
    tables = {}
    for key in TABLES:
        saved = pd.read_csv(ROOT / f"{key}.csv")
        tables[key] = [saved[[pair in REUSED for pair in zip(saved.experiment, saved.seed)]]]

    reused = reuse_runs(provenance)
    steps_per_epoch = math.ceil(provenance["development_windows"] / config["batch_size"])
    sampled_rows = []
    previous_counts = pd.read_csv(ROOT / "glucose_distribution.csv").query("split == 'development' and scope == '60m'")
    raw_counts = previous_counts.set_index("range")["count"].astype(int).to_dict()
    runs = []
    for run in reused.to_dict(orient="records"):
        epochs = int(run["actual_epochs"])
        runs.append({**run, "source": "phase1", "optimizer_updates": epochs * steps_per_epoch,
                     "selected_checkpoint_updates": int(run["best_epoch"]) * steps_per_epoch})
        if epochs:
            sampled_rows.extend(draw_rows(run["experiment"], int(run["seed"]), {
                name: raw_counts[name] * epochs for name in RANGES
            }, epochs, raw_counts, None))

    epochs_by_run = {(row["experiment"], int(row["seed"])): int(row["actual_epochs"]) for row in runs}
    for seed in SEEDS:
        for name in ("W1", *SAMPLING):
            if (name, seed) in REUSED:
                continue
            reference = SAMPLING[name][0] if name in SAMPLING else None
            budget = epochs_by_run[(reference, seed)] if reference else None
            saved = read_json(run_path(name, seed))
            if saved["signature"] != signature(name, seed, budget, provenance):
                raise ValueError(f"Incompatible evaluation for {name} seed {seed}")
            run = saved["run"]
            epochs = int(run["actual_epochs"])
            if (budget is not None and epochs != budget) or run["optimizer_updates"] != epochs * steps_per_epoch:
                raise ValueError(f"Optimizer budget mismatch for {name} seed {seed}")
            expected_weights = {"low": 1.25, "normal": 1.0, "high": 3.0} if name.startswith("W1") else {
                "low": 1.0, "normal": 1.0, "high": 2.0,
            }
            if run["effective_weights"] != expected_weights:
                raise ValueError(f"Glucose loss weights differ for {name} seed {seed}")
            epochs_by_run[(name, seed)] = epochs
            runs.append(run)
            sampled_rows.extend(draw_rows(name, seed, saved["draws"], epochs, raw_counts,
                                          SAMPLING[name][1] if name in SAMPLING else None))
            for key in TABLES:
                tables[key].append(pd.DataFrame(saved["tables"][key]))
    merged = {key: pd.concat(parts, ignore_index=True) for key, parts in tables.items()}
    return merged, pd.DataFrame(runs), pd.DataFrame(sampled_rows)


def draw_rows(experiment, seed, counts, epochs, reference_counts, percentages):
    total = sum(counts.values())
    if total != epochs * sum(reference_counts.values()):
        raise AssertionError("Number of development draws differs from the training budget")
    rows = []
    for index, name in enumerate(RANGES):
        target = percentages[index] if percentages else 100 * reference_counts[name] / sum(reference_counts.values())
        observed = 100 * counts[name] / total
        if abs(observed - target) > 0.1:
            raise AssertionError(f"Unexpected sampled distribution for {experiment} and {name}")
        rows.append({"experiment": experiment, "seed": seed, "range": name, "draws": counts[name],
                     "total_draws": total, "observed_percent": observed, "target_percent": target})
    return rows


def endpoint_results(metrics, detection, runs, *, experiments=EXPERIMENTS, candidates=tuple(REFERENCES)):
    expected_runs = {("A0", 42), *((name, seed) for name in experiments if name != "A0" for seed in SEEDS)}
    if set(zip(runs.experiment, runs.seed)) != expected_runs or len(runs) != len(expected_runs):
        raise AssertionError("Missing or duplicated experiment runs")
    compares, acceptances = [], []
    for seed in SEEDS:
        # A0 is measured once. Other seed labels on its rows are only for paired acceptance.
        seed_metric = with_frozen_baseline(metrics, seed)
        seed_detection = with_frozen_baseline(detection, seed)
        for scenario in SCENARIOS:
            comparison = build_comparison(seed_metric, seed_detection, seed=seed, scenario=scenario)
            if len(comparison) != len(experiments) * 3 or comparison.duplicated(["experiment", "horizon_min"]).any():
                raise AssertionError(f"Incomplete {scenario} validation metrics for seed {seed}")
            for _, group in comparison.groupby("horizon_min"):
                if (group[["n", "low_n", "normal_n", "high_n"]].nunique() != 1).any():
                    raise AssertionError("Validation distributions differ between experiments")
            checks = acceptance_table(comparison, seed_metric, runs[runs.seed.eq(seed)],
                                      candidates=list(candidates), seed=seed, scenario=scenario)
            acceptances.append(checks.assign(seed=seed, scenario=scenario))
            compares.append(comparison if seed == 42 else comparison[comparison.experiment.ne("A0")])
    return pd.concat(compares, ignore_index=True), pd.concat(acceptances, ignore_index=True)


def with_frozen_baseline(frame: pd.DataFrame, seed: int) -> pd.DataFrame:
    current = frame[frame.seed.eq(seed)]
    if seed == 42:
        return current
    return pd.concat([current, frame[frame.experiment.eq("A0")].assign(seed=seed)], ignore_index=True)


def aggregate_across_seeds(frame, group_by, measures):
    groups = frame.groupby(group_by, sort=False, dropna=False)
    aggregates = groups[list(measures)].agg(["mean", "std"])
    aggregates.columns = [f"{measure}_{stat}" for measure, stat in aggregates.columns]
    return aggregates.join(groups.seed.nunique().rename("seed_count")).reset_index()


def paired_comparison(endpoints):
    return paired_changes(endpoints, REFERENCES.items(), ENDPOINT_MEASURES, ["scenario", "horizon_min"])


def paired_changes(frame, comparisons, measures, keys):
    match = ["seed", *keys]
    parts = []
    for name, reference in comparisons:
        base = frame[frame.experiment.eq(reference)]
        if reference == "A0":
            base = pd.concat([base.assign(seed=seed) for seed in SEEDS], ignore_index=True)
        base = base.set_index(match)
        candidate = frame[frame.experiment.eq(name)].set_index(match)
        if base.index.has_duplicates or candidate.index.has_duplicates or set(base.index) != set(candidate.index):
            raise ValueError(f"Unmatched paired rows for {name} and {reference}")
        deltas = candidate[list(measures)] - base[list(measures)]
        parts.append(deltas.reset_index().assign(experiment=name, reference=reference))
    return pd.concat(parts, ignore_index=True)


def report_text(summary, acceptance, sampling, paired, patient_summary, runs, provenance):
    m60 = summary[(summary.scenario.eq("known_inputs")) & (summary.horizon_min.eq(60))].set_index("experiment")
    best = m60.balanced_mae_mean.idxmin()
    passed = acceptance[acceptance.scenario.eq("known_inputs")].groupby("experiment").accepted.sum()
    lines = [
        "# Phase 2 — balanced batch sampling and W1 verification",
        "",
        "Exploratory GRU–Hovorka validation on the same dataset hash override as Phases 0 and 1. "
        "A0 is the frozen application model. The experiment uses the original validation split and excludes testing patients.",
        "",
        f"Development has {provenance['development_windows']:,} windows. Validation has "
        f"{provenance['validation_windows']:,} windows. Training labels are the actual +60-minute glucose range. "
        "Each balanced batch uses integer quotas, shuffled draws from each range, and another shuffled pass through a range when it is exhausted. "
        "S1 and S2 retain A1’s effective weights (1×, 1×, 2×). The W1 combinations retain (1.25×, 1×, 3×).",
        "",
        "Each sampled run starts from A0 and matches its same-seed control’s total optimizer updates. "
        "S1 and S2 match A1. W1+S1 and W1+S2 match W1. Phase 1 early stopping produced different control budgets. "
        "Each sampled run applies the original validation-based checkpoint selection rule within its matched budget, so selected checkpoints can come from different epochs.",
        "",
        "## Verification",
        "",
    ]
    sample_table = sampling.groupby(["experiment", "range"], sort=False).observed_percent.mean().unstack().reindex(EXPERIMENTS[1:])
    lines.extend([format_table(sample_table.reset_index(), ["experiment", *RANGES], 2),
                  "", "Percentages are averaged across seeds. See [the sampling audit](phase2/sampling_distribution.csv) for exact draw counts. "
                  "Every batch matched its integer quotas during training.",
                  "",
                  format_table(runs.pivot(index="experiment", columns="seed", values="optimizer_updates")
                               .reindex(EXPERIMENTS).reset_index(), ["experiment", *SEEDS], 0),
                  "", "A0 has one deterministic evaluation. Trained rows use seeds 42, 123, and 2026.",
                  "", "## Validation results", "",
                  "Threshold accuracy uses absolute error <22 mg/dL for actual low and normal targets, and <30 mg/dL for actual high targets. "
                  "Balanced metrics average the three ranges equally. The deployment proxy retains scheduled basal and origin events and suppresses later boluses and meals.", ""])
    for scenario in SCENARIOS:
        lines.extend([f"### {scenario.replace('_', ' ').capitalize()}", ""])
        subset = summary[summary.scenario.eq(scenario)]
        table = subset.pivot(index="experiment", columns="horizon_min", values="mae_mean").reindex(EXPERIMENTS)
        lines.extend(["Overall MAE in mg/dL (mean ± sample SD across seeds).", "",
                      mean_sd_matrix(table, subset, "mae"), ""])
        comparison = subset[subset.horizon_min.eq(60)].set_index("experiment").reindex(EXPERIMENTS)
        lines.extend(["60-minute mean MAE (mg/dL) by target range.", "",
                      format_table(comparison.reset_index(), ["experiment", "low_mae_mean", "normal_mae_mean",
                                                             "high_mae_mean", "balanced_mae_mean"], 2), ""])
        accuracy_columns = ["low_threshold_accuracy_mean", "normal_threshold_accuracy_mean",
                            "high_threshold_accuracy_mean", "balanced_threshold_accuracy_mean"]
        accuracy = comparison[accuracy_columns].mul(100).rename(columns={
            column: column.removesuffix("_threshold_accuracy_mean") for column in accuracy_columns
        })
        lines.extend(["60-minute mean threshold accuracy (%) by target range.", "",
                      format_table(accuracy.reset_index(), ["experiment", *RANGES, "balanced"], 2), ""])
    lines.extend(["## Paired effects at 60 minutes", "",
                  "Deltas are candidate minus same-seed control. Negative MAE is an improvement. "
                  "Accuracy and recall deltas are expressed in percentage points.", ""])
    selected = paired[(paired.scenario.eq("known_inputs")) & (paired.horizon_min.eq(60))].copy()
    for column in ("threshold_accuracy_mean", "balanced_threshold_accuracy_mean", "low_recall_mean", "high_recall_mean"):
        selected[column] *= 100
    lines.extend([format_table(selected, ["experiment", "reference", "balanced_mae_mean", "balanced_mae_std",
                                          "normal_mae_mean", "balanced_threshold_accuracy_mean",
                                          "low_recall_mean", "high_recall_mean", "false_high_count_mean"], 2), ""])
    deployment60 = summary[summary.scenario.eq("deployment_no_new_events") & summary.horizon_min.eq(60)]
    deployment_winner = deployment60.loc[deployment60.balanced_mae_mean.idxmin()]
    runner_up = m60.balanced_mae_mean.nsmallest(2).index[1]
    margin = m60.loc[runner_up, "balanced_mae_mean"] - m60.loc[best, "balanced_mae_mean"]
    lines.extend(["## Acceptance and recommendation", "",
                  f"**{best}** has the lowest mean known-input 60-minute balanced MAE ({m60.loc[best, 'balanced_mae_mean']:.3f} mg/dL), "
                  f"{margin:.3f} mg/dL below {runner_up}. **{deployment_winner.experiment}** leads the deployment proxy on the same metric "
                  f"({deployment_winner.balanced_mae_mean:.3f} mg/dL).",
                  "",
                  "Phase 1 guardrails passed by seed under known inputs: "
                  + ", ".join(f"{name} {int(passed[name])}/3" for name in REFERENCES) + ".",
                  "",
                  "See [the seed-level acceptance checks](phase2/acceptance_by_seed.csv) for individual failures. "
                  "The deployment columns apply the same thresholds as a supplementary check.",
                  ""])
    known_acceptance = acceptance[acceptance.scenario.eq("known_inputs")]
    guard_columns = [column for column in known_acceptance if column not in {"experiment", "seed", "scenario", "accepted"}]
    failures = known_acceptance.groupby("experiment")[guard_columns].apply(lambda frame: (~frame).sum())
    for name in REFERENCES:
        failed = [f"{guard.replace('_', ' ')} ({count}/3)" for guard, count in failures.loc[name].items() if count]
        if failed:
            lines.append(f"- {name} missed " + ", ".join(failed) + ".")
    lines.append("")
    lines.extend(conclusion_lines(m60, selected, passed, patient_summary))
    lines.extend(["", "See the full [endpoint means and standard deviations](phase2/endpoint_mean_sd.csv) and [seed-level endpoints](phase2/endpoint_by_seed.csv). "
                  "They include low, normal and high threshold accuracy, event recall, false and missed readings, and signed bias "
                  "for both input modes at 30, 60 and 120 minutes. [Patient-level means](phase2/per_patient_mean_sd.csv) preserve patient-level changes. "
                  "Balanced patient metrics require all three observed ranges.", ""])
    return "\n".join(lines)


def mean_sd_matrix(table, subset, metric):
    std = subset.pivot(index="experiment", columns="horizon_min", values=f"{metric}_std")
    result = table.copy().astype(object)
    for experiment in result.index:
        for horizon in result.columns:
            mean = table.loc[experiment, horizon]
            sd = std.loc[experiment, horizon]
            result.loc[experiment, horizon] = f"{mean:.2f}" if pd.isna(sd) else f"{mean:.2f} ± {sd:.2f}"
    return result.reset_index().to_markdown(index=False)


def conclusion_lines(m60, paired60, passed, patient_summary):
    w1 = paired60.set_index("experiment").loc["W1"]
    both = paired60[paired60.reference.eq("W1")].sort_values("balanced_mae_mean")
    better = [row.experiment for row in both.itertuples() if row.balanced_mae_mean < 0]
    sampling_result = (
        f"{' and '.join(better)} lowered mean 60-minute balanced MAE relative to W1."
        if better else "Neither sampled W1 variant lowered mean 60-minute balanced MAE relative to W1."
    )
    ranked = [
        f"W1 versus A1 changed balanced MAE by {w1.balanced_mae_mean:+.2f} ± {w1.balanced_mae_std:.2f} mg/dL across the three paired seeds.",
        "",
        sampling_result + " The changes in 60-minute normal MAE were " + " and ".join(
            f"{row.normal_mae_mean:+.2f} mg/dL for {row.experiment}" for row in both.itertuples()
        ) + ".",
    ]
    patient60 = patient_summary.query("scenario == 'known_inputs' and scope == 'endpoint' and horizon_min == 60")
    overall = patient60.pivot(index="patient_id", columns="experiment", values="mae_mean")
    candidate = both.iloc[0].experiment
    improvements = int((overall[candidate] < overall.W1).sum())
    ranked.extend(["", f"{candidate} had lower overall 60-minute MAE than W1 for {improvements} of {len(overall)} validation patients after averaging the paired seeds."])
    qualified = [name for name in REFERENCES if passed[name] == len(SEEDS)]
    if qualified:
        follow_up = min(qualified, key=lambda name: m60.loc[name, "balanced_mae_mean"])
        ranked.extend(["", f"Keep A0 in production. Prioritize {follow_up} for further research because it passed every known-input guardrail on all three seeds."])
    else:
        ranked.extend(["", "Keep A0 in production. Every candidate missed at least one known-input guardrail on at least one seed."])
    return ranked


def generate_report():
    config = read_json(CONFIG_PATH)
    provenance = phase1_provenance(config)
    if sha256(BASELINE) != EXPECTED_CHECKPOINT_SHA:
        raise ValueError("A0 checkpoint integrity check failed")
    tables, runs, sampling = load_results(config, provenance)
    endpoints, acceptance = endpoint_results(tables["metrics"], tables["event_detection_metrics"], runs)
    groups = ["experiment", "scenario", "horizon_min"]
    endpoint_mean_sd = aggregate_across_seeds(endpoints, groups, ENDPOINT_MEASURES)
    deltas = paired_comparison(endpoints)
    delta_summary = aggregate_across_seeds(deltas, [*groups, "reference"], ENDPOINT_MEASURES)
    patient_measures = tuple(measure for measure in ENDPOINT_MEASURES if measure in tables["per_patient_metrics"])
    patients = aggregate_across_seeds(tables["per_patient_metrics"],
                                      [*groups, "scope", "patient_id"], patient_measures)
    RESULTS.mkdir(exist_ok=True)
    outputs = {**tables, "training_runs": runs, "sampling_distribution": sampling,
               "endpoint_by_seed": endpoints, "endpoint_mean_sd": endpoint_mean_sd,
               "paired_deltas_by_seed": deltas, "paired_deltas_mean_sd": delta_summary,
               "per_patient_mean_sd": patients, "acceptance_by_seed": acceptance}
    for name, frame in outputs.items():
        frame.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(RESULTS / "provenance.json", provenance)
    (ROOT / "PHASE_2_REPORT.md").write_text(
        report_text(endpoint_mean_sd, acceptance, sampling, delta_summary, patients, runs, provenance),
        encoding="utf-8",
    )
