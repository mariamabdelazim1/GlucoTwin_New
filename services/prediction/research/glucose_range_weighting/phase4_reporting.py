"""Aggregate hard-example experiments using the Phase 1–3 evaluation helpers."""
from __future__ import annotations

import math

import pandas as pd

from common import BASELINE, EXPECTED_CHECKPOINT_SHA, RANGES, ROOT, read_json, sha256, write_json
from phase2_reporting import ENDPOINT_MEASURES, aggregate_across_seeds, endpoint_results, mean_sd_matrix, paired_changes
from phase3_reporting import KEYS, cohort_summary
from run_experiment import format_table
from run_phase3 import SCENARIOS
from run_phase4 import HISTORICAL, INITIAL_SCORES, RESULTS, SEEDS, TABLES, context, historical_rows, run_identity, run_path
from transition_loss import A1_MULTIPLIERS
from transition_metrics import CONDITIONS, TRANSITIONS


def load_results(original, calibration, config, provenance):
    tables = {key: [historical_rows(key)] for key in TABLES}
    runs = historical_rows("training_runs").to_dict(orient="records")
    controls = historical_rows("training_runs").set_index(["experiment", "seed"], drop=False)
    diagnostics = historical_rows("diagnostic_by_seed").to_dict(orient="records")
    previous_distribution = pd.read_csv(ROOT / "glucose_distribution.csv").query("split == 'development' and scope == '60m'")
    range_counts = previous_distribution.set_index("range")["count"].to_dict()
    epochs = []
    persistence = []
    scores_sha256 = sha256(INITIAL_SCORES)
    for name, settings in config["experiments"].items():
        reference = settings["control"]
        for seed in SEEDS:
            control = controls.loc[(reference, seed)]
            saved = read_json(run_path(name, seed))
            if (saved["signature"] != run_identity(name, seed, control, provenance)
                    or saved["a0_scores_sha256"] != scores_sha256):
                raise ValueError(f"Incompatible Phase 4 result for {name} seed {seed}")
            run = saved["run"]
            budget = int(control.actual_epochs) * math.ceil(provenance["development_windows"] / original["batch_size"])
            coefficient = calibration["coefficients"]["T4"] if reference == "T4" else None
            if (run["actual_epochs"] != control.actual_epochs or run["optimizer_updates"] != budget
                    or budget != control.optimizer_updates or run["reference"] != reference
                    or run["multipliers"] != A1_MULTIPLIERS or run["shape_coefficient"] != coefficient):
                raise ValueError(f"Training comparison differs from {reference} for {name} seed {seed}")
            check_epoch_audits(saved, run, settings, config, range_counts)
            runs.append(run)
            labels = {"experiment": name, "seed": seed}
            diagnostics.extend({**labels, **row} for row in saved["diagnostics"])
            epochs.extend({**labels, **row} for row in saved["mining_epochs"])
            persistence.extend({**labels, **row} for row in saved["persistence"])
            for key in TABLES:
                tables[key].append(pd.DataFrame.from_records(saved["tables"][key]))
    return ({key: pd.concat(parts, ignore_index=True) for key, parts in tables.items()},
            pd.DataFrame(runs), pd.DataFrame(diagnostics), pd.DataFrame(epochs), pd.DataFrame(persistence))


def check_epoch_audits(saved, run, settings, config, range_counts):
    rows = saved["mining_epochs"]
    if [row["epoch"] for row in rows] != list(range(1, run["actual_epochs"] + 1)):
        raise AssertionError("Missing mining epochs")
    targets = {name: math.floor(count * config["hard_fraction"]) for name, count in range_counts.items()}
    n = sum(range_counts.values())
    for row in rows:
        hard_count = sum(targets.values()) if settings["within_range"] else math.floor(n * config["hard_fraction"])
        if (row["windows"] != n or row["hard_windows"] != hard_count
                or sum(row[f"{name}_promoted"] for name in RANGES) != hard_count
                or row["extreme_windows"] != math.floor(n * config["outlier_audit_fraction"])):
            raise AssertionError("Hard and extreme counts differ from the specified top fractions")
        if settings["within_range"] and any(row[f"{name}_promoted"] != targets[name] for name in RANGES):
            raise AssertionError("A range's H3 budget was exceeded")
        for key in ("extreme_forecast_loss_share", "hard_forecast_loss_share", "extreme_base_only_forecast_loss_share"):
            if not 0 <= row[key] <= 1:
                raise AssertionError("Invalid forecast loss share")


def audit_tables(epochs, persistence):
    epoch_summary = epochs.groupby(["experiment", "seed"], sort=False).agg(
        marked=("hard_fraction", "mean"), previous_overlap=("previous_hard_overlap", "mean"),
        hard_share=("hard_forecast_loss_share", "mean"), extreme_share=("extreme_forecast_loss_share", "mean"),
        extreme_base_share=("extreme_base_only_forecast_loss_share", "mean"),
        max_extreme_share=("extreme_forecast_loss_share", "max"),
        score_median=("score_median", "mean"), score_p99=("score_p99", "mean"), score_max=("score_max", "max"),
    ).reset_index()
    persistence_summary = aggregate_across_seeds(
        persistence, ["experiment", "dimension", "cohort"],
        ["windows", "never_promoted", "repeated_promoted", "repeated_rate", "always_promoted",
         "promotion_rate", "repeated_extreme"],
    )
    return epoch_summary, persistence_summary


def endpoint_report(endpoint, experiments):
    lines = ["## Accuracy at 30, 60 and 120 minutes", ""]
    for scenario in SCENARIOS:
        subset = endpoint[endpoint.scenario.eq(scenario)]
        overall = subset.pivot(index="experiment", columns="horizon_min", values="mae_mean").reindex(experiments)
        at60 = subset[subset.horizon_min.eq(60)].set_index("experiment").reindex(experiments)
        accuracy = at60[[
            "threshold_accuracy_mean", *(f"{name}_threshold_accuracy_mean" for name in RANGES),
            "balanced_threshold_accuracy_mean",
        ]].mul(100).set_axis(["overall", *RANGES, "balanced"], axis=1)
        table = at60[["low_mae_mean", "normal_mae_mean", "high_mae_mean", "balanced_mae_mean"]].join(accuracy)
        lines.extend([
            f"### {scenario.replace('_', ' ').capitalize()}", "",
            "Overall MAE in mg/dL (mean ± sample SD across seeds). A0 is one evaluation.", "",
            mean_sd_matrix(overall, subset, "mae"), "",
            "Mean 60-minute MAE in mg/dL and threshold accuracy (%) under the original strict thresholds.", "",
            format_table(table.reset_index(), ["experiment", *table.columns], 2), "",
        ])
    return lines


def acceptance_report(paired, paired_seeds, acceptance, candidates, controls, known):
    passes = acceptance.groupby(["scenario", "experiment"]).accepted.sum().unstack("scenario")
    eligible = [name for name in candidates if passes.loc[name].eq(len(SEEDS)).all()]
    changes = paired[paired.horizon_min.eq(60) & paired.reference.ne("A0")]
    comparison = changes.pivot(index="experiment", columns="scenario", values="balanced_mae_mean").reindex(candidates)
    comparison = comparison.rename(columns={scenario: f"{scenario} delta" for scenario in SCENARIOS})
    comparison.insert(0, "control", pd.Series(controls))
    for scenario in SCENARIOS:
        comparison[f"{scenario} passes"] = passes[scenario].reindex(candidates).map(lambda count: f"{count}/3")
    lines = [
        "## Paired effects and acceptance", "",
        "Deltas are candidate minus same-seed training control in 60-minute balanced MAE (mg/dL). "
        "Acceptance preserves the Phase 3 checks against A0 and A1.", "",
        format_table(comparison.reset_index(), ["experiment", *comparison.columns]), "",
    ]
    t4_changes = changes[changes.reference.eq("T4")].pivot(
        index="experiment", columns="scenario", values="balanced_mae_mean",
    )
    for scenario in SCENARIOS:
        better = t4_changes.index[t4_changes[scenario].lt(0)].tolist()
        result = ", ".join(better) + " lowered" if better else "No combination lowered"
        lines.append(f"{result} 60-minute balanced MAE versus T4 under {scenario.replace('_', ' ')}.")
        matches = paired_seeds[(paired_seeds.reference.eq("T4")) & paired_seeds.horizon_min.eq(60)
                               & paired_seeds.scenario.eq(scenario)]
        wins = matches.balanced_mae.lt(0).groupby(matches.experiment).sum()
        lines.append("Better than T4 by seed: " + ", ".join(
            f"{name} {int(count)}/3" for name, count in wins.items()
        ) + ".")
    lines.append("")
    if eligible:
        winner = known.loc[eligible, "balanced_mae_mean"].idxmin()
        lines.extend([f"**{winner}** is the highest-ranked mining candidate that passes every guardrail in "
                      "both modes across all three seeds. Keep A0 in production.", ""])
    else:
        lines.extend(["Every mining variant missed a guardrail on at least one seed or in one mode. "
                      "Keep A0 in production.", ""])
        if t4_changes.gt(0).all().all():
            lines.extend(["T4 remains the preferred research configuration. Its mean balanced MAE "
                          "was lower than every mining combination in both modes.", ""])
    return lines


def diagnostic_report(diagnostic, experiments):
    lines = ["## Transition and excursion errors", ""]
    for scenario in SCENARIOS:
        data = diagnostic[diagnostic.scenario.eq(scenario) & diagnostic.horizon_min.eq(60)]
        table = data.pivot(index="experiment", columns="cohort", values="mae_mean").reindex(experiments)
        lines.extend([f"60-minute transition MAE under {scenario.replace('_', ' ')} (mg/dL).", "",
                      format_table(table.reset_index(), ["experiment", *TRANSITIONS], 2), "",
                      "Rapid changes and post-event MAE at 60 minutes (mg/dL).", "",
                      format_table(table.reset_index(), ["experiment", *CONDITIONS], 2), ""])
    return lines


def mining_report(epoch_summary, persistence, candidates):
    ranges = persistence[persistence.dimension.eq("range")].pivot(
        index="experiment", columns="cohort", values="repeated_rate_mean",
    ).reindex(candidates).mul(100)
    patients = persistence[persistence.dimension.eq("patient")]
    windows_by_patient = patients.groupby("cohort").windows_mean.first()
    counts_by_patient = patients.groupby("cohort").repeated_promoted_mean.sum()
    highest_patient = counts_by_patient.idxmax()
    patient_share = 100 * counts_by_patient.loc[highest_patient] / counts_by_patient.sum()
    dataset_share = 100 * windows_by_patient.loc[highest_patient] / windows_by_patient.sum()
    rapid = persistence[persistence.dimension.eq("actual_60m_slope")].pivot(
        index="experiment", columns="cohort", values="repeated_rate_mean",
    ).reindex(candidates).mul(100)
    masses = epoch_summary.groupby("experiment").agg(
        hard_share=("hard_share", "mean"), extreme_share=("extreme_share", "mean"),
        extreme_base_share=("extreme_base_share", "mean"), peak_extreme_share=("max_extreme_share", "max"),
    ).reindex(candidates).mul(100)
    peak = masses.peak_extreme_share.max()
    return [
        "## Which development windows stay hard?", "",
        "Repeated means promoted in at least half a run's epochs. Patient counts and within-patient "
        "rates are in the persistence table.", "",
        "Repeatedly promoted windows as a percentage of each true +60-minute range.", "",
        format_table(ranges.reset_index(), ["experiment", *RANGES], 2), "",
        f"{highest_patient} contributed the most repeatedly promoted windows by count across "
        f"variant totals ({patient_share:.1f}% of repeated examples, {dataset_share:.1f}% of development windows).", "",
        "Repeatedly promoted windows by actual origin-to-60-minute slope (%).", "",
        format_table(rapid.reset_index(), ["experiment", "rise", "fall", "other"], 2), "",
        "## Extreme-outlier concentration", "",
        "Extreme windows are the global top 1% by pre-epoch difficulty. The base-weight comparison "
        "uses the same predictions with the mining multiplier set to one. Shares concern the forecast objective alone.", "",
        format_table(masses.reset_index(), ["experiment", *masses.columns], 2), "",
        f"The top 1% accounted for at most {peak:.1f}% of a run's epoch forecast loss. "
        + ("The group never accounted for a majority of the objective." if peak < 50 else
           "The group accounted for a majority of the objective in at least one epoch."), "",
        f"The full promoted quintile accounted for {masses.hard_share.min():.1f}–{masses.hard_share.max():.1f}% "
        "of forecast loss across variant means.", "",
    ]


def write_report(endpoint, diagnostic, paired, paired_seeds, acceptance, epoch_summary, persistence, candidates, controls):
    experiments = (*HISTORICAL, *candidates)
    at60 = endpoint[endpoint.horizon_min.eq(60)].set_index(["scenario", "experiment"])
    known, deploy = (at60.loc[scenario] for scenario in SCENARIOS)
    winner = known.loc[list(candidates), "balanced_mae_mean"].idxmin()
    deploy_winner = deploy.loc[list(candidates), "balanced_mae_mean"].idxmin()
    lines = [
        "# Phase 4 — hard-example mining", "",
        f"**{winner}** has the lowest mean known-input balanced MAE among the mining variants "
        f"({known.loc[winner, 'balanced_mae_mean']:.3f} mg/dL at 60 minutes). "
        f"**{deploy_winner}** leads the mining variants in the deployment proxy "
        f"({deploy.loc[deploy_winner, 'balanced_mae_mean']:.3f} mg/dL).", "",
        "All 18 mining runs started from A0. Each matched its same-seed A1 or T4 control for total "
        "optimizer updates. Validation selected checkpoints with the original score and distribution. "
        "The protocol preserves the 2× high-target weight, the physiological prior and the Phase 3 T4 "
        "coefficient. Results use the same exploratory dataset hash override. Testing patients were excluded.", "",
        *endpoint_report(endpoint, experiments),
        *acceptance_report(paired, paired_seeds, acceptance, candidates, controls, known),
        *diagnostic_report(diagnostic, experiments),
        *mining_report(epoch_summary, persistence, candidates),
        "See [endpoint results](phase4/endpoint_mean_sd.csv) for recall, false alarms, missed readings and signed bias. "
        "[Diagnostic results](phase4/diagnostic_mean_sd.csv) include both input modes at 30, 60 and 120 minutes. "
        "[Per-patient results](phase4/per_patient_mean_sd.csv) and [mining persistence](phase4/mining_persistence_mean_sd.csv) "
        "include seed means and standard deviations. [Seed acceptance](phase4/acceptance_by_seed.csv) lists every guardrail.", "",
    ]
    (ROOT / "PHASE_4_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def generate_report():
    original, _, calibration, config, provenance = context()
    if sha256(BASELINE) != EXPECTED_CHECKPOINT_SHA:
        raise ValueError("A0 checkpoint integrity check failed")
    tables, runs, diagnostics, epochs, persistence = load_results(original, calibration, config, provenance)
    candidates = tuple(config["experiments"])
    controls = {name: settings["control"] for name, settings in config["experiments"].items()}
    comparisons = tuple((name, reference) for name in candidates for reference in ("A0", controls[name]))
    endpoints, acceptance = endpoint_results(
        tables["metrics"], tables["event_detection_metrics"], runs,
        experiments=(*HISTORICAL, *candidates), candidates=candidates,
    )
    endpoint = aggregate_across_seeds(endpoints, KEYS, ENDPOINT_MEASURES)
    paired = paired_changes(endpoints, comparisons, ENDPOINT_MEASURES, KEYS[1:])
    paired_summary = aggregate_across_seeds(paired, [*KEYS, "reference"], ENDPOINT_MEASURES)
    diagnostic, cohort_pairs, cohort_delta = cohort_summary(diagnostics, comparisons=comparisons)
    measures = [metric for metric in ENDPOINT_MEASURES if metric in tables["per_patient_metrics"]]
    patient = aggregate_across_seeds(tables["per_patient_metrics"], [*KEYS, "scope", "patient_id"], measures)
    epoch_summary, persistence_summary = audit_tables(epochs, persistence)
    RESULTS.mkdir(exist_ok=True)
    outputs = {
        **tables, "training_runs": runs, "endpoint_by_seed": endpoints, "endpoint_mean_sd": endpoint,
        "paired_endpoint_deltas_by_seed": paired, "paired_endpoint_deltas_mean_sd": paired_summary,
        "diagnostic_by_seed": diagnostics, "diagnostic_mean_sd": diagnostic,
        "paired_diagnostic_deltas_by_seed": cohort_pairs, "paired_diagnostic_deltas_mean_sd": cohort_delta,
        "per_patient_mean_sd": patient, "acceptance_by_seed": acceptance, "mining_epochs": epochs,
        "mining_epoch_summary": epoch_summary, "mining_persistence": persistence,
        "mining_persistence_mean_sd": persistence_summary,
    }
    for name, table in outputs.items():
        table.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(RESULTS / "provenance.json", {**provenance, "a0_scores_sha256": sha256(INITIAL_SCORES)})
    write_report(endpoint, diagnostic, paired_summary, paired, acceptance, epoch_summary, persistence_summary, candidates, controls)
