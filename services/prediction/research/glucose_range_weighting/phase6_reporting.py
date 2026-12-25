"""Aggregate physiological forecasts and retrospective fits separately."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd

from common import HORIZON_INDEX, ROOT, detection_metrics, optimize, range_labels, read_json, regression_metrics
from phase2_reporting import ENDPOINT_MEASURES, aggregate_across_seeds, paired_changes, with_frozen_baseline
from physiology_diagnostics import simulate_batch
from run_experiment import acceptance_table
from run_phase3 import SCENARIOS, SEEDS
from run_phase6 import ARCHIVE, ORACLE_MODE, PARAMETERS, REFERENCE_NAMES, RESULTS, native_forecast
from transition_metrics import diagnostic_rows

END_KEYS = ["experiment", "scenario", "scope", "horizon_min"]
CURVE_MEASURES = (*ENDPOINT_MEASURES, "rmse", "nonpositive_predictions")
MODE_TITLES = dict(zip(SCENARIOS, ("Known inputs", "Deployment proxy"), strict=True))


def correlation(x, y):
    if len(x) < 3 or np.ptp(x) == 0 or np.ptp(y) == 0:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def parameter_rows(name, seed, scenario, theta, predicted, target, records, near):
    low, high = np.log(optimize.LOWER), np.log(optimize.UPPER)
    logarithms = np.log(theta.astype(np.float64))
    normalized = (logarithms - low) / (high - low)
    origin = range_labels(records.origin_glucose_mg_dl.to_numpy())
    grouped_patients = records.groupby("patient_id").indices
    for horizon, position in HORIZON_INDEX.items():
        actual = range_labels(target[:, position])
        transition = np.char.add(np.char.add(origin, "_to_"), actual)
        error = predicted[:, position].astype(np.float64) - target[:, position]
        groups = {
            "all": {"all": slice(None)}, "target_range": {label: actual == label for label in np.unique(actual)},
            "transition": {label: transition == label for label in np.unique(transition)}, "patient": grouped_patients,
        }
        for kind, scopes in groups.items():
            for value, mask in scopes.items():
                values = theta[mask]
                for index, parameter in enumerate(PARAMETERS):
                    col = values[:, index]
                    fraction = normalized[mask, index]
                    q05, q50, q95 = np.quantile(col, [.05, .50, .95])
                    yield {
                        "experiment": name, "seed": seed, "scenario": scenario, "horizon_min": horizon,
                        "dimension": kind, "group": value, "parameter": parameter, "n": len(col),
                        "bound_lower": optimize.LOWER[index], "bound_upper": optimize.UPPER[index],
                        "mean": float(col.mean(dtype=np.float64)), "sd": float(col.std(dtype=np.float64)),
                        "minimum": float(col.min()), "p05": q05, "median": q50, "p95": q95, "maximum": float(col.max()),
                        "near_lower_fraction": float((fraction <= near).mean()),
                        "near_upper_fraction": float((fraction >= 1.0 - near).mean()),
                        "log_parameter_abs_error_r": correlation(logarithms[mask, index], np.abs(error[mask])),
                        "log_parameter_signed_error_r": correlation(logarithms[mask, index], error[mask]),
                    }


def metric_row(prediction, target):
    metrics = regression_metrics(prediction, target)
    metrics["nonpositive_predictions"] = int((prediction <= 0).sum())
    for event in ("low", "high"):
        detection = detection_metrics(prediction, target, event)
        metrics.update({f"{event}_recall": detection["recall"], f"false_{event}_count": detection["fp"],
                        f"missed_{event}_count": detection["fn"], f"{event}_false_positive_rate": detection["false_positive_rate"]})
    return metrics


def curve_metric_rows(name, seed, scenario, prediction, target, records):
    if not np.isfinite(prediction).all():
        raise ValueError(f"Nonfinite simulation for {name}, seed {seed}, {scenario}")
    groups = {"all": slice(None), **records.groupby("patient_id").indices}
    for patient, indexes in groups.items():
        for horizon, position in HORIZON_INDEX.items():
            yield {"experiment": name, "seed": seed, "scenario": scenario, "patient_id": patient, "scope": "endpoint",
                   "horizon_min": horizon, **metric_row(prediction[indexes, position], target[indexes, position])}
        yield {"experiment": name, "seed": seed, "scenario": scenario, "patient_id": patient, "scope": "trajectory",
               "horizon_min": 120, **metric_row(prediction[indexes], target[indexes])}


class Results:
    def __init__(self, config, diagnostic, records, target, chosen):
        self.config = config
        self.diagnostic = diagnostic
        self.records = records
        self.target = target
        self.chosen = chosen
        self.sample_records = records.iloc[chosen].reset_index(drop=True)
        self.sample_target = target[chosen]
        self.reference_archive = pd.read_csv(ARCHIVE / "endpoint_by_seed.csv")
        self.full_metrics, self.full_cohorts = [], []
        self.oracle_metrics, self.oracle_cohorts = [], []
        self.parameter_audit, self.fits, self.physiological = [], [], []
        self.curve_fit = []

    def append_full(self, name, seed, scenario, prediction):
        rows = list(curve_metric_rows(name, seed, scenario, prediction, self.target, self.records))
        self.full_metrics.extend(rows)
        self.full_cohorts.extend({"experiment": name, "seed": seed, **row} for row in diagnostic_rows(
            scenario, prediction, self.target, SimpleNamespace(records=self.records), self.diagnostic,
        ))
        return rows

    def append_oracle(self, name, seed, prediction):
        self.oracle_metrics.extend(curve_metric_rows(
            name, seed, ORACLE_MODE, prediction, self.sample_target, self.sample_records,
        ))
        self.oracle_cohorts.extend({"experiment": name, "seed": seed, **row} for row in diagnostic_rows(
            ORACLE_MODE, prediction, self.sample_target, SimpleNamespace(records=self.sample_records), self.diagnostic,
        ))
        true_range = range_labels(self.sample_target[:, 11])
        errors = prediction.astype(np.float64) - self.sample_target
        window_mae = np.abs(errors).mean(axis=1)
        for value, mask in (("all", np.ones(len(errors), dtype=bool)),
                            *((label, true_range == label) for label in ("low", "normal", "high"))):
            cell = window_mae[mask]
            self.curve_fit.append({
                "experiment": name, "seed": seed, "range_60m": value, "windows": len(cell),
                "trajectory_mae": cell.mean(), "trajectory_rmse": np.sqrt(np.square(errors[mask]).mean()),
                "median_window_mae": np.median(cell), "p90_window_mae": np.quantile(cell, .9),
                "fraction_window_mae_at_most_10": (cell <= 10.).mean(),
            })

    def reference(self, name, seed, scenario, prediction, theta):
        observed = self.append_full(name, seed, scenario, prediction)
        if scenario == SCENARIOS[0]:
            self.append_oracle("O1_R3" if name == "R3" else name, seed, prediction[self.chosen])
        self.parameter_audit.extend(parameter_rows(name, seed, scenario, theta, prediction, self.target, self.records,
                                                   self.config["near_bound_log_fraction"]))
        expected = self.reference_archive.query("experiment == @name and seed == @seed and scenario == @scenario")
        pooled = pd.DataFrame(observed).query("patient_id == 'all' and scope == 'endpoint'").set_index("horizon_min")
        expected = expected.set_index("horizon_min")
        cols = ["mae", "threshold_accuracy", "low_mae", "high_mae", "low_recall", "high_recall"]
        np.testing.assert_allclose(pooled[cols], expected.reindex(pooled.index)[cols], rtol=1e-6, atol=1e-7)
        return float((pooled.mae - expected.mae).abs().max())

    def sensitivity(self, name, seed, scenario, batch, extra):
        prediction, initialized, negative_egp = batch
        self.append_full(name, seed, scenario, prediction)
        origin_error = initialized - self.records.origin_glucose_mg_dl.to_numpy()
        self.physiological.append({
            "experiment": name, "seed": seed, "scenario": scenario, "windows": len(prediction),
            "initial_glucose_mae": np.abs(origin_error).mean(), "initial_glucose_bias": origin_error.mean(),
            "nonpositive_windows": int((prediction <= 0).any(axis=1).sum()),
            "windows_negative_egp": int((negative_egp > 0).sum()), **extra,
        })

    def oracle(self, fit_sets, history, future):
        verification = {}
        for fits in fit_sets:
            if any(fit.mse > fits["O2"].mse + 1e-8 for name, fit in fits.items() if name != "O2"):
                raise AssertionError("A widened fit lost its feasible O2 starting objective")
        for name in fit_sets[0]:
            fits = [item[name] for item in fit_sets]
            theta = np.stack([fit.theta for fit in fits])
            predictions = np.stack([fit.prediction for fit in fits])
            native = native_forecast(history, future, theta)
            np.testing.assert_allclose(predictions, native, rtol=0, atol=.003)
            if not (native > 0).all():
                raise ValueError("Native verification found a nonpositive oracle trajectory")
            if name in ("O2", "O3"):
                self.append_oracle(name, 0, native)
            else:
                name = f"S5_{PARAMETERS[int(name.split('_')[1])]}"
                self.append_oracle(name, 0, native)
            verification[name] = float(np.max(np.abs(native - predictions)))
            egp = simulate_batch(history, future, theta, np.full(len(theta), 70.0))[2]
            self.physiological.append({
                "experiment": name, "seed": 0, "scenario": ORACLE_MODE, "windows": len(fits),
                "initial_glucose_mae": 0., "initial_glucose_bias": 0., "nonpositive_windows": 0,
                "windows_negative_egp": int((egp > 0).sum()),
            })
            start_logs = [start for fit in fits for start in fit.summaries]
            lower, upper = np.asarray(optimize.LOWER), np.asarray(optimize.UPPER)
            if name == "O3":
                lower, upper = np.asarray([self.config["oracle"]["bounds"][key] for key in PARAMETERS]).T
            elif name.startswith("S5_"):
                label = name.removeprefix("S5_")
                index = PARAMETERS.index(label)
                lower[index], upper[index] = self.config["oracle"]["bounds"][label]
            progress = np.array([np.sqrt(fit.pre_verification_mse) - np.sqrt(fit.mse) for fit in fits])
            starts_within_01 = [
                sum(np.sqrt(log["mse"]) <= np.sqrt(fit.mse) + 0.1 for log in fit.summaries)
                for fit in fits
            ]
            self.fits.extend({
                "experiment": name, "parameter": parameter, "windows": len(fits), "solver_starts": len(start_logs),
                "solver_converged_starts": sum(log["status"] > 0 for log in start_logs),
                "windows_final_restart_converged": (sum(fit.summaries[-1]["status"] > 0 for fit in fits)
                                                    if name in ("O2", "O3") else None),
                "windows_two_attempts_within_0_1_rmse": sum(count >= 2 for count in starts_within_01),
                "verification_max_rmse_reduction": progress.max(), "verification_p95_rmse_reduction": np.quantile(progress, .95),
                "near_lower_fraction": np.mean((np.log(theta[:, i] / lower[i]) / np.log(upper[i] / lower[i])) <= .05),
                "near_upper_fraction": np.mean((np.log(theta[:, i] / lower[i]) / np.log(upper[i] / lower[i])) >= .95),
                "fraction_outside_original": np.mean((theta[:, i] < optimize.LOWER[i] * (1 - 1e-10))
                                                     | (theta[:, i] > optimize.UPPER[i] * (1 + 1e-10))),
            } for i, parameter in enumerate(PARAMETERS))
        return verification

    def save(self):
        full = pd.DataFrame(self.full_metrics)
        oracle = pd.DataFrame(self.oracle_metrics)
        full_cohorts = pd.DataFrame(self.full_cohorts)
        oracle_cohorts = pd.DataFrame(self.oracle_cohorts)
        endpoint = full.query("patient_id == 'all' and scope == 'endpoint'")
        sensitivity = endpoint[~endpoint.experiment.isin(REFERENCE_NAMES)]
        paired = []
        for scenario, data in endpoint.groupby("scenario"):
            candidates = sensitivity.loc[sensitivity.scenario.eq(scenario), "experiment"].unique()
            paired.append(paired_changes(data, [(name, "R3") for name in candidates],
                                         CURVE_MEASURES, ["scenario", "scope", "horizon_min"]))
        paired = pd.concat(paired, ignore_index=True)
        grouped_metrics = {
            "forecast_by_seed": full[full.patient_id.eq("all")], "forecast_mean_sd": metric_mean(full, per_patient=False),
            "forecast_patient_mean_sd": metric_mean(full, per_patient=True),
            "forecast_cohorts_mean_sd": cohort_mean(full_cohorts),
            "forecast_vs_R3_mean_sd": aggregate_across_seeds(paired, [*END_KEYS, "reference"], CURVE_MEASURES),
            "oracle_by_seed": oracle[oracle.patient_id.eq("all")], "oracle_mean_sd": metric_mean(oracle, per_patient=False),
            "oracle_patient_mean_sd": metric_mean(oracle, per_patient=True),
            "oracle_cohorts_mean_sd": cohort_mean(oracle_cohorts),
            "oracle_curve_fit": pd.DataFrame(self.curve_fit),
            "oracle_optimizer_and_bounds": pd.DataFrame(self.fits),
            "physiological_validity": pd.DataFrame(self.physiological), "forecast_acceptance": forecast_acceptance(full),
        }
        for name, frame in grouped_metrics.items():
            frame.to_csv(RESULTS / f"{name}.csv", index=False)
        for dimension, frame in pd.DataFrame(self.parameter_audit).groupby("dimension"):
            frame.to_csv(RESULTS / f"parameter_audit_{dimension}.csv", index=False)


def metric_mean(table, *, per_patient):
    rows = table[table.patient_id.ne("all") if per_patient else table.patient_id.eq("all")]
    keys = [*END_KEYS, "patient_id"] if per_patient else END_KEYS
    return aggregate_across_seeds(rows, keys, CURVE_MEASURES)


def cohort_mean(table):
    measures = ["mae", "bias", "threshold_accuracy", "slope_mae_mg_dl_min", "direction_error_rate"]
    return aggregate_across_seeds(table, ["experiment", "scenario", "horizon_min", "cohort"], measures).merge(
        table.groupby(["experiment", "scenario", "horizon_min", "cohort"]).n.first().reset_index(),
        on=["experiment", "scenario", "horizon_min", "cohort"],
    )


def forecast_acceptance(full):
    # A1 remains the established acceptance comparator and its committed Phase 5
    # endpoints and trajectory rows use the same verified validation windows.
    endpoint = pd.read_csv(ARCHIVE / "endpoint_by_seed.csv").query("experiment == 'A1'")
    trajectory = pd.read_csv(ROOT / "phase5/metrics.csv").query(
        "experiment == 'A1' and scope == 'trajectory' and aggregation == 'pooled'"
    )
    evaluations = pd.concat([full[full.patient_id.eq("all")], endpoint, trajectory], ignore_index=True)
    evaluations["aggregation"] = "pooled"
    rows = []
    for seed in SEEDS:
        shared = with_frozen_baseline(evaluations, seed)
        for scenario in SCENARIOS:
            data = shared[shared.scenario.eq(scenario)]
            names = [name for name in data.experiment.unique()
                     if name.startswith("S") and name != "S2_recorded_future_consumption"]
            invalid = data.groupby("experiment").nonpositive_predictions.sum().gt(0).astype(int)
            summaries = invalid.rename("numerical_failures").reset_index()
            checks = acceptance_table(data[data.scope.eq("endpoint")], data, summaries, candidates=names, seed=seed,
                                      scenario=scenario)
            rows.append(checks.assign(seed=seed, scenario=scenario))
    return pd.concat(rows, ignore_index=True)


def read_table(name):
    return pd.read_csv(RESULTS / f"{name}.csv")


def tabular(frame, names, columns):
    return frame.reindex(names)[columns].round(3).to_markdown()


def mode_at(frame, scenario, horizon, scope="endpoint"):
    return frame[frame.scenario.eq(scenario) & frame.horizon_min.eq(horizon) & frame.scope.eq(scope)].set_index("experiment")


def endpoint_report(frame, names, scenario):
    df = frame[frame.scenario.eq(scenario) & frame.scope.eq("endpoint")].copy()
    horizon = df.pivot(index="experiment", columns="horizon_min", values="mae_mean")
    at60 = mode_at(frame, scenario, 60)
    columns = ["low_mae_mean", "normal_mae_mean", "high_mae_mean", "balanced_mae_mean", "threshold_accuracy_mean",
               "low_recall_mean", "high_recall_mean"]
    table = horizon.join(at60[columns])
    table.columns = ["MAE 30", "MAE 60", "MAE 120", "Low MAE 60", "Normal MAE 60", "High MAE 60",
                     "Balanced MAE 60", "Accuracy 60", "Low recall 60", "High recall 60"]
    table[["Accuracy 60", "Low recall 60", "High recall 60"]] *= 100.0
    return tabular(table, names, list(table.columns))


def parameter_report(frame):
    selected = frame.query("experiment == 'R3' and scenario == 'known_inputs' and horizon_min == 60")
    fields = ["bound_lower", "bound_upper", "mean", "sd", "p05", "median", "p95", "near_lower_fraction", "near_upper_fraction"]
    table = selected.groupby("parameter")[fields].mean().reindex(PARAMETERS)
    table[["near_lower_fraction", "near_upper_fraction"]] *= 100.
    table.columns = ["Lower", "Upper", "Mean", "SD", "P05", "Median", "P95", "Near lower (%)", "Near upper (%)"]
    return table.to_markdown(floatfmt=".5g")


def sensitivity_report(frame, cohorts, physiology, weight_metadata):
    keys = ["scenario", "scope", "horizon_min"]
    baseline = frame.loc[frame.experiment.eq("R3"), [*keys, "mae_mean"]].rename(columns={"mae_mean": "r3_mae"})
    deltas = frame[frame.experiment.str.startswith("S") & frame.scope.eq("endpoint")].merge(
        baseline, on=keys, how="left", validate="many_to_one",
    )
    deltas["delta"] = deltas.mae_mean - deltas.r3_mae
    at60 = deltas.query("horizon_min == 60").pivot(index="experiment", columns="scenario", values="delta")
    at60 = at60.reindex(columns=list(SCENARIOS)).rename(columns=MODE_TITLES)
    conditions = {
        "S2": ["post_meal", "rapid_future_rise"], "S3": ["post_bolus", "rapid_future_fall"],
        "S4": ["normal_to_low", "normal_to_high"],
    }
    detail = cohorts.query("horizon_min == 60 and scenario == 'known_inputs'")
    detail = detail.pivot(index="experiment", columns="cohort", values="mae_mean")
    rows = []
    for name in at60.index:
        row = at60.loc[name].to_dict()
        group = conditions.get(name[:2], [])
        for condition in group:
            row[condition.replace("_", " ")] = detail.loc[name, condition] - detail.loc["R3", condition]
        rows.append(row)
    table = pd.DataFrame(rows, index=at60.index).round(3)
    align = physiology[physiology.experiment.str.startswith("S4")].groupby("experiment").agg(
        mean_origin_error=("initial_glucose_mae", "mean"), max_nonpositive_windows=("nonpositive_windows", "max"),
    )
    mass = (f"The original export and generation audit matched {weight_metadata['matched_rows']:,} validation rows "
            f"from {weight_metadata['version']}. Recorded virtual body masses span "
            f"{min(weight_metadata['virtual_weights_kg'].values()):.2f}–{max(weight_metadata['virtual_weights_kg'].values()):.2f} kg. "
            f"Partial ineligible rows excluded from the weight join: {weight_metadata['unmatched_partial_rows']}."
            if weight_metadata["trusted"] else "The weight source could not be verified. Fixed masses were varied for sensitivity only.")
    return [
        "## Isolated forecast sensitivity", "", mass, "",
        "Entries are 60-minute MAE changes in mg/dL relative to the same R3 seed, averaged across seeds. "
        "Negative values indicate improvement. Condition columns use known inputs. "
        "Recorded future consumption uses retrospective event records and has no deployment row.", "",
        table.fillna("—").to_markdown(), "",
        "Initialization checks show the mean absolute Q1-origin error converted to mg/dL and the largest "
        "count of invalid glucose paths across one seed and mode. Those rows retain the raw simulator outputs for diagnosis.", "",
        align.round(3).to_markdown(), "",
    ]


def write_report():
    provenance = read_json(RESULTS / "provenance.json")
    forecast, oracle = (read_table(name) for name in ("forecast_mean_sd", "oracle_mean_sd"))
    fcohort = read_table("forecast_cohorts_mean_sd")
    audit = read_table("parameter_audit_all")
    range_audit = read_table("parameter_audit_target_range")
    patient_audit = read_table("parameter_audit_patient")
    physiology = read_table("physiological_validity")
    convergence = read_table("oracle_optimizer_and_bounds")
    curve = read_table("oracle_curve_fit").groupby(["experiment", "range_60m"]).mean(numeric_only=True)
    acceptance = read_table("forecast_acceptance")
    curve_all = curve.xs("all", level="range_60m")
    o1, o2, o3 = (float(curve_all.loc[name, "trajectory_mae"]) for name in ("O1_R3", "O2", "O3"))
    oracle60 = mode_at(oracle, ORACLE_MODE, 60)
    method_names = ["A0", "T4", "P3", "O1_R3", "O2", "O3"]
    fit_table = curve.loc[["O1_R3", "O2", "O3"],
                          ["windows", "trajectory_mae", "trajectory_rmse", "p90_window_mae", "fraction_window_mae_at_most_10"]]
    status = convergence.query("experiment in ['O2', 'O3'] and parameter == 'si1'").set_index("experiment")
    rank_bounds = curve_all[curve_all.index.str.startswith("S5_")].trajectory_rmse - curve_all.loc["O2", "trajectory_rmse"]
    rank_bounds.index = rank_bounds.index.str.removeprefix("S5_")
    bounds = convergence[convergence.experiment.eq("O3")].set_index("parameter")[["fraction_outside_original"]]
    bounds["OAT delta trajectory RMSE"] = rank_bounds
    f60 = {mode: mode_at(forecast, mode, 60) for mode in SCENARIOS}
    fknown = f60[SCENARIOS[0]]
    known_conditions = fcohort.query("scenario == 'known_inputs' and horizon_min == 60").pivot(
        index="experiment", columns="cohort", values="mae_mean",
    )
    weight_name = "S1_recorded_weight"
    if weight_name in f60[SCENARIOS[0]].index:
        maes = [f60[mode].loc[weight_name, "mae_mean"] - f60[mode].loc["R3", "mae_mean"] for mode in SCENARIOS]
        balanced = [f60[mode].loc[weight_name, "balanced_mae_mean"] - f60[mode].loc["R3", "balanced_mae_mean"]
                    for mode in SCENARIOS]
        weight_claim = (f"Recorded mass changed pooled 60-minute MAE by {maes[0]:+.2f} mg/dL with known inputs "
                        f"and {maes[1]:+.2f} mg/dL in deployment. Balanced MAE changed by {balanced[0]:+.2f} and "
                        f"{balanced[1]:+.2f} mg/dL, respectively.")
    else:
        weight_claim = "The matched weight export was unavailable, so the mass results show sensitivity to fixed assumptions."
    origin_only = f60[SCENARIOS[0]].loc["S4_origin_only", "mae_mean"] - f60[SCENARIOS[0]].loc["R3", "mae_mean"]
    no_alignment = f60[SCENARIOS[0]].loc["S4_none", "mae_mean"] - f60[SCENARIOS[0]].loc["R3", "mae_mean"]
    rate_low = float(curve.loc[("O2", "low"), "fraction_window_mae_at_most_10"] * 100)
    rate_high = float(curve.loc[("O2", "high"), "fraction_window_mae_at_most_10"] * 100)
    near_bound = audit[["near_lower_fraction", "near_upper_fraction"]].to_numpy().max() * 100.0
    low_cases = int(curve.loc[("O2", "low"), "windows"])
    high_cases = int(curve.loc[("O2", "high"), "windows"])
    r3_range = range_audit.query("experiment == 'R3' and scenario == 'known_inputs' and horizon_min == 60").pivot_table(
        index="group", columns="parameter", values="mean",
    )
    r3_patient = patient_audit.query(
        "experiment == 'R3' and scenario == 'known_inputs' and horizon_min == 60 and parameter == 'tmax_i'"
    ).groupby("group")["mean"].mean()
    negative_flux = physiology[physiology.scenario.eq(ORACLE_MODE)].set_index("experiment").windows_negative_egp
    meal_transition_drop = known_conditions.loc["R3", "normal_to_high"] - known_conditions.loc["S2_tmax_g_0.8x", "normal_to_high"]
    meal_balanced_delta = fknown.loc["S2_tmax_g_0.8x", "balanced_mae_mean"] - fknown.loc["R3", "balanced_mae_mean"]
    passes = acceptance.groupby(["experiment", "scenario"]).accepted.sum().unstack().reindex(columns=SCENARIOS)
    mode_passes = passes.max().astype(int)
    lines = [
        "# Phase 6 — physiological model limitations", "",
        f"On {provenance['oracle_sample_size']} matched validation windows, R3's mean 120-minute trajectory MAE was "
        f"**{o1:.2f} mg/dL**. Retrospective parameter fitting reduced it to **{o2:.2f}** within the original bounds "
        f"and **{o3:.2f}** with expanded bounds. The fitted runs use future CGM and recorded future inputs.", "",
        "## Matched forecast references", "",
        "All forecast comparisons use the six audited validation patients and 10,881 windows. "
        "A0 is one frozen result. T4, P3 and R3 use seed-mean metrics from the three existing checkpoints. "
        "Testing patients were excluded. The original exploratory dataset hash override and strict "
        "accuracy thresholds of <22 mg/dL for low/normal and <30 mg/dL for high glucose were retained.", "",
    ]
    for scenario in SCENARIOS:
        lines.extend([f"### {MODE_TITLES[scenario]}", "",
                      "MAE in mg/dL and 60-minute accuracy and recall in percent.", "",
                      endpoint_report(forecast, REFERENCE_NAMES, scenario), ""])
    lines.extend([
        "## Parameter estimates", "",
        "R3 known-input 60-minute estimates below show seed-mean distribution summaries. Near a bound means "
        "within 5% of the log interval. The full tables include A0, T4 and P3, both forecast modes, ranges, "
        "transitions and individual patients. Correlations compare log parameters with absolute or signed error "
        "within each group. They summarize associations between fitted outputs and errors.", "",
        parameter_report(audit), "",
        f"The maximum observed near-bound rate across the references was **{near_bound:.2f}%**. R3 mean gastric "
        f"timing was {r3_range.loc['low', 'tmax_g']:.1f} minutes in low cases, "
        f"{r3_range.loc['normal', 'tmax_g']:.1f} minutes in normal cases and "
        f"{r3_range.loc['high', 'tmax_g']:.1f} minutes in high cases. Mean insulin timing by patient ranged from "
        f"{r3_patient.min():.1f} to {r3_patient.max():.1f} minutes.", "",
        "## Retrospective oracle", "",
        "Each patient’s windows were stratified by actual +60-minute range and rise/fall category. The table describes "
        "that deliberately enriched sample without population reweighting. Every comparator uses the same windows and "
        "recorded controls. Fits optimize trajectory squared error over all 24 targets while recomputing Q1-aligned "
        "physiological initialization for each trial. The winning fitted trajectories were replayed through the native simulator.", "",
        endpoint_report(oracle, method_names, ORACLE_MODE), "",
        "Curve-fit errors by the actual +60-minute range, including the full two-hour trajectory for each case.", "",
        fit_table.round(3).reset_index().to_markdown(index=False), "",
        "The original-bounds fitted paths have 60-minute low/high recalls of "
        f"{oracle60.loc['O2', 'low_recall_mean'] * 100:.1f}% and {oracle60.loc['O2', 'high_recall_mean'] * 100:.1f}%. "
        f"Two-hour window MAE was at most 10 mg/dL for {rate_low:.1f}% of the {low_cases} +60-minute low cases and "
        f"{rate_high:.1f}% of the {high_cases} high cases. At a forecast boundary the native endogenous-production term "
        f"became negative in {negative_flux['O2']} O2 windows and {negative_flux['O3']} O3 windows. "
        "These are mathematical fits and the sign reversal limits their physiological interpretation.", "",
        "Optima were checked with independent starts and a tighter restart from the best solution. "
        "Attempt agreement includes the verification restart. Some starts reached their evaluation budget. "
        "The remaining error reduction at verification measures sensitivity to a tighter local solve.", "",
        status[["solver_starts", "solver_converged_starts", "windows_final_restart_converged",
                "windows_two_attempts_within_0_1_rmse", "verification_p95_rmse_reduction",
                "verification_max_rmse_reduction"]].round(5).to_markdown(), "",
        "## Individual bound restrictions", "",
        "Each one-at-a-time (OAT) fit widens just one original bound pair and refits all seven parameters, "
        "retaining O2 as a feasible start. Negative RMSE deltas indicate better trajectory fit. "
        "The expanded oracle is a positive, modest stress test around the current numerical limits. "
        "Its bounds are experimental search intervals. [Hovorka model reference](https://pubmed.ncbi.nlm.nih.gov/15382830/)", "",
        bounds.round(4).to_markdown(), "",
        *sensitivity_report(forecast, fcohort, physiology, provenance["weight_metadata"]),
        "## Findings and next experiment", "",
        f"1. **Simulator capacity.** The bounded simulator reproduced many sampled high and low trajectories under retrospective "
        f"fitting. Its residual two-hour trajectory MAE was {o2:.2f} mg/dL. The curve-fit table shows the error tail and outcome-specific coverage.",
        f"2. **Parameter estimation.** Flexible per-window parameters recovered {o1 - o2:.2f} mg/dL "
        f"({100 * (o1 - o2) / o1:.1f}%) of R3's sampled trajectory MAE. That is fitting headroom. The fitted parameters can also "
        "absorb input error, initialization error and simulator mismatch, so the gap cannot identify a causal GRU share.",
        f"3. **Bounds.** Widening all bounds recovered a further {o2 - o3:.2f} mg/dL. The OAT table identifies which single relaxations "
        "open a fitting direction. Bound hits in an oracle are distinct from saturation in a GRU forecast.",
        f"4. **Weight.** {weight_claim} The one-factor substitution keeps GRU outputs frozen, so it cannot estimate the benefit of retraining with weight.",
        f"5. **Initialization.** Removing alignment changed known-input 60-minute MAE by {no_alignment:+.2f} mg/dL. "
        f"Aligning only at origin changed it by {origin_only:+.2f} mg/dL. The difference separates the role of observed origin glucose "
        "from the effect of historical corrections on the hidden state.",
        f"6. **First priority.** Preserve repeated Q1 alignment and improve forecast-time parameter estimation. A shorter "
        f"gastric time constant lowered known-input balanced MAE by {-meal_balanced_delta:.2f} mg/dL and normal-to-high "
        f"MAE by {meal_transition_drop:.2f} mg/dL, while missing the original guardrails. It identifies meal absorption timing as "
        "a candidate for calibration. The negative production term deserves its own structural check.",
        "7. **Next experiment.** Transfer the archived past-only calibration approach to frozen R3, starting with a single bounded "
        "gastric timing correction estimated from earlier meals. Select the correction on development, then test both modes "
        "against frozen R3 and A0 with the existing low-glucose gates. Keep a separate hepatic-flux validity check.",
        "",
        f"The maximum original acceptance pass count among isolated sensitivities was "
        f"{mode_passes[SCENARIOS[0]]}/3 seeds with known inputs and {mode_passes[SCENARIOS[1]]}/3 in the deployment proxy. "
        "The higher si3 sensitivity reached those counts and increased the number of windows with negative endogenous production. "
        "Retain frozen A0 in production.", "",
        "See [forecast metrics](phase6/forecast_mean_sd.csv), [per-patient forecasts](phase6/forecast_patient_mean_sd.csv), "
        "[forecast diagnostics](phase6/forecast_cohorts_mean_sd.csv), [guardrails](phase6/forecast_acceptance.csv), "
        "[oracle metrics](phase6/oracle_mean_sd.csv), [per-patient oracle results](phase6/oracle_patient_mean_sd.csv), "
        "[oracle diagnostics](phase6/oracle_cohorts_mean_sd.csv), [solver checks](phase6/oracle_optimizer_and_bounds.csv), "
        "[stratum counts](phase6/oracle_sample_counts.csv), and [provenance](phase6/provenance.json).", "",
        "The parameter audit includes [pooled](phase6/parameter_audit_all.csv), [range](phase6/parameter_audit_target_range.csv), "
        "[transition](phase6/parameter_audit_transition.csv), and [patient](phase6/parameter_audit_patient.csv) estimates.", "",
    ])
    (ROOT / "PHASE_6_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
