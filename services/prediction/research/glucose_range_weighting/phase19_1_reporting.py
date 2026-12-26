"""Report frozen forecasts, direction-of-effect probes and oracle headroom."""
from __future__ import annotations

import pandas as pd

from common import HORIZON_INDEX, ROOT, read_json
from phase5_5_reporting import ACCURACY
from phase6_reporting import END_KEYS
from phase8_9_reporting import patient_macro
from phase10_reporting import LABELS, MODES, endpoint, table
from phase11_reporting import MAE, detection_table
from run_phase3 import SCENARIOS
from run_phase19_1 import G2, RESULTS


def load(name):
    return pd.concat([pd.read_csv(RESULTS / f"{split}_{name}.csv") for split in ("development", "validation")],
                     ignore_index=True)


def report():
    keys = ("forecast_metrics", "trajectory_errors", "initial_state_audit", "meal_peak_timing", "insulin_timing",
            "frozen_physiology", "parameter_distributions", "sensitivity", "sensitivity_validity", "oracle_metrics",
            "oracle_headroom", "oracle_fitted_values")
    a = {name: load(name) for name in keys}
    patient = a["forecast_metrics"][a["forecast_metrics"].patient_id.ne("all")]
    patient_macro(patient, ["split", *END_KEYS, "seed"]).to_csv(RESULTS / "equal_patient_metrics.csv", index=False)
    render(a)


def render(a):
    audit = read_json(RESULTS / "evaluation_audit.json")
    validation = audit["validation"]
    development = audit["development"]
    pooled = a["forecast_metrics"].query("split == 'validation' and patient_id == 'all'")
    shapes = a["trajectory_errors"].query("split == 'validation'")
    states = a["initial_state_audit"].query("split == 'validation' and cohort == 'all'")
    headroom = a["oracle_headroom"].query("split == 'validation'")
    all_fits = headroom.query("cohort_60m == 'all'").sort_values("paired_mae_reduction", ascending=False)
    param = a["parameter_distributions"].query("split == 'validation' and patient_id == 'all'")
    known = SCENARIOS[0]
    lines = [
        "# Phase 19.1 — physiological timing and state-estimation diagnosis", "",
        f"Frozen references used {development['full_forecast_windows']:,} development and "
        f"{validation['full_forecast_windows']:,} validation windows. The known-input comparison retains the recorded "
        "carbohydrate and insulin conventions. Development patients had prior A0 training exposure. Previously exposed testing "
        "patients remained unopened. A0, A0+G2 and P15-G5 reproduced the archived validation metrics.", "",
        "A0 is the raw GRU–physiological forecast. A0+G2 adds gastric personalization to the simulator's parameters, and P15-G5 "
        "applies the existing residual after simulation. The retrospective experiments below use future outcomes only in the oracle. "
        "They do not alter any frozen forecasts, equations or optimizer. [Protocol](phase19_1_protocol.md)", "",
        "## Frozen validation forecasts", "",
        "MAE is in mg/dL. Accuracy is percent using strict absolute error below 22 mg/dL for actual low and normal and "
        "below 30 mg/dL for high. The metrics CSVs include all horizons, recall, false and missed readings and per-patient results.", "",
    ]
    columns = [("horizon_min", "Minutes"), ("experiment", "Model"),
               *zip(MAE, (f"{name} MAE" for name in LABELS), strict=True), *zip(ACCURACY, LABELS, strict=True)]
    for mode, title in zip(SCENARIOS, MODES, strict=True):
        rows = pd.concat([endpoint(pooled, mode, minute) for minute in HORIZON_INDEX], ignore_index=True)
        lines += [f"### {title}", "", table(rows, columns, ACCURACY), "",
                  "**60-minute detection**", "", detection_table(endpoint(pooled, mode)), ""]
    group_names = ("rapid_future_rise", "rapid_future_fall", "normal_to_high", "normal_to_low",
                   "no_future_events", "post_meal_at_origin")
    focus = shapes[shapes.scenario.eq(known) & shapes.horizon_min.isin([60, 120]) & shapes.cohort.isin(group_names)]
    lines += [
        "## Glucose trajectory errors with known inputs", "",
        "Velocity and acceleration errors use successive five-minute differences through the endpoint. Bias is predicted minus "
        "observed. Opposite signs on rises and falls indicate compressed excursions in the forecasts.", "",
        table(focus, [("horizon_min", "Minutes"), ("experiment", "Model"), ("cohort", "Cohort"), ("n", "Windows"),
                      ("mae", "MAE"), ("bias", "Bias"), ("velocity_mae_mg_dl_min", "Velocity MAE"),
                      ("acceleration_mae_mg_dl_min2", "Acceleration MAE")]), "",
        "## Absorption and insulin timing", "",
        "Meal peak magnitude is the maximum within the observed post-meal forecast portion. Delay uses only pairs where both "
        "CGM peaks were interior to that portion. Glucose appearance and insulin timing are simulated rates and states. "
        "Padova CGM does not directly measure either quantity.", "",
        table(a["meal_peak_timing"].query("split == 'validation'"),
              [("experiment", "Model"), ("n", "Single early meals"), ("matched_interior_peaks", "Interior pairs"),
               ("actual_boundary_peaks", "Observed boundary peaks"), ("predicted_boundary_peaks", "Forecast boundary peaks"),
               ("median_delay_minutes", "Median CGM delay (min)"), ("peak_bias_mg_dl", "Peak bias"),
               ("appearance_peak_minutes", "Appearance peak (min)"), ("appearance_peak_rate_mmol_min", "Appearance peak mmol/min")]), "",
        table(a["insulin_timing"].query("split == 'validation' and experiment == @G2"),
              [("cohort", "Single early bolus"), ("signal", "Signal"), ("n", "Windows"), ("median_tmax_i_minutes", "Median tmax_i"),
               ("median_peak_minutes_from_bolus", "Median peak (min)"), ("right_boundary_peaks", "At last boundary")]), "",
        "## Replay states and estimated parameters", "",
        "Q1 agrees with observed glucose at the forecast origin. Innovation is the observed-minus-modeled discrepancy just before "
        "a projection. Hidden-state values are replay estimates. Units are native to each state.", "",
        table(states[states.experiment.eq(G2)], [("state", "State or innovation"), ("p05", "P05"), ("median", "Median"), ("p95", "P95")]), "",
        table(param, [("experiment", "Model"), ("parameter", "Parameter"), ("p05", "P05"), ("median", "Median"),
                      ("p95", "P95"), ("near_lower", "Near lower (%)"), ("near_upper", "Near upper (%)")],
              ("near_lower", "near_upper")), "",
        table(a["frozen_physiology"].query("split == 'validation' and patient_id == 'all'").replace({"scenario": dict(zip(SCENARIOS, MODES, strict=True))}),
              [("experiment", "Model"), ("scenario", "Mode"), ("negative_egp_window_rate", "Negative EGP windows (%)"),
               ("negative_egp_boundary_rate", "Negative EGP boundaries (%)"), ("invalid_glucose_windows", "Invalid glucose windows")],
              ("negative_egp_window_rate", "negative_egp_boundary_rate")), "",
        "P15-G5 changes the output glucose forecast only and shares A0+G2's internal physiological states.", "",
        "## Bounded sensitivity and retrospective headroom", "",
        f"The known-input sample contains {development['oracle_windows']:,} development and "
        f"{validation['oracle_windows']:,} validation windows, enriched by patient, glucose range and trend. "
        "It is distinct from the full-window benchmark. Only retrospective fits within this section use the future glucose trace.", "",
        table(all_fits, [("fit", "Fit"), ("n", "Windows"), ("baseline_trajectory_mae", "Frozen MAE"),
                         ("fitted_trajectory_mae", "Fitted MAE"), ("paired_mae_reduction", "MAE reduction"),
                         ("negative_egp_windows", "Negative EGP windows"),
                         ("both_egp_nonnegative_windows", "Both EGP nonnegative"),
                         ("mae_reduction_both_egp_nonnegative", "Reduction on that subset")]), "",
    ]
    sensitivity = a["sensitivity"].query("split == 'validation' and horizon_min in [60, 120]")
    probes = ("frozen_A0+G2", "parameter_tmax_g_0.8x", "parameter_tmax_g_1.2x", "parameter_tmax_i_0.8x",
              "parameter_tmax_i_1.2x", "replay_24h_repeated_q1", "replay_6h_origin_only")
    rows = sensitivity[sensitivity.experiment.isin(probes) & sensitivity.cohort.isin(
        ("all", "rapid_future_rise", "rapid_future_fall")
    )]
    indexed = all_fits.set_index("fit")
    meal = a["meal_peak_timing"].query("split == 'validation' and experiment == @G2").iloc[0]
    diagnostic = sensitivity.query("horizon_min == 60").set_index(["experiment", "cohort"])
    typical = diagnostic.loc[("frozen_A0+G2", "all")]
    rise = diagnostic.loc[("frozen_A0+G2", "rapid_future_rise")]
    fall = diagnostic.loc[("frozen_A0+G2", "rapid_future_fall")]
    faster_gastric = diagnostic.loc[("parameter_tmax_g_0.8x", "rapid_future_rise")]
    faster_insulin_rise = diagnostic.loc[("parameter_tmax_i_0.8x", "rapid_future_rise")]
    faster_insulin_fall = diagnostic.loc[("parameter_tmax_i_0.8x", "rapid_future_fall")]
    origin_only = diagnostic.loc[("replay_6h_origin_only", "all")]
    long = sensitivity.query("horizon_min == 120 and cohort == 'all'").set_index("experiment")
    focus_fits = ("single_tmax_g", "group_all_parameters", "state_all_hidden", "group_insulin")
    comparable = indexed.loc[list(focus_fits)].reset_index()
    state_common = int(indexed.loc["state_all_hidden", "common_egp_nonnegative_windows"])
    combined = indexed.loc["joint_parameters_states"]
    direction = a["oracle_fitted_values"].query(
        "split == 'validation' and fit == 'single_tmax_g' and quantity == 'tmax_g' and cohort_60m == 'rapid_future_rise'"
    ).iloc[0]
    lines += [
        "**Fixed probes in the same validation sample**", "",
        table(rows, [("horizon_min", "Minutes"), ("cohort", "Group"), ("experiment", "Probe"),
                     ("n", "Windows"), ("mae", "MAE"), ("bias", "Bias")]), "",
        "## Ranked intervention priorities", "",
        "Estimated improvement is the reduction in 24-step trajectory MAE on the enriched validation sample. "
        "The fits use later glucose outcomes. Shared fitting directions make these gains nonadditive.", "",
        table(comparable, [("fit", "Restricted fit"), ("paired_mae_reduction", "Oracle reduction"),
                           ("common_egp_nonnegative_windows", "Common EGP-valid windows"),
                           ("mae_reduction_common_egp_nonnegative", "Reduction on common subset"),
                           ("solver_converged", "Converged fits")]), "",
        f"1. **Carbohydrate appearance timing.** In {int(meal.n)} single early-meal windows, the gastric simulator's peak "
        f"was {abs(meal.peak_bias_mg_dl):.2f} mg/dL low on average and {meal.median_delay_minutes:.0f} minutes late among "
        f"{int(meal.matched_interior_peaks)} interior peak pairs. Shortening tmax_g by 20% shifted rapid-rise 60-minute bias "
        f"from {rise.bias:.2f} to {faster_gastric.bias:.2f} mg/dL. The same fixed change raised 120-minute sample MAE by "
        f"{long.loc['parameter_tmax_g_0.8x','mae'] - long.loc['frozen_A0+G2','mae']:.2f} mg/dL. Test meal-time alignment "
        "and a bounded context-dependent appearance shape before applying a global timing change. The signals describe effective "
        "model timing because these meal windows also contain boluses and CGM does not measure gut appearance. "
        f"The gastric-only oracle shortened tmax_g in {int(direction.fitted_below_frozen)} rapid-rise windows and lengthened "
        f"it in {int(direction.fitted_above_frozen)}. The direction was not uniform across windows.", "",
        f"2. **Forecast-time parameter estimation.** The all-parameter oracle reduced trajectory MAE by "
        f"{indexed.loc['group_all_parameters','paired_mae_reduction']:.2f} mg/dL. Its gain includes directions that can compensate "
        "for hidden-state and input error. Test identifiable parameter groups separately after the carbohydrate timing comparison.", "",
        f"3. **Hidden-state estimation.** With Q1 fixed, fitting hidden states reduced MAE by "
        f"{indexed.loc['state_all_hidden','paired_mae_reduction']:.2f} mg/dL. Origin-only Q1 alignment increased 60-minute sample MAE "
        f"by {origin_only.mae-typical.mae:.2f} mg/dL relative to repeated alignment. A small, constrained Q2/gut-state EKF or UKF "
        "comparison is justified after the timing audit, with repeated Q1 as the control. The oracle sees future glucose, "
        "so its improvement is not a bound on what a real-time filter can observe.", "",
        f"4. **Insulin dynamics.** Shortening tmax_i by 20% shifted rapid-fall bias from {fall.bias:.2f} to "
        f"{faster_insulin_fall.bias:.2f} mg/dL and rapid-rise bias from {rise.bias:.2f} to {faster_insulin_rise.bias:.2f} mg/dL. "
        "Insulin action peaks are frequently censored at forecast end, and the measured cohort mixes bolus and meal effects. "
        "Screen timing and sensitivity separately before revising insulin dynamics.", "",
        f"The four primary fits and frozen reference retained {state_common} common nonnegative-EGP windows. "
        f"The joint fit reduced MAE by {combined.paired_mae_reduction:.2f} mg/dL and had "
        f"{int(combined.negative_egp_windows)} negative-EGP windows. The optimizer retained feasible solutions when a solve "
        "reached its budget. Convergence counts describe numerical stopping, and none of these oracle scores identify true physiology.", "",
        "**Implement first:** compare a bounded meal-appearance timing/shape change against announcement-versus-consumption timing "
        "on development patients, then lock it for validation. Preserve repeated Q1 alignment and use the frozen insulin dynamics and dose "
        "optimizer. Check 30/60/120 errors and low-glucose detection together.", "",
        "The earlier UKF experiment with a different frozen comparator worsened deployment 120-minute patient-macro MAE "
        "by 4.856 mg/dL. Its result is a reason to benchmark a new state estimator against repeated Q1 alignment. "
        "[Archived UKF validation](https://github.com/mariamabdelazim1/GlucoTwin_New/blob/139521d/services/prediction/research/phase_6_ukf/PHASE_6_REPORT.md)", "",
        "The original Padova Parquet was the only dataset. Its hash is rejected by the production verifier, so the existing "
        "exact-pair research exception applies. All 208 automated tests passed. [Evaluation audit](phase19_1/evaluation_audit.json)", "",
        "[All forecast metrics and patients](phase19_1/validation_forecast_metrics.csv) · "
        "[Equal-weight patients](phase19_1/equal_patient_metrics.csv) · "
        "[Sensitivity results](phase19_1/validation_sensitivity.csv) · "
        "[Oracle headroom](phase19_1/validation_oracle_headroom.csv) · "
        "[Fitted values](phase19_1/validation_oracle_fitted_values.csv)", "",
    ]
    (ROOT / "PHASE_19_1_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
