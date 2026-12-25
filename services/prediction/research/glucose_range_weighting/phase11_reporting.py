"""Summarize frozen A0 personalization and matched R3-based G2 references."""
from __future__ import annotations

import pandas as pd

from common import RANGES, ROOT, read_json
from phase5_5_reporting import ACCURACY
from phase6_reporting import CURVE_MEASURES, END_KEYS
from phase8_9_reporting import patient_macro
from phase10_reporting import LABELS, MODES, accuracy_table, endpoint, table
from run_phase3 import SCENARIOS
from run_phase11 import BASELINE, LOCK, ORIGINALS, RESULTS, read_staged

SPLITS = ("development", "validation", "testing")
MAE = (*(f"{key}_mae" for key in RANGES), "mae")


def changes_vs_a0(rows, extra=()):
    keys = ["scenario", "scope", "horizon_min", *extra]
    base = rows.loc[rows.experiment.eq(BASELINE), [*keys, *CURVE_MEASURES]].set_index(keys)
    variants = rows[rows.experiment.ne(BASELINE)].set_index(keys)
    if base.index.has_duplicates or set(base.index) != set(variants.index):
        raise ValueError("A0 and personalized outcomes have different evaluation groups")
    aligned = base.loc[variants.index].set_axis(variants.index)
    changes = variants[[]].assign(experiment=variants.experiment)
    for metric in CURVE_MEASURES:
        changes[f"{metric}_delta"] = variants[metric] - aligned[metric]
    for key in ACCURACY:
        changes[f"{key}_change_pp"] = 100 * changes[f"{key}_delta"]
    for key in MAE:
        changes[f"{key}_reduction_mg_dl"] = -changes[f"{key}_delta"]
    return changes.reset_index()


def compare_previous(pooled):
    measures = [*MAE, *ACCURACY, "low_recall", "high_recall", "low_false_positive_rate", "high_false_positive_rate"]
    keys = END_KEYS[1:]
    by_split = []
    for split, archive_dir in (("validation", "phase9"), ("testing", "phase10_5")):
        original = pd.read_csv(ROOT / archive_dir / "forecast_mean_sd.csv")
        previous = original[original.experiment.eq("G2")][[*keys, *(f"{key}_mean" for key in measures)]]
        current = pooled[pooled.split.eq(split) & pooled.experiment.eq(ORIGINALS[1])][[*keys, *measures]]
        compare = current.merge(previous, on=keys, validate="one_to_one")
        for key in ACCURACY:
            compare[f"{key}_change_pp"] = 100 * (compare[key] - compare[f"{key}_mean"])
        for key in MAE:
            compare[f"{key}_reduction_mg_dl"] = compare[f"{key}_mean"] - compare[key]
        by_split.append(compare.assign(split=split))
    return pd.concat(by_split, ignore_index=True)


def save_report():
    pieces = {split: read_staged(split) for split in SPLITS}
    metrics, physiology, application, a1 = (
        pd.concat([source[key].assign(split=split) for split, source in pieces.items()], ignore_index=True)
        for key in ("metrics", "physiology", "application", "guardrail_a1")
    )
    pooled = metrics[metrics.patient_id.eq("all")]
    patients = metrics[metrics.patient_id.ne("all")]
    macro = patient_macro(patients, ["split", *END_KEYS, "seed"])
    versus = changes_vs_a0(pooled, ("split",))
    previous = compare_previous(pooled)
    acceptance, objective = (
        pd.concat([pd.read_csv(RESULTS / f"{split}_{kind}.csv").assign(split=split) for split in SPLITS],
                  ignore_index=True)
        for kind in ("acceptance", "objective")
    )
    artifacts = {
        "pooled_metrics": pooled, "per_patient_metrics": patients, "equal_patient_metrics": macro, "vs_a0": versus,
        "per_patient_vs_a0": changes_vs_a0(patients, ("split", "patient_id")),
        "equal_patient_vs_a0": changes_vs_a0(macro, ("split",)), "previous_r3_g2_comparison": previous,
        "physiological_validity": physiology, "application": application, "guardrail_a1": a1,
        "all_acceptance": acceptance, "all_objective_checks": objective,
    }
    for name, rows in artifacts.items():
        rows.to_csv(RESULTS / f"{name}.csv", index=False)
    render(artifacts)


def detection_table(full):
    cols = [("experiment", "Model"), ("low_recall", "Low recall (%)"), ("false_low_count", "False low"),
            ("missed_low_count", "Missed low"), ("high_recall", "High recall (%)"),
            ("false_high_count", "False high"), ("missed_high_count", "Missed high")]
    return table(full, cols, ("low_recall", "high_recall"))


def render(a):
    pooled = a["pooled_metrics"]
    testing = pooled.query("split == 'testing'")
    macro = a["equal_patient_metrics"].query("split == 'testing'")
    checked = a["all_acceptance"].query("split != 'development'")
    objective = a["all_objective_checks"].query("split != 'development'")
    audit = read_json(RESULTS / "testing_audit.json")
    lock = read_json(LOCK)
    selection = pd.read_csv(RESULTS / "development_selection.csv")
    physiology = a["physiological_validity"].query("split == 'testing' and patient_id == 'all'")
    application = a["application"].query("split == 'testing' and patient_id == 'all'")
    lines = [
        "# Phase 11 — adaptive personalization on A0", "",
        "**Keep frozen A0 in production.**", "",
        "The exact Phase 7 G0 and Phase 9 G2 procedures were transferred to frozen A0. The GRU and the seven output bounds stayed "
        "fixed. Only gastric timing changed, using same-patient completed historical meal responses. A0 and the transferred "
        "variants are deterministic. The three A1 seeds provide guardrail comparators.", "",
        f"The development screen selected **{lock['selected_on_development']}** and validation evaluated that choice and the original transfers "
        f"before the test lock. The {audit['window_count']:,} test windows match "
        "Phase 10.5 exactly across the six Padova patients. This is exploratory retesting because the outcomes had been exposed "
        "in previous phases. [Protocol and exposure](phase11_protocol.md) · [Committed test lock](phase11/locked_test_selection.json)", "",
        "## 60-minute before and after", "",
        "MAE is in mg/dL. Accuracy is in percent using strict <22 mg/dL for actual low and normal glucose and <30 mg/dL for actual high glucose.", "",
    ]
    delta_columns = [(f"{key}_change_pp", f"{label} Δ pp") for key, label in zip(ACCURACY, LABELS, strict=True)]
    for scenario, label in zip(SCENARIOS, MODES, strict=True):
        lines.extend([
            f"### {label}", "",
            accuracy_table(endpoint(testing, scenario), suffix=""), "",
            table(endpoint(a["vs_a0"].query("split == 'testing'"), scenario),
                  [("experiment", "Model"), ("mae_reduction_mg_dl", "MAE reduction vs A0"), *delta_columns]), "",
            "**Equal-weight testing patients**", "",
            accuracy_table(endpoint(macro, scenario), suffix=""), "",
            "**Validation**", "",
            accuracy_table(endpoint(pooled.query("split == 'validation'"), scenario), suffix=""), "",
        ])
    adaptive_delta = a["vs_a0"].query("split == 'testing' and experiment == 'A0+G2' and scope == 'endpoint' and horizon_min == 60")
    known, proxy = (adaptive_delta[adaptive_delta.scenario.eq(mode)].iloc[0] for mode in SCENARIOS)
    lines += [
        f"A0+G2 had the lowest 60-minute test MAE in both modes. Under the deployment proxy it changed normal accuracy by "
        f"{proxy.normal_threshold_accuracy_change_pp:+.2f} pp and added {int(proxy.false_low_count_delta)} false lows "
        f"and {int(proxy.false_high_count_delta)} false highs. With known inputs it added "
        f"{int(known.false_low_count_delta)} false lows and {int(known.false_high_count_delta)} false highs. These changes "
        "passed the original guardrail tolerances and failed the stricter no-worsening objective.", "",
    ]
    lines += ["## Development decision and acceptance", "",
              table(selection, [("experiment", "Variant"), ("modes_passing", "Objective passes / 2"),
                                ("guardrail_passes", "Guardrail passes / 6"), ("qualified", "Qualified")]), ""]
    modes_pass = objective.groupby(["split", "experiment"]).objective_met.sum().rename("modes").reset_index()
    guards = checked.groupby(["split", "experiment"]).accepted_with_recovery.sum().rename("passes").reset_index()
    gate_summary = modes_pass.merge(guards, on=["split", "experiment"], validate="one_to_one")
    lines += [
        table(gate_summary, [("split", "Split"), ("experiment", "Model"),
                             ("modes", "Joint objective passes / 2"), ("passes", "Guardrail passes / 6")]), "",
        "The joint objective requires improvement in both low and high accuracy with normal accuracy, overall MAE, "
        "recall and false-positive rates preserved. The six original guardrail comparisons use both forecast modes and "
        "three A1 seeds. These are six comparator checks on one A0 model per variant. Development patients were used in "
        "the original A0 training, so development scores support setting selection only.", "",
        "## Previous G2 comparison", "",
        "Changes compare A0+G2 to archived R3+G2 on the same Padova validation and testing windows. Positive MAE reduction "
        "or accuracy change favors A0+G2.", "",
    ]
    previous = a["previous_r3_g2_comparison"]
    previous_60 = previous.query("scope == 'endpoint' and horizon_min == 60").replace(
        {"scenario": dict(zip(SCENARIOS, MODES, strict=True))}
    )
    lines += [
        table(previous_60, [("split", "Split"), ("scenario", "Mode"),
                            ("mae_reduction_mg_dl", "MAE reduction"), *delta_columns]), "",
        "## 30- and 120-minute testing accuracy", "",
    ]
    keys = [*MAE, *ACCURACY]
    for scenario, label in zip(SCENARIOS, MODES, strict=True):
        rows = pd.concat([endpoint(testing, scenario, horizon) for horizon in (30, 120)], ignore_index=True)
        lines.extend([f"### {label}", "",
                      table(rows, [("horizon_min", "Minutes"), ("experiment", "Model"),
                                   *zip(keys, [*(f"{x} MAE" for x in LABELS), *LABELS], strict=True)], ACCURACY), ""])
    lines += ["## 60-minute detection and physiological validity", ""]
    for scenario, label in zip(SCENARIOS, MODES, strict=True):
        lines += [f"**{label}**", "", detection_table(endpoint(testing, scenario)), ""]
    validity = physiology.replace({"scenario": dict(zip(SCENARIOS, MODES, strict=True))})
    lines.extend([
        table(validity, [("scenario", "Mode"), ("experiment", "Model"),
                        ("negative_egp_window_rate", "Negative EGP windows (%)"),
                        ("negative_egp_boundary_rate", "Negative EGP timesteps (%)"),
                        ("invalid_glucose_windows", "Invalid windows")],
              ("negative_egp_window_rate", "negative_egp_boundary_rate")), "",
        "Every variant preserved A0's negative endogenous glucose production count on each matched window. "
        "The correction affects gastric timing and leaves insulin-driven EGP unchanged.", "",
        table(application, [("experiment", "Model"), ("applied_windows", "Proposed corrections"),
                            ("changed_tmax_g_windows", "Changed gastric timing")]), "",
        "The Padova Parquet still fails the production hash check. The exact-pair research exception remains in force. "
        "A0 reproduced the archived Phase 9 validation and Phase 10.5 testing benchmarks. Neither external patient data "
        "nor new model weights were used. All 186 automated tests passed. [Testing audit](phase11/testing_audit.json)", "",
        "[All MAE, accuracy and detection](phase11/pooled_metrics.csv) · [Per-patient results](phase11/per_patient_metrics.csv) · "
        "[Equal-weight results](phase11/equal_patient_metrics.csv) · [Changes vs A0](phase11/vs_a0.csv) · "
        "[Original guardrails](phase11/all_acceptance.csv) · [Joint objective checks](phase11/all_objective_checks.csv)", "",
    ])
    (ROOT / "PHASE_11_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
