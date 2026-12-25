"""Compare Phase 10 frozen clinical forecasts and matching validation forecasts."""
from __future__ import annotations

import pandas as pd

from common import ROOT, read_json
from phase2_reporting import aggregate_across_seeds, paired_changes
from phase5_5_reporting import ACCURACY
from phase6_reporting import CURVE_MEASURES, END_KEYS, metric_mean
from phase7_reporting import acceptance
from phase8_9_reporting import leave_one_patient_out, patient_macro, target_checks
from run_phase3 import SCENARIOS
from run_phase10 import RESULTS, VARIANTS, WORK
from run_phase9 import CONFIG

COMPARISONS = (("R3", "A0"), ("G0", "A0"), ("G2", "A0"), ("R3", "G0"), ("G2", "G0"))
LABELS = ("Low", "Normal", "High", "Overall")
MODES = ("Known inputs", "Deployment proxy")


def save_aggregates():
    metrics, physiology, application, validation, cohort = (
        pd.read_csv(WORK / f"{name}.csv") for name in ("metrics", "physiology", "application", "validation", "cohort")
    )
    full = metrics.query("patient_id == 'all' and experiment in @VARIANTS")
    a1 = metrics.query("patient_id == 'all' and experiment == 'A1'")
    patients = metrics[metrics.experiment.isin(VARIANTS) & metrics.patient_id.ne("all")
                       & ~metrics.patient_id.str.startswith("source:")]
    source = metrics[metrics.patient_id.str.startswith("source:")]
    macro = patient_macro(patients, [*END_KEYS, "seed"])
    patient_sources = cohort.set_index("patient_id").dataset
    source_macro = patient_macro(
        patients.assign(dataset=patients.patient_id.map(patient_sources)), [*END_KEYS, "seed", "dataset"],
    )
    val = validation.query("patient_id == 'all' and experiment in @VARIANTS")
    val_a1 = validation.query("patient_id == 'all' and experiment == 'A1'")
    lopo, lopo_changes = leave_one_patient_out(patients, comparisons=COMPARISONS)

    def changes(frame, suffix=()):
        diff = paired_changes(frame, COMPARISONS, CURVE_MEASURES, [*END_KEYS[1:], *suffix])
        return aggregate_across_seeds(diff, [*END_KEYS, *suffix, "reference"], CURVE_MEASURES)

    pooled = metric_mean(full, per_patient=False)
    val_pooled = metric_mean(val, per_patient=False)
    cohort_compare = pooled.merge(val_pooled, on=END_KEYS, suffixes=("_independent", "_validation"),
                                  validate="one_to_one")
    for metric in ACCURACY:
        key = f"{metric}_mean"
        cohort_compare[f"{metric}_change_pp"] = 100 * (
            cohort_compare[f"{key}_independent"] - cohort_compare[f"{key}_validation"]
        )
    cohort_compare["mae_change_mg_dl"] = cohort_compare.mae_mean_independent - cohort_compare.mae_mean_validation
    gates = acceptance(full, candidates=VARIANTS[1:], a1_reference=a1)
    target = target_checks(full[full.scope.eq("endpoint")], read_json(CONFIG))
    macro_mean = aggregate_across_seeds(macro, END_KEYS, [*CURVE_MEASURES, "patients",
                                                       "low_patients", "normal_patients", "high_patients"])
    pooled_changes, macro_changes = changes(full), changes(macro)
    val_changes = changes(val)
    artifacts = {
        "forecast_by_seed": full, "forecast_mean_sd": pooled, "patient_by_seed": patients,
        "patient_mean_sd": metric_mean(patients, per_patient=True), "source_mean_sd": metric_mean(source, per_patient=True),
        "equal_patient_mean_sd": macro_mean,
        "source_equal_patient_mean_sd": aggregate_across_seeds(
            source_macro, [*END_KEYS, "dataset"], [*CURVE_MEASURES, "patients", "low_patients", "normal_patients", "high_patients"],
        ),
        "paired_mean_sd": pooled_changes,
        "paired_equal_patient_mean_sd": macro_changes, "paired_patient_mean_sd": changes(patients, ("patient_id",)),
        "leave_one_patient_out": lopo, "leave_one_patient_out_changes": lopo_changes,
        "validation_vs_independent": cohort_compare, "validation_paired_mean_sd": val_changes,
        "acceptance_by_seed": gates, "guardrail_a1_by_seed": a1,
        "validation_acceptance_by_seed": acceptance(val, candidates=VARIANTS[1:], a1_reference=val_a1),
        "accuracy_targets_by_seed": target, "physiological_validity_by_seed": physiology,
        "personalization_application": application, "cohort_flow": cohort,
    }
    for name, table in artifacts.items():
        table.to_csv(RESULTS / f"{name}.csv", index=False)
    report(artifacts)


def endpoint(table, scenario, horizon=60):
    return table[table.scope.eq("endpoint") & table.scenario.eq(scenario) & table.horizon_min.eq(horizon)]


def table(rows, columns, percent=()):
    result = pd.DataFrame({label: (rows[key] * 100 if key in percent else rows[key]) for key, label in columns})
    return result.round(2).fillna("—").to_markdown(index=False)


def accuracy_table(rows, *, suffix="_mean", model="experiment"):
    keys = [f"{name}{suffix}" for name in ACCURACY]
    return table(rows, [(model, "Model"), (f"mae{suffix}", "MAE"), *zip(keys, LABELS, strict=True)], keys)


def report(a):
    proof = read_json(RESULTS / "provenance.json")
    full = a["forecast_mean_sd"]
    macro = a["equal_patient_mean_sd"]
    patients = a["patient_mean_sd"]
    gates = a["acceptance_by_seed"]
    clinical = a["cohort_flow"].query("forecast_windows > 0")
    counts = clinical.groupby("dataset").forecast_windows.agg(["size", "sum"])
    summary = ", ".join(f"{name} ({row['size']} patients, {row['sum']:,} windows)" for name, row in counts.iterrows())
    known, proxy = SCENARIOS
    reference = a["validation_vs_independent"]
    delta = a["paired_mean_sd"].query("experiment == 'G2'")
    macro_delta = a["paired_equal_patient_mean_sd"].query("experiment == 'G2' and reference == 'G0'")
    val_delta = a["validation_paired_mean_sd"].query("experiment == 'G2' and reference == 'G0'")
    g2 = gates[gates.experiment.eq("G2")]
    validity = a["physiological_validity_by_seed"].query("patient_id == 'all'")
    g2_validity = validity[validity.experiment.eq("G2")]
    targets = a["accuracy_targets_by_seed"].query("experiment == 'G2'")
    lines = [
        "# Phase 10 — independent evaluation of frozen G2", "",
        "**Recommendation: keep A0 in production and keep G2 research-only.**", "",
        f"Evaluated {len(clinical)} independent patients and {proof['independent']['window_count']:,} matched windows "
        f"per mode from {summary}. A0 used its single frozen checkpoint. R3, G0 and G2 used seeds 42, 123 and 2026. "
        "A1 was evaluated for the existing guardrails.", "",
        "## Independent accuracy and MAE", "",
        "MAE is in mg/dL. Accuracy is in percent and uses the frozen strict <22 mg/dL low/normal and <30 mg/dL high thresholds. "
        "Tables are pooled across windows and averaged across seeds. CSVs include sample SD across seeds.", "",
    ]
    for scenario, label in zip(SCENARIOS, MODES, strict=True):
        lines.extend([f"### {label}", ""])
        for horizon in (30, 60, 120):
            lines.extend([f"**{horizon} minutes**", "", accuracy_table(endpoint(full, scenario, horizon)), ""])
    lines += ["## 60-minute paired changes and generalization", "",
              "Accuracy changes are percentage points. Negative MAE change is favorable.", ""]
    for scenario, label in zip(SCENARIOS, MODES, strict=True):
        compare = endpoint(delta, scenario)
        general = endpoint(reference, scenario)
        val = endpoint(val_delta, scenario).assign(reference="G0 on validation")
        contrast = pd.concat([compare, val], ignore_index=True)
        cols = [f"{key}_mean" for key in ACCURACY]
        lines.extend([
            f"### {label}", "",
            table(contrast, [("reference", "G2 compared with"), ("mae_mean", "Δ MAE"),
                             *zip(cols, LABELS, strict=True)], cols), "",
            table(general, [("experiment", "Model"), ("mae_mean_validation", "Validation MAE"),
                            ("mae_mean_independent", "Independent MAE"),
                            ("threshold_accuracy_mean_validation", "Validation accuracy (%)"),
                            ("threshold_accuracy_mean_independent", "Independent accuracy (%)"),
                            ("threshold_accuracy_change_pp", "Δ overall (pp)")],
                  ["threshold_accuracy_mean_validation", "threshold_accuracy_mean_independent"]), "",
            "**Independent equal-weight patients**", "",
            accuracy_table(endpoint(macro, scenario)), "",
        ])
    g2_lopo = a["leave_one_patient_out_changes"].query(
        "experiment == 'G2' and reference == 'G0' and aggregation == 'equal_patient'"
    )
    lines += ["Patient-macro results give equal weight to each patient with support in the reported glucose range. "
              "Leave-one-patient-out uses the frozen predictions and omits each patient in turn.", ""]
    for scenario, label in zip(SCENARIOS, MODES, strict=True):
        values = endpoint(g2_lopo, scenario).threshold_accuracy_mean * 100
        per_patient = endpoint(patients, scenario).query("experiment == 'G2'")
        effect = endpoint(macro_delta, scenario).iloc[0]
        lines += [f"- {label}. G2 versus G0 changed equal-weight balanced accuracy by "
                  f"{100 * effect.balanced_threshold_accuracy_mean:+.2f} pp. The equal-weight overall change "
                  f"ranged from {values.min():+.2f} to {values.max():+.2f} pp after omissions "
                  f"among {len(per_patient)} patients."]
    lines += ["", "## Detection, validity and guardrails", ""]
    for scenario, label in zip(SCENARIOS, MODES, strict=True):
        cols = [("experiment", "Model"), ("low_recall_mean", "Low recall (%)"),
                ("false_low_count_mean", "False low"), ("missed_low_count_mean", "Missed low"),
                ("high_recall_mean", "High recall (%)"), ("false_high_count_mean", "False high"),
                ("missed_high_count_mean", "Missed high")]
        lines += [f"**{label} at 60 minutes**", "",
                  table(endpoint(full, scenario), cols, ["low_recall_mean", "high_recall_mean"]), ""]
    phys = validity.groupby(["scenario", "experiment"], sort=False)[
        ["negative_egp_window_rate", "negative_egp_boundary_rate", "invalid_glucose_windows"]
    ].mean().reset_index().replace({"scenario": dict(zip(SCENARIOS, MODES, strict=True))})
    lines += [
        table(phys, [("scenario", "Mode"), ("experiment", "Model"), ("negative_egp_window_rate", "Negative EGP windows (%)"),
                     ("negative_egp_boundary_rate", "Negative EGP timesteps (%)"),
                     ("invalid_glucose_windows", "Invalid windows")],
              ["negative_egp_window_rate", "negative_egp_boundary_rate"]), "",
    ]
    guard_counts = gates.groupby("experiment").agg(
        original=("accepted", "sum"), recovered=("low_detection_recovered", "sum"),
        combined=("accepted_with_recovery", "sum"),
    ).reindex(VARIANTS[1:]).reset_index()
    failed = [key for key in g2.columns if g2[key].dtype == bool and key != "accepted"
              and not g2[key].all() and not key.startswith("accepted_")]
    app = a["personalization_application"].query("experiment == 'G2' and patient_id == 'all'")
    lines.extend([
        table(guard_counts, [("experiment", "Model"), ("original", "Original passes / 6"),
                             ("recovered", "Low recovery passes / 6"), ("combined", "Combined passes / 6")]), "",
        f"G2 passed the combined guardrails in {int(g2.accepted_with_recovery.sum())}/6 seed/mode pairs "
        f"and all four known-input accuracy targets in {int(targets.all_met.sum())}/3 seeds. "
        f"It applied a correction in {int(app.applied_windows.sum()):,} of {int(app.windows.sum()):,} "
        f"seed-windows ({100 * app.applied_windows.sum() / app.windows.sum():.2f}%). "
        f"Negative EGP occurred in {int(g2_validity.negative_egp_windows.sum()):,} G2 seed/mode windows. "
        "Negative EGP counts matched R3 and G0 window by window because the correction changed only gastric timing.", "",
        "G2 guardrail fields that failed at least once: "
        + (", ".join(key.replace("_", " ") for key in failed if not key.endswith("_target")) or "none") + ".", "",
        "## Interpretation and reproducibility", "",
        "The independent archive contains recorded clinical events and gaps. Eligibility requires observed contiguous CGM and basal, "
        "so these results describe the eligible windows from this convenience sample. The archived timestamps are assumed to be "
        "the availability times for CGM and origin treatment. The strictly causal proxy uses origin-held basal in both "
        "cohorts. The re-evaluated known-input validation metrics reproduce Phase 9. Seed SD measures variation across frozen "
        "R3 fits and does not quantify population uncertainty.", "",
        "The Padova source still differs from the checkpoint's expected hash. Standard integrity verification rejected it, "
        "and the existing exact-pair research override was used for the validation comparison. The independent clinical archive "
        "was hashed separately. Prior reserved Padova exposure and the clinical archive eligibility are recorded in the "
        "[locked protocol](phase10_protocol.md). Reserved testing rows were not loaded.", "",
        "Keep any further work focused on an independently collected, prospectively timed cohort with verified therapy availability "
        "and a physiological validity review before using personalization beyond research.", "",
        "[Cohort flow](phase10/cohort_flow.csv) · [Pooled mean and SD](phase10/forecast_mean_sd.csv) · "
        "[Per-patient metrics](phase10/patient_mean_sd.csv) · [Per-patient changes](phase10/paired_patient_mean_sd.csv) · "
        "[Source results](phase10/source_mean_sd.csv) · [Leave-one-out](phase10/leave_one_patient_out_changes.csv) · "
        "[Validation comparison](phase10/validation_vs_independent.csv) · [Acceptance](phase10/acceptance_by_seed.csv) · "
        "[Provenance](phase10/provenance.json)", "",
    ])
    (ROOT / "PHASE_10_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
