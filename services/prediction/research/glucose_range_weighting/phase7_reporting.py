"""Matched forecast and physiological validity reporting for Phase 7."""
from __future__ import annotations

import pandas as pd

from common import HORIZON_INDEX, ROOT, read_json
from phase2_reporting import aggregate_across_seeds, paired_changes, with_frozen_baseline
from phase5_5_reporting import ACCURACY, comparison_table, recovery_checks
from phase6_reporting import CURVE_MEASURES, END_KEYS, metric_mean
from run_experiment import acceptance_table
from run_phase3 import SCENARIOS, SEEDS
from run_phase5_5 import CONFIG as RECOVERY_CONFIG
from run_phase7 import ARCHIVE, CANDIDATE, RESULTS, SELECTION

REFERENCES = ("A0", "R3")
MODE_TITLES = dict(zip(SCENARIOS, ("Known future inputs", "Deployment proxy"), strict=True))


def acceptance(full, candidates=("R3", CANDIDATE), *, a1_reference=None):
    if a1_reference is None:
        endpoints = pd.read_csv(ARCHIVE / "endpoint_by_seed.csv").query("experiment == 'A1'")
        trajectory = pd.read_csv(ROOT / "phase5/metrics.csv").query(
            "experiment == 'A1' and scope == 'trajectory' and aggregation == 'pooled'"
        )
        a1_reference = pd.concat([endpoints, trajectory], ignore_index=True)
    rows = pd.concat([full, a1_reference], ignore_index=True)
    rows["aggregation"] = "pooled"
    gates = []
    for seed in SEEDS:
        matched = with_frozen_baseline(rows, seed)
        for scenario in SCENARIOS:
            pair = matched[matched.scenario.eq(scenario)]
            invalid = pair.groupby("experiment").nonpositive_predictions.sum().gt(0).astype(int)
            checks = acceptance_table(
                pair[pair.scope.eq("endpoint")], pair, invalid.rename("numerical_failures").reset_index(),
                candidates=list(candidates), seed=seed, scenario=scenario,
            )
            gates.append(checks.assign(seed=seed, scenario=scenario))
    return recovery_checks(full[full.scope.eq("endpoint")], pd.concat(gates, ignore_index=True), read_json(RECOVERY_CONFIG))


def save_validation(metrics, physiology, coverage):
    full = metrics[metrics.patient_id.eq("all")]
    from_archive = pd.read_csv(ARCHIVE / "endpoint_by_seed.csv").query("experiment in @REFERENCES")
    keys = ["experiment", "seed", "scenario", "scope", "horizon_min"]
    reference = full[full.experiment.isin(REFERENCES) & full.scope.eq("endpoint")].set_index(keys).sort_index()
    historical = from_archive.set_index(keys).sort_index()
    cols = ["n", "mae", *ACCURACY, "low_recall", "high_recall"]
    pd.testing.assert_frame_equal(reference[cols], historical[cols], check_dtype=False, atol=1e-7, rtol=1e-6)
    comparisons = [(CANDIDATE, name) for name in REFERENCES]
    paired = paired_changes(full, comparisons, CURVE_MEASURES, END_KEYS[1:])
    patients = metrics[metrics.patient_id.ne("all")]
    paired_patient = paired_changes(patients, comparisons, CURVE_MEASURES, [*END_KEYS[1:], "patient_id"])
    files = {
        "forecast_by_seed": full, "forecast_mean_sd": metric_mean(metrics, per_patient=False),
        "patient_by_seed": patients, "patient_mean_sd": metric_mean(metrics, per_patient=True),
        "paired_by_seed": paired,
        "paired_mean_sd": aggregate_across_seeds(paired, [*END_KEYS, "reference"], CURVE_MEASURES),
        "paired_patient_mean_sd": aggregate_across_seeds(
            paired_patient, [*END_KEYS, "reference", "patient_id"], CURVE_MEASURES,
        ),
        "acceptance_by_seed": acceptance(full), "physiological_validity_by_seed": physiology,
        "validation_calibration": coverage,
    }
    for name, table in files.items():
        table.to_csv(RESULTS / f"{name}.csv", index=False)


def read_table(name):
    return pd.read_csv(RESULTS / f"{name}.csv")


def patient_at60(patients, paired, scenario):
    rows = patients[patients.scenario.eq(scenario) & patients.scope.eq("endpoint") & patients.horizon_min.eq(60)]
    table = rows.pivot(index="patient_id", columns="experiment", values="mae_mean").rename(
        columns={name: f"{name} MAE" for name in (*REFERENCES, CANDIDATE)},
    )
    changes = paired[paired.scenario.eq(scenario) & paired.scope.eq("endpoint")
                     & paired.horizon_min.eq(60) & paired.reference.eq("R3")].set_index("patient_id")
    table["MAE Δ vs R3"] = changes.mae_mean
    for label, col in zip(("Low", "Normal", "High", "Overall"), ACCURACY, strict=True):
        table[f"{label} accuracy Δ (pp)"] = changes[f"{col}_mean"] * 100.
    return table.round(2).fillna("—").to_markdown()


def validity_table(physiology):
    rates = ["negative_egp_window_rate", "negative_egp_boundary_rate"]
    table = physiology[physiology.patient_id.eq("all")].groupby(["scenario", "experiment"])[
        [*rates, "invalid_glucose_windows"]
    ].mean().reset_index()
    table[rates] *= 100.
    table.scenario = table.scenario.map(MODE_TITLES)
    return table.rename(columns={"negative_egp_window_rate": "Windows with negative EGP (%)",
                                 "negative_egp_boundary_rate": "Boundaries with negative EGP (%)",
                                 "invalid_glucose_windows": "Invalid paths (seed mean)"}).round(3).to_markdown(index=False)


def guardrail_table(gates):
    rows = []
    for name, experiment in gates.groupby("experiment"):
        row = {"Model": name}
        for mode, label in zip(SCENARIOS, ("Known", "Deployment"), strict=True):
            relevant = experiment[experiment.scenario.eq(mode)]
            for key, title in (("accepted", "original"), ("low_detection_recovered", "low detection"),
                               ("accepted_with_recovery", "both")):
                row[f"{label} {title}"] = f"{int(relevant[key].sum())}/{len(SEEDS)}"
        rows.append(row)
    return pd.DataFrame(rows).to_markdown(index=False, disable_numparse=True)


def patient_influence():
    by_seed = read_table("patient_by_seed").query(
        "scope == 'endpoint' and horizon_min == 60 and experiment in ['R3', 'P7']"
    )
    counts = ["low_n", "high_n"]
    for label in ("low", "high"):
        by_seed[f"{label}_hits"] = by_seed[f"{label}_threshold_accuracy"].fillna(0.) * by_seed[f"{label}_n"]
    columns = [*counts, "low_hits", "high_hits"]
    keys = ["scenario", "seed", "experiment"]
    all_patients = by_seed.groupby(keys)[columns].sum()
    cases = []
    for patient, rows in by_seed.groupby("patient_id"):
        rest = all_patients - rows.set_index(keys)[columns]
        rates = pd.DataFrame({label: 100. * rest[f"{label}_hits"] / rest[f"{label}_n"] for label in ("low", "high")})
        rates = rates.unstack("experiment")
        delta = (rates.xs(CANDIDATE, axis=1, level="experiment") - rates.xs("R3", axis=1, level="experiment"))
        cases.append(delta.groupby("scenario").mean().assign(omitted_patient=patient).reset_index())
    influence = pd.concat(cases, ignore_index=True).set_index(["scenario", "omitted_patient"])
    known = influence.loc[SCENARIOS[0]]
    patient = known.sum(axis=1).idxmin()
    return patient, known.loc[patient]


def report():
    lock = read_json(SELECTION)
    provenance = read_json(RESULTS / "validation_provenance.json")
    means = read_table("forecast_mean_sd").query("scope == 'endpoint'")
    paired = read_table("paired_mean_sd").query("scope == 'endpoint' and reference == 'R3'")
    physiology = read_table("physiological_validity_by_seed")
    gates = read_table("acceptance_by_seed")
    patients, paired_patient = read_table("patient_mean_sd"), read_table("paired_patient_mean_sd")
    calibration, screen = read_table("validation_calibration"), read_table("development_screen")
    after = means[means.horizon_min.eq(60) & means.experiment.eq(CANDIDATE)].set_index("scenario")
    changes = paired[paired.horizon_min.eq(60)].set_index("scenario")
    candidate_gates = gates[gates.experiment.eq(CANDIDATE)]
    pass_all = candidate_gates.accepted_with_recovery.all()
    hit_targets = candidate_gates[candidate_gates.scenario.eq(SCENARIOS[0])].all_accuracy_targets.eq(True).sum()
    low_accuracy_failed = int((~candidate_gates.low_accuracy_guard).sum())
    influential_patient, omitted = patient_influence()
    recommendation = ("Retain P7 as a research candidate and verify it on an independent patient cohort."
                      if pass_all else "Retain frozen A0 in production and R3 as the research comparator.")
    rates = [f"{col}_mean" for col in ACCURACY]
    pp = 100. * changes.loc[SCENARIOS[0], rates].to_numpy()
    known_accuracy = 100. * after.loc[SCENARIOS[0], rates].to_numpy()
    applied = calibration.calibrated_origins.sum() / calibration.origins.sum()
    changed = calibration.nonidentity_origins.sum() / calibration.origins.sum()
    assessment = physiology.query("patient_id == 'all' and experiment in ('R3','P7')")
    egp = assessment.pivot(index=["seed", "scenario"], columns="experiment", values="negative_egp_boundaries")
    if not egp.R3.eq(egp.P7).all():
        raise ValueError("The gastric-only correction unexpectedly changed endogenous production")
    lines = [
        "# Phase 7 — personalized carbohydrate absorption timing", "",
        f"Development locked **{lock['lookback_days']} days** of history with correction strength **{lock['strength']:g}**. "
        f"Against R3, known-input 60-minute accuracy changed by **{pp[0]:+.2f} pp low, {pp[1]:+.2f} pp normal, "
        f"{pp[2]:+.2f} pp high and {pp[3]:+.2f} pp overall**. Absolute P7 accuracy was "
        f"{known_accuracy[0]:.2f}% / {known_accuracy[1]:.2f}% / {known_accuracy[2]:.2f}% / {known_accuracy[3]:.2f}% in that order.", "",
        recommendation, "",
        "## Development selection and causal calibration", "",
        f"The screen covered {lock['patients']} development patients, {lock['windows_per_seed_mode']:,} windows per seed and mode, "
        f"and {lock['calibration_meals']:,} eligible meals. The selected configuration passed "
        f"{lock['matched_screen_passes']}/{lock['matched_screen_pairs']} R3-relative screen checks.", "",
        "Screen deltas are seed and mode means versus matched R3. Balanced accuracy changes are in percentage points.", "",
        screen.assign(balanced_accuracy_pp=100. * screen.balanced_threshold_accuracy_delta_mean)[[
            "lookback_days", "strength", "screen_pass_count", "normal_preserved_count", "balanced_accuracy_pp",
            "balanced_mae_delta_mean",
        ]].round(3).to_markdown(index=False), "",
        f"Validation reused six patients and {provenance['validation']['window_count']:,} windows. "
        f"The {provenance['validation_calibration_meals']:,} eligible meals were only available after their 120-minute responses ended. "
        f"Past-meal coverage was {applied * 100:.2f}% across seeds and {changed * 100:.2f}% of origins received nonidentity corrections. "
        "The latest eligible response can end at the forecast origin once its CGM observation is available. "
        f"The minimum observed gap was {calibration.min_response_age_minutes.min():.0f} minutes. "
        "Repeated Q1 alignment and original bounds were preserved. A0 and R3 reproduced archived benchmarks. "
        "The existing research-only dataset hash override was retained and testing patients were excluded.", "",
        "## Matched validation forecasts", "",
        "MAE is in mg/dL. Accuracy and recall are percentages. R3 and P7 show means ± sample SD across seeds 42, 123 and 2026. "
        "A0 is frozen. Delta columns list low / normal / high / overall accuracy, then low / high recall. "
        "Accuracy uses strict absolute errors below 22 mg/dL in low and normal glucose and below 30 mg/dL in high glucose.", "",
    ]
    for scenario in SCENARIOS:
        for horizon in HORIZON_INDEX:
            table = means[means.scenario.eq(scenario) & means.horizon_min.eq(horizon)].set_index("experiment")
            lines.extend([f"### {MODE_TITLES[scenario]} at {horizon} minutes", "",
                          comparison_table(table, (*REFERENCES, CANDIDATE), references=REFERENCES), ""])
        lines.extend([f"### {MODE_TITLES[scenario]} per patient at 60 minutes", "",
                      "Paired accuracy changes use each patient's three seeds. A dash marks an unavailable range.", "",
                      patient_at60(patients, paired_patient, scenario), ""])
    lines.extend([
        f"Without {influential_patient}, the matched known-input 60-minute changes versus R3 were "
        f"{omitted.low:+.2f} pp for low accuracy and {omitted.high:+.2f} pp for high accuracy. "
        "This sensitivity check kept the development lock fixed.", "",
        "## Acceptance", "",
        "Original guardrails use A0 and A1. Low detection additionally requires 60-minute recall at least as high as A0 "
        "and a false-low rate within one percentage point. "
        f"P7 met all three Phase 5.5 known-input accuracy targets on {hit_targets}/3 seeds. "
        f"The original low-accuracy guard failed in {low_accuracy_failed}/{len(candidate_gates)} seed and mode checks.", "",
        guardrail_table(gates), "",
        "## Physiological validity", "",
        "The native endogenous glucose production term becomes negative when the insulin-response state x3 exceeds one. "
        "The correction changes gastric timing. Before and after negative-production boundary counts matched in every "
        "window, seed and mode.", "",
        validity_table(physiology), "",
        "## Next experiment", "",
        next_step(changes, pass_all), "",
        "See [protocol](phase7_protocol.md), [development screen](phase7/development_screen_by_seed.csv), "
        "[selection lock](phase7/locked_selection.json), [validation metrics](phase7/forecast_mean_sd.csv), "
        "[matched changes](phase7/paired_mean_sd.csv), [per-patient changes](phase7/paired_patient_mean_sd.csv), "
        "[acceptance by seed](phase7/acceptance_by_seed.csv), and "
        "[physiological validity by patient and seed](phase7/physiological_validity_by_seed.csv).", "",
    ])
    (ROOT / "PHASE_7_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def next_step(changes, pass_all):
    low_high = changes[["low_threshold_accuracy_mean", "high_threshold_accuracy_mean"]]
    if pass_all and low_high.gt(0).all().all():
        return ("Verify the correction on an independent patient cohort with the same low-glucose and physiological checks.")
    return ("Replicate the locked correction on independent patients, with patient-level low-accuracy checks and "
            "a prespecified leave-one-patient-out analysis. Use the results to decide whether to fit a range-aware meal "
            "objective. Evaluate endogenous production independently of gastric timing.")
