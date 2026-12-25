"""Patient-level summaries for the retraining and adaptive experiments."""
from __future__ import annotations

import pandas as pd

from common import HORIZON_INDEX, RANGES, ROOT, read_json
from phase2_reporting import aggregate_across_seeds, paired_changes
from phase5_5_reporting import ACCURACY, comparison_table
from phase6_reporting import CURVE_MEASURES, END_KEYS, metric_mean
from phase7_reporting import acceptance, guardrail_table, validity_table
from run_phase3 import SCENARIOS
from run_phase7 import RESULTS as PREVIOUS
from run_phase8 import RESULTS as PHASE8
from run_phase9 import CONFIG, RESULTS as PHASE9, SELECTION, VARIANTS

MODE_TITLES = ("Known future inputs", "Deployment proxy")
ADAPTIVE = ("G0", "G1", "G2")
TARGET_RANGES = (*RANGES, "overall")
COMPARISONS = [(name, anchor) for name in ADAPTIVE for anchor in ("A0", "R3", "G0") if anchor != name]


def pooled_patients(rows, keys):
    """Pool disjoint subjects using range-specific denominators."""
    counts = {"n": rows.n, **{f"{name}_n": rows[f"{name}_n"] for name in RANGES}}
    fields = {"mae": "n", "threshold_accuracy": "n", "bias": "n"}
    fields.update({f"{name}_{stat}": f"{name}_n" for name in RANGES for stat in ("mae", "threshold_accuracy", "bias")})
    fields.update({f"{name}_recall": f"{name}_n" for name in ("low", "high")})
    table = rows[keys].assign(**counts)
    for field, count in fields.items():
        table[field] = rows[field].astype(float).fillna(0.) * counts[count]
    table = table.assign(**{f"{prefix}_{name}_count": rows[f"{prefix}_{name}_count"]
                           for prefix in ("missed", "false") for name in ("low", "high")})
    summed = table.groupby(keys, dropna=False).sum()
    for field, count in fields.items():
        summed[field] /= summed[count].where(summed[count].gt(0))
    for name in ("low", "high"):
        denominator = summed.n - summed[f"{name}_n"]
        summed[f"{name}_false_positive_rate"] = summed[f"false_{name}_count"] / denominator.where(denominator.gt(0))
    for stat in ("mae", "threshold_accuracy"):
        summed[f"balanced_{stat}"] = summed[[f"{name}_{stat}" for name in RANGES]].mean(axis=1, skipna=False)
    return summed.reset_index()


def patient_macro(rows, keys):
    metrics = [key for key in CURVE_MEASURES if key in rows]
    group = rows.groupby(keys, dropna=False)
    macro = group[metrics].mean().join(group.patient_id.nunique().rename("patients")).reset_index()
    for name in RANGES:
        support = rows[rows[f"{name}_n"].gt(0)].groupby(keys).patient_id.nunique().rename(f"{name}_patients")
        macro = macro.merge(support.reset_index(), on=keys, how="left", validate="one_to_one")
        macro[f"{name}_patients"] = macro[f"{name}_patients"].fillna(0).astype(int)
    for stat in ("mae", "threshold_accuracy"):
        macro[f"balanced_{stat}"] = macro[[f"{name}_{stat}" for name in RANGES]].mean(axis=1, skipna=False)
    return macro


def percent_table(table, columns):
    result = table[columns].copy()
    for key in columns:
        if any(text in key for text in ("accuracy", "recall", "false_positive_rate")):
            result[key] *= 100.
    return result.round(2).fillna("—").to_markdown(index=False)


def report_phase8(rows, config):
    keys = [*END_KEYS, "seed"]
    pooled = pooled_patients(rows, keys)
    macro = patient_macro(rows, keys)
    means = []
    for kind, table in (("Pooled windows", pooled), ("Equal-weight patients", macro)):
        measures = [key for key in CURVE_MEASURES if key in table]
        means.append(aggregate_across_seeds(table, END_KEYS, measures).assign(aggregation=kind))
    summary = pd.concat(means, ignore_index=True)
    summary.to_csv(PHASE8 / "out_of_fold_mean_sd.csv", index=False)
    pooled.to_csv(PHASE8 / "out_of_fold_pooled_by_seed.csv", index=False)
    macro.to_csv(PHASE8 / "out_of_fold_macro_by_seed.csv", index=False)
    runs = pd.read_csv(PHASE8 / "training_runs.csv")
    assignments = pd.read_csv(PHASE8 / "fold_assignments.csv")
    main = summary.query("scope=='endpoint'").copy()
    columns = ["aggregation", "horizon_min", "mae_mean", *(f"{key}_mean" for key in ACCURACY),
               "low_recall_mean", "high_recall_mean"]
    lines = [
        "# Phase 8 — patient-level cross-validation", "",
        f"Completed **{len(runs)} fresh fits** across {config['folds']} patient-disjoint folds and three seeds. "
        f"Each of {len(assignments)} development patients was scored out of fold once per seed, for "
        f"{int(runs.groupby('seed').heldout_windows.sum().iloc[0]):,} forecast windows per seed and mode. "
        "The six benchmark validation patients were reserved for Phase 9 and testing rows were excluded.", "",
        "The earlier [Phase 8 report](https://github.com/mariamabdelazim1/GlucoTwin_New/blob/0b603e7/services/prediction/research/phase_8_final_validation/PHASE_8_REPORT.md) "
        "was a frozen-model confirmation with leave-one-patient-out summaries. This run adds actual retraining for the R3 recipe. "
        "Each fit starts from a random GRU and nominal physiological output. Feature normalization and the calibrated trajectory-loss "
        "coefficient use the training fold. The fixed final epoch is selected without a monitor set. "
        "The exploratory dataset hash override is unchanged.", "",
    ]
    for scenario, title in zip(SCENARIOS, MODE_TITLES, strict=True):
        lines.extend([f"## {title}", "", "MAE in mg/dL. Accuracy and recall in percent.", "",
                      percent_table(main[main.scenario.eq(scenario)], columns), ""])
    lines.extend([
        "These are cold-start, out-of-fold results for the R3 training recipe. The deployed A0 checkpoint and "
        "the mature frozen R3 checkpoints were excluded from fold fitting and out-of-fold comparison. "
        "Phase 9 uses these independent predictions on development patients for rule selection.", "",
        "[Fold assignments](phase8/fold_assignments.csv) · [Training audit](phase8/training_runs.csv) · "
        "[Patient results](phase8/patient_by_seed.csv) · [Aggregates](phase8/out_of_fold_mean_sd.csv)", "",
    ])
    (ROOT / "PHASE_8_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def target_checks(endpoint, config):
    known = endpoint[endpoint.scenario.eq(SCENARIOS[0]) & endpoint.horizon_min.eq(60)].copy()
    flags = known[["experiment", "seed", *ACCURACY]].copy()
    for label, column in zip(TARGET_RANGES, ACCURACY, strict=True):
        flags[f"{label}_met"] = flags[column].ge(config["known_60m_targets"][label])
    flags["all_met"] = flags[[f"{label}_met" for label in TARGET_RANGES]].all(axis=1)
    return flags


def leave_one_patient_out(patients, *, comparisons=COMPARISONS):
    selected = patients.query("scope == 'endpoint' and horizon_min == 60")
    keys = [*END_KEYS, "seed"]
    rows = []
    for patient in sorted(selected.patient_id.unique()):
        remaining = selected[selected.patient_id.ne(patient)]
        for kind, table in (("pooled", pooled_patients(remaining, keys)), ("equal_patient", patient_macro(remaining, keys))):
            rows.append(table.assign(omitted_patient=patient, aggregation=kind))
    values = pd.concat(rows, ignore_index=True)
    metrics = ["mae", "balanced_mae", *ACCURACY, "low_recall", "high_recall"]
    grouped = [*END_KEYS, "omitted_patient", "aggregation"]
    paired = paired_changes(values, comparisons, metrics, grouped[1:])
    return (aggregate_across_seeds(values, grouped, metrics),
            aggregate_across_seeds(paired, [*grouped, "reference"], metrics))


def save_phase9(metrics, physiology, application, config):
    full = metrics[metrics.patient_id.eq("all")]
    reference = full[full.experiment.isin(["A0", "R3", "G0"])].replace({"experiment": {"G0": "P7"}})
    archive = pd.read_csv(PREVIOUS / "forecast_by_seed.csv").query("experiment in ['A0','R3','P7']")
    idx = [*END_KEYS, "seed"]
    cols = ["n", "mae", *ACCURACY, "low_recall", "high_recall", "low_false_positive_rate", "high_false_positive_rate"]
    pd.testing.assert_frame_equal(reference.set_index(idx).sort_index()[cols], archive.set_index(idx).sort_index()[cols],
                                  check_dtype=False, atol=1e-7, rtol=1e-6)
    patients = metrics[metrics.patient_id.ne("all")]
    macro = patient_macro(patients, [*END_KEYS, "seed"])
    macro_mean = aggregate_across_seeds(macro, END_KEYS, [*CURVE_MEASURES, "patients", *(f"{r}_patients" for r in RANGES)])
    paired = paired_changes(full, COMPARISONS, CURVE_MEASURES, END_KEYS[1:])
    paired_macro = paired_changes(macro, COMPARISONS, CURVE_MEASURES, END_KEYS[1:])
    paired_patients = paired_changes(patients, COMPARISONS, CURVE_MEASURES, [*END_KEYS[1:], "patient_id"])
    lopo, lopo_paired = leave_one_patient_out(patients)
    files = {
        "forecast_by_seed": full, "forecast_mean_sd": metric_mean(metrics, per_patient=False),
        "patient_by_seed": patients, "patient_mean_sd": metric_mean(metrics, per_patient=True),
        "equal_patient_by_seed": macro, "equal_patient_mean_sd": macro_mean,
        "paired_by_seed": paired,
        "paired_mean_sd": aggregate_across_seeds(paired, [*END_KEYS, "reference"], CURVE_MEASURES),
        "paired_equal_patient_mean_sd": aggregate_across_seeds(paired_macro, [*END_KEYS, "reference"], CURVE_MEASURES),
        "paired_patient_mean_sd": aggregate_across_seeds(
            paired_patients, [*END_KEYS, "reference", "patient_id"], CURVE_MEASURES,
        ),
        "leave_one_patient_out": lopo, "leave_one_patient_out_changes": lopo_paired,
        "acceptance_by_seed": acceptance(full, candidates=("R3", *ADAPTIVE)),
        "accuracy_targets_by_seed": target_checks(full[full.scope.eq("endpoint")], config),
        "physiological_validity_by_seed": physiology, "validation_application": application,
    }
    for name, table in files.items():
        table.to_csv(PHASE9 / f"{name}.csv", index=False)


def read(name):
    return pd.read_csv(PHASE9 / f"{name}.csv")


def validation_ranking(endpoint, macro, gates):
    counts = gates[gates.experiment.isin(ADAPTIVE)].groupby("experiment").agg(
        acceptance_passes=("accepted_with_recovery", "sum"),
        low_detection_passes=("low_detection_recovered", "sum"),
    )
    known = SCENARIOS[0]
    balanced = macro.query("scenario == @known and horizon_min == 60").set_index("experiment")
    mae = endpoint.query("scenario == @known and horizon_min == 60").set_index("experiment")
    return counts.assign(patient_balanced_accuracy=balanced.balanced_threshold_accuracy_mean,
                         pooled_balanced_mae=mae.balanced_mae_mean).sort_values(
        ["acceptance_passes", "low_detection_passes", "patient_balanced_accuracy", "pooled_balanced_mae"],
        ascending=[False, False, False, True],
    )


def report_phase9():
    config = read_json(CONFIG)
    lock = read_json(SELECTION)
    evidence = read_json(PHASE9 / "validation_provenance.json")
    endpoint = read("forecast_mean_sd").query("scope == 'endpoint'")
    macro = read("equal_patient_mean_sd").query("scope == 'endpoint'")
    gates = read("acceptance_by_seed")
    ranking = validation_ranking(endpoint, macro, gates)
    best = ranking.index[0]
    known = SCENARIOS[0]
    at60 = endpoint.query("scenario == @known and horizon_min == 60").set_index("experiment")
    values = 100. * at60.loc[best, [f"{key}_mean" for key in ACCURACY]]
    checks = read("accuracy_targets_by_seed").query("experiment in @ADAPTIVE")
    hits = checks.groupby("experiment")[[f"{key}_met" for key in TARGET_RANGES] + ["all_met"]].sum()
    app = read("validation_application").query("patient_id == 'all'").groupby("experiment")[
        ["applied_windows", "windows", "mean_strength"]
    ].mean()
    app["applied_pct"] = 100. * app.applied_windows / app.windows
    app["mean_strength_when_applied"] = app.mean_strength / (app.applied_windows / app.windows).where(app.applied_windows.gt(0))
    app.loc["G0", "mean_strength_when_applied"] = config["g0"]["strength"]
    at60_events = endpoint[endpoint.horizon_min.eq(60)].copy()
    at60_events.scenario = at60_events.scenario.map(dict(zip(SCENARIOS, MODE_TITLES, strict=True)))
    leave_out = read("leave_one_patient_out_changes").query("reference == 'G0' and aggregation == 'pooled'")
    patient = read("paired_patient_mean_sd").query("reference == 'G0' and scope == 'endpoint' and horizon_min == 60")
    rank_table = ranking.reset_index().assign(
        patient_balanced_accuracy_pct=lambda table: 100. * table.patient_balanced_accuracy,
    ).drop(columns="patient_balanced_accuracy")
    elig = ranking.loc[best, "acceptance_passes"] == 6
    comparison = []
    if best != "G0":
        delta = read("paired_mean_sd").query(
            "experiment == @best and reference == 'G0' and scope == 'endpoint' and horizon_min == 60"
        ).set_index("scenario")
        comparison = [
            f"{best} changed pooled 60-minute MAE versus G0 by {delta.loc[SCENARIOS[0], 'mae_mean']:+.2f} mg/dL "
            f"with known inputs and {delta.loc[SCENARIOS[1], 'mae_mean']:+.2f} mg/dL in deployment. "
            f"It applied a correction at {app.loc[best, 'applied_pct']:.1f}% of origins, versus "
            f"{app.loc['G0', 'applied_pct']:.1f}% for G0.", "",
        ]
    lines = [
        "# Phase 9 — adaptive personalization", "",
        f"**{best}** ranked first on validation. Its 60-minute known-input low, normal, high and overall accuracies were "
        + " / ".join(f"{x:.2f}%" for x in values) + ".", "",
        "The descriptive ranking prioritizes combined acceptance, low-detection passes, known-input equal-patient "
        "balanced accuracy, and then pooled balanced MAE. Both adaptive rules were locked before validation.", "",
        rank_table.round(3).to_markdown(index=False), "",
        "## Causal development selection", "",
        f"The screen used {lock['patients']} development patients and {lock['windows_per_seed_mode']:,} out-of-fold windows "
        f"per seed and mode from Phase 8. It compared {lock['configurations_screened']} rules against G0. Earlier predictions "
        "use the meal-origin basal rate, carbohydrate and bolus. An outcome counts only after its 120-minute CGM response "
        "is observed and only for a correction in the same direction.", "",
    ]
    g1, g2 = (lock["rules"][name] for name in ("G1", "G2"))
    lines.extend([
        f"- **G1** used {g1['days']} days of gate evidence, at least {g1['minimum_responses']} completed responses and "
        f"a gain above {g1['minimum_gain']:g} mg/dL. It passed {lock['screen_passes']['G1']}/6 development checks.",
        f"- **G2** used {g2['days']} days, at least {g2['minimum_responses']} responses, a "
        f"{g2['gain_scale']:g} mg/dL gain scale and a {g2['strength_cap']:g} strength cap. "
        f"It passed {lock['screen_passes']['G2']}/6 development checks.", "",
        "The screen used fresh out-of-fold R3-recipe models. Validation used the mature frozen R3 checkpoints. "
        "The G0-relative development checks and the A0/A1-relative acceptance gates evaluate different comparisons.", "",
        "## Matched forecasts", "",
        f"Validation used six patients and {evidence['validation']['window_count']:,} identical windows with the existing exploratory "
        "dataset hash override. Testing rows were excluded. G0 reproduces Phase 7. A0 is frozen. All other variants use "
        "seeds 42, 123 and 2026. Accuracy and recall are percent. MAE is mg/dL. The strict error cutoffs remain "
        "22 mg/dL for low and normal glucose and 30 mg/dL for high glucose. Delta columns show low / normal / high / overall "
        "accuracy, then low / high recall.", "",
    ])
    macro_columns = ["experiment", "horizon_min", "mae_mean", "balanced_mae_mean",
                     *(f"{k}_mean" for k in ACCURACY), "low_recall_mean", "high_recall_mean"]
    for scenario, title in zip(SCENARIOS, MODE_TITLES, strict=True):
        for minutes in HORIZON_INDEX:
            table = endpoint[endpoint.scenario.eq(scenario) & endpoint.horizon_min.eq(minutes)].set_index("experiment")
            lines.extend([f"### {title} at {minutes} minutes", "", comparison_table(table, VARIANTS, references=("A0", "G0")), ""])
        lines.extend([f"### {title} with equal patient weights", "",
                      "Each patient's metric has equal weight within its supported range. Balanced metrics give equal "
                      "weight to the resulting range estimates.", "",
                      percent_table(macro[macro.scenario.eq(scenario)], macro_columns), ""])
    lines.extend([
        "## Patient sensitivity", "",
        "The leave-one-patient-out sensitivity holds forecasts fixed and omits one patient from aggregation at a time. "
        "The separate Phase 8 analysis retrains by fold.", "",
    ])
    for scenario, title in zip(SCENARIOS, MODE_TITLES, strict=True):
        sub = patient[patient.scenario.eq(scenario)].copy()
        sub[[f"{x}_mean" for x in ACCURACY]] *= 100.
        columns = ["experiment", "patient_id", "mae_mean", *(f"{x}_mean" for x in ACCURACY)]
        ranges = leave_out[leave_out.scenario.eq(scenario)].groupby("experiment").agg(
            low_min=("low_threshold_accuracy_mean", "min"), low_max=("low_threshold_accuracy_mean", "max"),
            high_min=("high_threshold_accuracy_mean", "min"), high_max=("high_threshold_accuracy_mean", "max"),
        ).mul(100).round(2)
        lines.extend([f"### {title} at 60 minutes versus G0", "",
                      "Patient-specific MAE deltas and accuracy deltas in percentage points.", "",
                      sub[columns].round(2).fillna("—").to_markdown(index=False), "",
                      "Range of pooled accuracy deltas after omitting one patient (percentage points).", "",
                      ranges.to_markdown(), ""])
    lines.extend([
        "## Targets, acceptance and physiological validity", "",
        "Known-input 60-minute research targets are at least 65% low, 77% normal, 55% high and 75% overall. "
        "Target counts refer to the three seeds.", "", hits.to_markdown(), "",
        guardrail_table(gates), "",
        "Original A0/A1 acceptance and the separate A0-relative low-detection check are retained. "
        "The per-seed acceptance file includes false alarms, misses and individual failed gates.", "",
        "Sixty-minute event recall in percent and mean false-alarm counts per seed.", "",
        percent_table(at60_events, ["scenario", "experiment", "low_recall_mean", "high_recall_mean",
                                    "false_low_count_mean", "false_high_count_mean"]), "",
        "Mean correction use and mean strength conditional on applying a correction.", "",
        app[["applied_pct", "mean_strength_when_applied"]].round(4).to_markdown(), "",
        validity_table(read("physiological_validity_by_seed")), "",
        "Negative endogenous glucose production counts matched R3 in every window, seed and mode. "
        "Gastric timing changes keep the insulin-response states that control endogenous production fixed.", "",
        "## Recommendation", "",
        *comparison,
        (f"Retain {best} as a research candidate and replicate the locked rule on independent patients with the same guards."
         if elig else f"Keep A0 in production and use {best} as the leading research comparison. Test whether completed-meal "
         "evidence predicts improved low-glucose accuracy in an independent patient cohort before increasing correction strength."), "",
        "[Phase 8 retraining](PHASE_8_REPORT.md) · [Phase 9 protocol](phase9_protocol.md) · [Locked rules](phase9/locked_selection.json) · "
        "[Development screen](phase9/development_screen.csv) · [Forecast metrics](phase9/forecast_mean_sd.csv) · "
        "[Patient metrics](phase9/patient_mean_sd.csv) · [Equal-weight patient results](phase9/equal_patient_mean_sd.csv) · "
        "[Patient omission sensitivity](phase9/leave_one_patient_out_changes.csv) · [Guardrails](phase9/acceptance_by_seed.csv) · "
        "[Physiological validity](phase9/physiological_validity_by_seed.csv)", "",
    ])
    (ROOT / "PHASE_9_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
