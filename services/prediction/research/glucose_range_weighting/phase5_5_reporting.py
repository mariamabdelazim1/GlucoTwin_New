"""Summarize the independently aligned Phase 5.5 validation runs."""
from __future__ import annotations

import pandas as pd

from common import RANGES, ROOT, read_json, write_json
from phase2_reporting import ENDPOINT_MEASURES, aggregate_across_seeds, endpoint_results, paired_changes
from phase3_reporting import KEYS, cohort_summary
from phase5_reporting import patient_comparison
from run_phase3 import SCENARIOS, SEEDS, TABLES
from run_phase5_5 import AUDIT, CONTROLS, RESULTS, cached_run, checked_calibration, context, run_identity, training_controls

DISPLAY_RANGES = (*RANGES, "overall")
ACCURACY = [f"{scope}_threshold_accuracy" if scope != "overall" else "threshold_accuracy" for scope in DISPLAY_RANGES]
MAE = [f"{scope}_mae" if scope != "overall" else "mae" for scope in DISPLAY_RANGES]


def load_results(protocol, audit):
    archived = training_controls().set_index(["experiment", "seed"])
    runs, diagnostic, tables = [], [], {key: [] for key in TABLES}
    for name in (*CONTROLS, *protocol.settings["experiments"]):
        for seed in (42,) if name == "A0" else SEEDS:
            candidate = name not in CONTROLS
            control = archived.loc[("P3", seed)] if candidate else None
            identity = run_identity(protocol, audit, name, seed, control)
            payload = cached_run(name, seed, identity)
            if payload is None:
                raise FileNotFoundError(f"Missing evaluation for {name} seed {seed}")
            run = payload["run"]
            if candidate and (run["actual_epochs"] != control.actual_epochs
                              or run["optimizer_updates"] != control.optimizer_updates
                              or run["training_windows"] != control.training_windows
                              or run["selection_windows"] != audit["window_count"]
                              or run["shape_coefficient"] != protocol.shape_coefficient):
                raise ValueError(f"Training protocol mismatch for {name} seed {seed}")
            runs.append(run)
            diagnostic.extend({"experiment": name, "seed": seed, **row} for row in payload["diagnostics"])
            for key in TABLES:
                tables[key].append(pd.DataFrame.from_records(payload["tables"][key]))
    return {key: pd.concat(frames, ignore_index=True) for key, frames in tables.items()}, pd.DataFrame(runs), pd.DataFrame(diagnostic)


def recovery_checks(endpoints, acceptance, settings):
    at60 = endpoints[endpoints.horizon_min.eq(60)]
    baseline = at60[at60.experiment.eq("A0")].set_index("scenario")
    keys = ["experiment", "seed", "scenario"]
    evidence = at60[[*keys, *ACCURACY, "low_recall", "low_false_positive_rate", "false_low_count", "missed_low_count"]]
    checks = acceptance.merge(evidence, on=keys, validate="one_to_one")
    checks["a0_low_recall"] = checks.scenario.map(baseline.low_recall)
    checks["a0_low_false_positive_rate"] = checks.scenario.map(baseline.low_false_positive_rate)
    checks["low_recall_recovered"] = checks.low_recall.ge(checks.a0_low_recall)
    checks["low_fpr_within_margin"] = checks.low_false_positive_rate.le(
        checks.a0_low_false_positive_rate + settings["low_false_positive_rate_margin"],
    )
    checks["low_detection_recovered"] = checks.low_recall_recovered & checks.low_fpr_within_margin
    checks["accepted_with_recovery"] = checks.accepted & checks.low_detection_recovered
    targets = settings["known_60m_accuracy_targets"]
    known = checks.scenario.eq(SCENARIOS[0])
    for scope, floor in targets.items():
        checks[f"{scope}_accuracy_target"] = checks[f"{scope}_threshold_accuracy"].ge(floor).where(known)
    checks["all_accuracy_targets"] = checks[[f"{scope}_accuracy_target" for scope in targets]].eq(True).all(axis=1).where(known)
    return checks


def ranking(endpoint, checks, settings):
    known = endpoint[endpoint.scenario.eq(SCENARIOS[0]) & endpoint.horizon_min.eq(60)].set_index("experiment")
    candidates = list(settings["experiments"])
    rank = checks.groupby("experiment")[["accepted", "low_detection_recovered", "accepted_with_recovery"]].sum()
    floors = settings["known_60m_accuracy_targets"]
    rank["mean_accuracy_targets_met"] = sum(known.loc[candidates, f"{scope}_threshold_accuracy_mean"].ge(floor).astype(int)
                                            for scope, floor in floors.items())
    rank["balanced_mae"] = known.balanced_mae_mean
    return rank.sort_values(["accepted_with_recovery", "low_detection_recovered", "mean_accuracy_targets_met", "balanced_mae"],
                            ascending=[False, False, False, True])


def mean_sd(row, metric, factor):
    mean, sd = row[f"{metric}_mean"] * factor, row[f"{metric}_std"] * factor
    return f"{mean:.2f}" if pd.isna(sd) else f"{mean:.2f} ± {sd:.2f}"


def comparison_table(frame, names, references=("A0", "P3")):
    rows = []
    for name in names:
        record = frame.loc[name]
        row = {"Model": name}
        for label, key in zip(DISPLAY_RANGES, ACCURACY):
            row[f"{label.title()} accuracy"] = mean_sd(record, key, 100)
        for label, key in zip(DISPLAY_RANGES, MAE):
            row[f"{label.title()} MAE"] = mean_sd(record, key, 1)
        for event in ("low", "high"):
            row[f"{event.title()} recall"] = mean_sd(record, f"{event}_recall", 100)
        for reference in references:
            row[f"Δ rates vs {reference} (pp)"] = " / ".join(
                f"{100 * (record[f'{key}_mean'] - frame.loc[reference, f'{key}_mean']):+.2f}"
                for key in (*ACCURACY, "low_recall", "high_recall")
            )
        rows.append(row)
    return pd.DataFrame(rows).to_markdown(index=False, disable_numparse=True)


def acceptance_matrix(checks, candidates):
    rows = []
    for name in candidates:
        candidate = checks[checks.experiment.eq(name)]
        row = {"Model": name}
        for scenario, label in zip(SCENARIOS, ("Known", "Deployment")):
            subset = candidate[candidate.scenario.eq(scenario)]
            for column, suffix in (("accepted", "original"), ("low_detection_recovered", "low detection"),
                                   ("accepted_with_recovery", "both")):
                row[f"{label} {suffix}"] = f"{subset[column].sum()}/{len(SEEDS)}"
        row["Known targets"] = f"{candidate.loc[candidate.scenario.eq(SCENARIOS[0]), 'all_accuracy_targets'].sum()}/{len(SEEDS)}"
        rows.append(row)
    return pd.DataFrame(rows).to_markdown(index=False, disable_numparse=True)


def write_report(endpoint, checks, rank, cohort, audit, protocol):
    candidates = tuple(protocol.settings["experiments"])
    experiments = ("A0", "T4", "P3", *candidates)
    best = rank.index[0]
    known = endpoint.query("scenario == 'known_inputs' and horizon_min == 60").set_index("experiment")
    b, p3, a0 = (known.loc[name] for name in (best, "P3", "A0"))
    low, normal, high, overall = (100 * b[f"{key}_mean"] for key in ACCURACY)
    low_delta = 100 * (b.low_threshold_accuracy_mean - p3.low_threshold_accuracy_mean)
    high_delta = 100 * (b.high_threshold_accuracy_mean - p3.high_threshold_accuracy_mean)
    high_gain_vs_a0 = 100 * (b.high_threshold_accuracy_mean - a0.high_threshold_accuracy_mean)
    low_recall_delta = 100 * (b.low_recall_mean - a0.low_recall_mean)
    low_fpr_delta = 100 * (b.low_false_positive_rate_mean - a0.low_false_positive_rate_mean)
    fully_eligible = rank.accepted_with_recovery.eq(len(SEEDS) * len(SCENARIOS)) & rank.mean_accuracy_targets_met.eq(3)
    recommendation = (f"Keep {rank.index[fully_eligible][0]} as the leading research candidate." if fully_eligible.any()
                      else "Keep frozen A0 in production. The Phase 5.5 grid did not meet the full research targets and gates.")
    lines = [
        "# Phase 5.5 — recover low-glucose accuracy", "",
        f"**{best}** leads the recovery ranking, with known-input 60-minute accuracy of "
        f"**{low:.2f}% low, {normal:.2f}% normal, {high:.2f}% high, and {overall:.2f}% overall**. "
        f"Against P3, low and high accuracy changed by {low_delta:+.2f} and {high_delta:+.2f} pp, respectively. "
        f"High accuracy remained {high_gain_vs_a0:+.2f} pp versus A0. Low recall changed by {low_recall_delta:+.2f} pp "
        f"and the false-low rate by {low_fpr_delta:+.2f} pp versus A0.", "",
        recommendation, "",
        "## Independent A0 verification", "",
        f"The raw chronology and Phase 5 patient totals agree on **{len(audit['patients'])} patients and "
        f"{audit['window_count']:,} validation windows**. The audit rebuilt eligibility from row coverage, "
        "then matched every patient, origin, history, target and known input to the shared evaluation loader. "
        "The deployment transformation retains scheduled basal and origin events and clears later bolus and carbohydrate. "
        "Run identities record the same window and input hashes.", "",
        f"Fresh frozen A0 forecasts reproduced the Phase 5 known-input 60-minute accuracy at "
        f"{a0.low_threshold_accuracy_mean * 100:.2f}% low, {a0.normal_threshold_accuracy_mean * 100:.2f}% normal, "
        f"{a0.high_threshold_accuracy_mean * 100:.2f}% high and {a0.threshold_accuracy_mean * 100:.2f}% overall. "
        f"The maximum absolute numeric difference in pooled archived metrics was "
        f"{audit['A0_max_absolute_difference_vs_phase5']:.2g} across the evaluated horizons and modes.", "",
        "All 18 training runs started from P3's frozen-A0 initialization with full five-minute history, "
        "T4 trajectory loss and identical per-seed update budgets. Saved T4 and P3 checkpoints were reevaluated. "
        "A1 was reevaluated for the original acceptance comparator. Testing patients were excluded under the "
        "existing research-only dataset hash override. [Protocol](phase5_5_protocol.md) · "
        "[Validation audit](phase5_5/validation_audit.json)", "",
        "## Validation comparison", "",
        "Accuracy and event recall are percentages. MAE is in mg/dL. Trained models show mean ± sample SD "
        "across seeds 42, 123 and 2026. A0 is a single frozen evaluation. The delta columns list low / normal / "
        "high / overall accuracy changes followed by low / high recall changes. The strict error thresholds are "
        "22 mg/dL for actual glucose up to 180 and 30 mg/dL above 180.", "",
    ]
    for scenario, title in zip(SCENARIOS, ("Known future inputs", "Deployment proxy")):
        for horizon in (30, 60, 120):
            selected = endpoint[endpoint.scenario.eq(scenario) & endpoint.horizon_min.eq(horizon)].set_index("experiment")
            lines.extend([f"### {title} at {horizon} minutes", "", comparison_table(selected, experiments), ""])
    lines.extend([
        "## Acceptance and recovery", "",
        "Original acceptance uses Phase 3–5 guardrails against A0 and A1. Low detection requires recall at "
        "least equal to A0 and a false-low rate at most one percentage point above A0 at 60 minutes. "
        "Known-input targets require low / normal / high accuracy of at least 62.35% / 75% / 52%, respectively. "
        "Candidate ranking prioritizes combined seed and mode passes, low-detection passes, "
        "the number of mean accuracy targets met, and then lower known-input balanced MAE.", "",
        acceptance_matrix(checks, candidates), "",
        "## Transitions and rapid changes", "",
        "Mean known-input 60-minute MAE in mg/dL. The diagnostic files include both modes, three horizons, "
        "seed SDs, matched comparisons, direction and post-event results.", "",
        cohort.query("scenario == 'known_inputs' and horizon_min == 60").pivot(
            index="experiment", columns="cohort", values="mae_mean",
        ).reindex(experiments)[["normal_to_low", "normal_to_high", "rapid_future_rise", "rapid_future_fall"]].round(2).to_markdown(),
        "",
        "See [endpoint estimates](phase5_5/endpoint_mean_sd.csv) for balanced metrics, bias, missed events and false alarms, "
        "[matched estimates](phase5_5/paired_endpoint_mean_sd.csv) for all three references, "
        "[per-patient estimates](phase5_5/per_patient_mean_sd.csv) and [per-patient detection](phase5_5/per_patient_detection_mean_sd.csv), "
        "[diagnostics](phase5_5/diagnostic_mean_sd.csv), and [individual gates](phase5_5/acceptance_by_seed.csv).", "",
    ])
    (ROOT / "PHASE_5_5_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def generate_report():
    protocol = context()
    checked_calibration(protocol)
    audit = read_json(AUDIT)
    if audit["provenance"] != protocol.provenance:
        raise ValueError("A0 validation audit does not match the reporting protocol")
    tables, runs, diagnostic = load_results(protocol, audit)
    candidates = tuple(protocol.settings["experiments"])
    comparisons = tuple((name, ref) for name in candidates for ref in ("A0", "T4", "P3"))
    endpoints, acceptance = endpoint_results(tables["metrics"], tables["event_detection_metrics"], runs,
                                            experiments=(*CONTROLS, *candidates), candidates=candidates)
    endpoint = aggregate_across_seeds(endpoints, KEYS, ENDPOINT_MEASURES)
    checks = recovery_checks(endpoints, acceptance, protocol.settings)
    rank = ranking(endpoint, checks, protocol.settings)
    paired = paired_changes(endpoints, comparisons, ENDPOINT_MEASURES, KEYS[1:])
    cohort, paired_diagnostic, cohort_delta = cohort_summary(diagnostic, comparisons=comparisons)
    patients, detection = (tables[key] for key in ("per_patient_metrics", "per_patient_event_detection"))
    patient_keys = [*KEYS, "scope", "patient_id"]
    _, paired_patient, consistency = patient_comparison(patients, comparisons, paired)
    RESULTS.mkdir(exist_ok=True)
    frames = {
        "training_runs": runs, "endpoint_by_seed": endpoints, "endpoint_mean_sd": endpoint,
        "paired_endpoint_by_seed": paired,
        "paired_endpoint_mean_sd": aggregate_across_seeds(paired, [*KEYS, "reference"], ENDPOINT_MEASURES),
        "diagnostic_by_seed": diagnostic, "diagnostic_mean_sd": cohort, "paired_diagnostic_by_seed": paired_diagnostic,
        "paired_diagnostic_mean_sd": cohort_delta, "per_patient_by_seed": patients,
        "per_patient_mean_sd": aggregate_across_seeds(patients, patient_keys, [x for x in ENDPOINT_MEASURES if x in patients]),
        "per_patient_detection_mean_sd": aggregate_across_seeds(
            detection, [*patient_keys, "event"], ["recall", "false_positive_rate", "fp", "fn"],
        ),
        "paired_patient_mean_sd": paired_patient, "patient_seed_consistency": consistency,
        "acceptance_by_seed": checks, "ranking": rank.reset_index(),
    }
    for name, frame in frames.items():
        frame.to_csv(RESULTS / f"{name}.csv", index=False)
    write_json(RESULTS / "validation_audit.json", audit)
    write_report(endpoint, checks, rank, cohort, audit, protocol)
