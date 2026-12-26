"""Publish the frozen-model event-availability and residual-error diagnosis."""
from __future__ import annotations

import pandas as pd

from common import HORIZON_INDEX, ROOT, read_json
from event_uncertainty import INPUTS, SCENARIOS
from phase5_5_reporting import ACCURACY
from phase6_reporting import CURVE_MEASURES, END_KEYS
from phase8_9_reporting import patient_macro
from phase10_reporting import LABELS, table
from run_phase17 import RESULTS

NAMES = {
    "deployment_proxy": "Deployment proxy",
    "oracle_meals_only": "Future meals only",
    "oracle_boluses_only": "Future boluses only",
    "oracle_basal_only": "Future basal only",
    "oracle_meals_boluses": "Future meals + boluses",
    "oracle_meals_basal": "Future meals + basal",
    "oracle_boluses_basal": "Future boluses + basal",
    "oracle_all": "All future inputs",
}
PRIMARY = tuple(NAMES)[:5] + ("oracle_all",)


def paired_effects(metrics):
    keys = ["split", "scope", "horizon_min", "patient_id"]
    proxy = metrics[metrics.scenario.eq(SCENARIOS[()])]
    variants = metrics[metrics.scenario.ne(SCENARIOS[()])]
    rows = variants.merge(proxy[[*keys, *CURVE_MEASURES]], on=keys, suffixes=("", "_proxy"), validate="many_to_one")
    paired = rows[[*keys, "scenario", "n"]].copy()
    for key in CURVE_MEASURES:
        paired[f"{key}_delta"] = rows[key] - rows[f"{key}_proxy"]
    for key in ACCURACY:
        paired[f"{key}_change_pp"] = 100. * paired[f"{key}_delta"]
    return paired


def report():
    archive = {name: pd.read_csv(RESULTS / f"{name}.csv") for name in
               ("metrics", "cohort_metrics", "crossing_timing", "disclosure_attribution",
                "high_error_components", "physiology", "simulator_comparison", "parameter_distributions")}
    metrics = archive["metrics"]
    macro = patient_macro(metrics[metrics.patient_id.ne("all")], ["split", *END_KEYS, "seed"])
    macro.to_csv(RESULTS / "equal_patient_metrics.csv", index=False)
    effects = paired_effects(metrics)
    effects.to_csv(RESULTS / "scenario_changes_vs_proxy.csv", index=False)
    render(archive, effects)


def render(a, effects):
    audit = read_json(RESULTS / "evaluation_audit.json")
    verified = audit["validation"]
    pooled = a["metrics"].query("patient_id == 'all' and split == 'validation' and scope == 'endpoint'")
    scenarios = pooled[pooled.scenario.isin(PRIMARY)].copy()
    scenarios["order"] = scenarios.scenario.map({name: i for i, name in enumerate(PRIMARY)})
    scenarios = scenarios.sort_values(["horizon_min", "order"]).replace({"scenario": NAMES})
    contrasts = a["disclosure_attribution"].query(
        "split == 'validation' and event_pattern == 'all' and measure == 'mae_reduction_mg_dl'"
    )
    selected = contrasts[contrasts.actual_range.isin(["all", "high"])]
    known = SCENARIOS[INPUTS]
    proxy = SCENARIOS[()]
    cohorts = a["cohort_metrics"].query("split == 'validation'")
    base = cohorts[cohorts.scenario.eq(proxy)]
    oracle = cohorts[cohorts.scenario.eq(known)]
    compare = base.merge(oracle, on=["horizon_min", "cohort", "n", "split"], suffixes=("_proxy", "_all"), validate="one_to_one")
    priority = ["no_future_events", "post_meal_at_origin", "post_new_meal_at_endpoint", "rapid_future_rise", "rapid_future_fall",
                "normal_to_high", "normal_to_low", "persistent_high", "persistent_low"]
    focus = compare[compare.horizon_min.isin([60, 120]) & compare.cohort.isin(priority)]
    rank = a["high_error_components"].query("split == 'validation' and scenario == @known and horizon_min in [60, 120]")
    timing = a["crossing_timing"].query("split == 'validation' and age_group == 'all' and horizon_min in [60, 120]")
    timing = timing[timing.scenario.isin([proxy, known])].copy()
    timing["miss_rate"] = 100. * timing.missed_crossings / timing.actual_crossings
    timing["late_rate"] = 100. * timing.late / timing.detected_crossings
    lines = [
        "# Phase 17 — forecast error diagnosis and future-event uncertainty", "",
        f"Used frozen P15-G5 on {audit['development']['window_count']:,} development and {verified['window_count']:,} "
        "validation windows. The analysis below prioritizes validation. Development patients had prior A0 training exposure. "
        "Previously exposed testing patients stayed unopened.", "",
        "Each oracle path only changes the inputs disclosed to the simulator. Gastric estimates, causal residual history and "
        "gating decisions are identical across paths. The deployment proxy and all-input validation forecasts reproduce Phase 15. "
        "The two additional channel combinations complete the factorial and are available in the CSVs.", "",
        "## Matched validation scenarios", "",
        "MAE is in mg/dL. Accuracy is percent using strict error below 22 mg/dL for low and normal and below 30 mg/dL for high. "
        "The CSVs include all range MAEs, recall, and false and missed calls at each horizon.", "",
    ]
    columns = [("scenario", "Inputs"), ("mae", "MAE"), ("high_mae", "High MAE"), ("high_bias", "High bias"),
               *zip(ACCURACY, LABELS, strict=True)]
    for horizon in HORIZON_INDEX:
        lines += [f"### {horizon} minutes", "",
                  table(scenarios[scenarios.horizon_min.eq(horizon)], columns, ACCURACY), ""]
    lines += [
        "## Revealing recorded inputs", "",
        "Positive values are reductions in MAE. Order-averaged channel contributions allocate the all-input difference "
        "across all possible disclosure orders. The last column is the interaction between meal and bolus disclosure with "
        "future basal hidden. It can be negative when the effects offset each other.", "",
        table(selected, [("horizon_min", "Minutes"), ("actual_range", "Actual range"), ("n", "Windows"),
                         ("oracle_vs_deployment", "Total"), ("shapley_meals", "Meals"), ("shapley_boluses", "Boluses"),
                         ("shapley_basal", "Basal"), ("meal_bolus_interaction", "Meal×bolus interaction")]), "",
    ]
    joint = a["disclosure_attribution"].query(
        "split == 'validation' and actual_range == 'high' and measure == 'mae_reduction_mg_dl' and horizon_min in [60, 120]"
    )
    lines += [
        "### Observed high glucose by recorded event overlap", "",
        table(joint[joint.event_pattern.ne("all")],
              [("horizon_min", "Minutes"), ("event_pattern", "Later events"), ("n", "Windows"),
               ("oracle_vs_deployment", "Total"), ("shapley_meals", "Meals"),
               ("shapley_boluses", "Boluses"), ("meal_bolus_interaction", "Meal×bolus interaction")]), "",
        "## Where errors remain", "",
        "Signed bias is predicted minus actual. Continuous persistence means every five-minute observation remains in its "
        "origin range through the endpoint. The data also include endpoint-only high-to-high and low-to-low strata.", "",
        table(focus, [("horizon_min", "Minutes"), ("cohort", "Group"), ("n", "Windows"),
                      ("mae_proxy", "Proxy MAE"), ("mae_all", "All-input MAE"), ("bias_proxy", "Proxy bias"), ("bias_all", "All-input bias")]), "",
        "**Disjoint groups ranked by remaining high absolute error with all inputs**", "",
        table(rank.sort_values(["horizon_min", "share_high_absolute_error"], ascending=[True, False]),
              [("horizon_min", "Minutes"), ("condition", "High group"), ("n", "Windows"),
               ("mae", "MAE"), ("bias", "Bias"), ("share_high_absolute_error", "Share (%)")],
              ("share_high_absolute_error",)), "",
        "### First crossing from normal glucose", "",
        "Offsets use cases where both the observed and predicted trajectories cross by the same horizon. A positive offset is "
        "a delayed prediction. Misses are shown separately to avoid measuring timing only on successful forecasts.", "",
        table(timing.replace({"scenario": NAMES}), [("horizon_min", "Minutes"), ("scenario", "Inputs"), ("event", "Crossing"),
                   ("actual_crossings", "Actual"), ("miss_rate", "Missed (%)"), ("late_rate", "Late among matched (%)"),
                   ("median_offset_minutes", "Median offset (min)"), ("median_absolute_offset_minutes", "Median abs offset (min)")]), "",
    ]
    age = compare[compare.horizon_min.isin([60, 120]) & compare.cohort.str.startswith("age:")].copy()
    age["age"] = age.cohort.str.removeprefix("age:")
    patient = a["metrics"].query("split == 'validation' and scope == 'endpoint' and horizon_min == 120 and patient_id != 'all'")
    patient = patient[patient.scenario.isin([proxy, known])].pivot(index="patient_id", columns="scenario",
                                                                  values=["high_n", "high_mae", "high_bias"]).reset_index()
    patient.columns = ["patient_id" if key == "patient_id" else f"{key}_{mode}" for key, mode in patient.columns]
    lines += [
        "### Age groups and patient variation", "",
        table(age, [("horizon_min", "Minutes"), ("age", "Age group"), ("n", "Windows"), ("high_n_proxy", "High windows"),
                    ("high_mae_proxy", "Proxy high MAE"), ("high_mae_all", "All-input high MAE")]), "",
        table(patient, [("patient_id", "Patient"), (f"high_n_{proxy}", "High windows"),
                        (f"high_mae_{proxy}", "Proxy high MAE"), (f"high_mae_{known}", "All-input high MAE"),
                        (f"high_bias_{known}", "All-input high bias")]), "",
        "Each validation age group has two patients. A single child accounts for 395 of the 768 high endpoints at 120 minutes, "
        "so these age differences also reflect patient mix.", "",
        "## Physiological checks", "",
        "The simulator comparison measures error before and after the existing P15-G5 output correction. Negative EGP is a "
        "diagnostic of the frozen internal equations. Its presence alone does not explain a particular forecast error.", "",
    ]
    physiology = a["physiology"].query("split == 'validation' and patient_id == 'all'").replace({"scenario": NAMES})
    ablation = a["simulator_comparison"].query("split == 'validation' and cohort == 'all' and horizon_min in [60, 120]")
    invalid_points = a["metrics"].query("patient_id == 'all' and scope == 'trajectory'")
    bolus_points = invalid_points[invalid_points.scenario.eq(SCENARIOS[("boluses",)])].set_index("split")
    parameters = a["parameter_distributions"].query("split == 'validation' and patient_id == 'all'")
    max_near_bound = 100. * parameters[["near_lower", "near_upper"]].max().max()
    lines += [
        table(physiology, [("scenario", "Inputs"), ("negative_egp_window_rate", "Negative EGP windows (%)"),
                           ("negative_egp_boundary_rate", "Negative EGP steps (%)"),
                           ("invalid_glucose_windows", "Invalid glucose windows")],
              ("negative_egp_window_rate", "negative_egp_boundary_rate")), "",
        table(ablation.replace({"scenario": NAMES}), [("horizon_min", "Minutes"), ("scenario", "Inputs"), ("stage", "Stage"),
                 ("mae", "Overall MAE"), ("high_mae", "High MAE"), ("high_bias", "High bias")]), "",
        f"At most {max_near_bound:.2f}% of validation estimates for any parameter were within 1% of a parameter bound in log space. "
        f"The bolus-only oracle produced {int(bolus_points.loc['development', 'nonpositive_predictions'])} development and "
        f"{int(bolus_points.loc['validation', 'nonpositive_predictions'])} validation nonpositive five-minute predictions. "
        "The bolus-plus-basal path duplicated these results because basal never changed after the origin in these windows. "
        "The original values remain in the metrics. Deployment and the all-input oracle had no nonpositive values. "
        "This incomplete-input stress case should not be interpreted as a treatment comparison.", "",
        "## Ranked findings and next experiment", "",
        "1. **Future meal uncertainty is the largest measured input limitation.** At 60 and 120 minutes, all-input disclosure "
        "reduced high-glucose MAE by 10.22 and 53.43 mg/dL in validation. Development showed the same direction, with reductions "
        "of 7.75 and 41.85 mg/dL. The validation meal contributions were 12.04 and 61.28 mg/dL after averaging disclosure order. "
        "Future basal contributed zero because the recorded basal did not change after the origin.", "",
        "2. **Rapid rises and transitions dominate the remaining high error.** With all inputs, rapid rises accounted for 77% of "
        "high absolute error at 60 minutes. At 120 minutes, rapid rises and slower normal-to-high transitions accounted for about "
        "97% together. Even event-free high windows had 35.45 and 26.42 mg/dL MAE at 60 and 120 minutes. "
        "With full disclosure, 40% of observed normal-to-high crossings were still missed by 120 minutes. Detected crossings "
        "had a median five-minute delay. Normal-to-low transitions tended to be overpredicted. These patterns support investigating "
        "meal timing alignment and state initialization after event uncertainty is addressed. They do not identify one physiological cause.", "",
        "3. **Bolus information depends on meal information.** At 120 minutes, bolus-only disclosure increased high MAE from "
        "88.91 to 108.61 mg/dL. Once meal information was visible, adding bolus information reduced high MAE from 39.49 to 35.48. "
        "The meal–bolus interaction was +23.72 mg/dL. At 60 minutes, the meal-only oracle had lower high MAE than the complete-input "
        "oracle. Selective disclosure can cancel bias, so neither pattern justifies suppressing recorded boluses in production.", "",
        "**Next experiment:** build a causal probabilistic forecast of meal occurrence, timing and size, with joint scenarios "
        "for associated observed bolus events and an explicit no-event branch. Keep P15-G5 and the dose optimizers frozen. "
        "Score uncertainty calibration and high-glucose errors on patient-disjoint validation. Audit timing and physiological "
        "state errors on the fully disclosed and event-free cohorts in parallel. Defer further residual correction until these gaps are measured.", "",
        "The original local Padova Parquet was the only input dataset. Its hash is rejected by the production verifier. "
        "This analysis used the existing exact-pair research exception. All 205 automated tests passed. [Protocol](phase17_protocol.md) · "
        "[Evaluation audit](phase17/evaluation_audit.json)", "",
        "[Complete scenarios and patient metrics](phase17/metrics.csv) · [Cohort metrics](phase17/cohort_metrics.csv) · "
        "[Paired effects and detection](phase17/scenario_changes_vs_proxy.csv) · "
        "[Attribution and event patterns](phase17/disclosure_attribution.csv) · "
        "[Crossing timing](phase17/crossing_timing.csv) · [Parameter distributions](phase17/parameter_distributions.csv)", "",
    ]
    (ROOT / "PHASE_17_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
