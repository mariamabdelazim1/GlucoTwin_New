"""Render the Phase 29 report from the verified seed-123 tables."""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "phase29"
REPORT = ROOT / "PHASE_29_FINAL_A0_VS_R6_REPORT.md"
BOLUS_ARMS = ("Actual", "A0_recorded", "A0_optimized", "R6-123_recorded", "R6-123_optimized")
BOLUS_LABELS = ("Actual dataset", "A0 recorded", "A0 optimized", "R6 recorded", "R6 optimized")
BOLUS_METRICS = (
    ("Time in range 70–180 (%)", "time_in_range_pct"),
    ("Below 70 (%)", "below_70_pct"),
    ("Below 54 (%)", "below_54_pct"),
    ("Above 180 (%)", "above_180_pct"),
    ("Above 250 (%)", "above_250_pct"),
    ("Mean glucose (mg/dL)", "mean_glucose_mg_dl"),
    ("Daily glucose SD (mg/dL)", "glucose_sd_mg_dl"),
    ("Daily bolus (U)", "total_bolus_u"),
    ("Trajectory MAE (mg/dL)", "trajectory_mae_mg_dl"),
    ("Trajectory RMSE (mg/dL)", "trajectory_rmse_mg_dl"),
    ("Trajectory bias (mg/dL)", "trajectory_bias_mg_dl"),
    ("Negative EGP (%)", "negative_egp_pct"),
    ("Matched episodes", "episodes"),
)
ACCURACIES = ("low_threshold_accuracy", "normal_threshold_accuracy", "high_threshold_accuracy", "threshold_accuracy")
FIGURES = (
    ("rolling_adolescent008", "Rolling 60-minute forecasts, adolescent#008"),
    ("forecast_mae_horizons", "Endpoint MAE by horizon"),
    ("forecast_accuracy_ranges", "Threshold accuracy by glucose range"),
    ("bolus_patient_day", "Recorded and optimized bolus patient-day"),
    ("bolus_outcomes", "Bolus optimizer outcomes"),
)


def read_csv(name):
    with (RESULTS / name).open(newline="") as file:
        return list(csv.DictReader(file))


def read_json(name):
    return json.loads((RESULTS / name).read_text())


def table(headers, rows):
    return "\n".join(
        "| " + " | ".join(map(str, row)) + " |"
        for row in (headers, ["---"] * len(headers), *rows)
    )


def number(row, key, decimals=3):
    return f"{float(row[key]):,.{decimals}f}" if row[key] else "—"


def change(row, key, factor=1, decimals=3):
    return f"{factor * float(row[key]):+,.{decimals}f}"


def accuracy(row, model, key):
    return f"{100 * float(row[f'{model}_{key}']):.2f}"


def by_horizon(rows, minutes):
    return next(row for row in rows if int(row["horizon_min"]) == minutes)


def report_sections():
    lock = read_json("selection_lock.json")
    audit = read_json("forecast_audit.json")
    rolling = read_json("rolling_audit.json")
    bolus_audit = read_json("bolus_audit.json")
    forecast = read_csv("forecast_endpoint_comparison.csv")
    original = [row for row in read_csv("original_12882_short_comparison.csv")
                if row["patient_id"] == "all" and row["scope"] == "endpoint"]
    t, = read_csv("forecast_trajectory_comparison.csv")
    at60 = by_horizon(forecast, 60)
    at360 = by_horizon(forecast, 360)
    bolus = {row["arm"]: row for row in read_csv("bolus_comparison.csv")}
    rec, opt = bolus["R6-123_recorded"], bolus["R6-123_optimized"]
    a0opt = bolus["A0_optimized"]
    selected = lock["validation_only_selection"]
    validation = table(
        ("Forecast mode", "R6 score", "R6 rank", "A0 60-min MAE", "R6 60-min MAE", "Eligible"),
        [
            (mode, f"{s['composite_score']:.3f}", s["validation_rank_among_r6_seeds"],
             f"{s['metrics_at_60']['A0']['mae']:.3f}", f"{s['metrics_at_60']['P24-R6']['mae']:.3f}", "Yes")
            for mode, s in zip(("Deployment proxy", "Known inputs"), selected, strict=True)
        ],
    )
    yield "Decision and checkpoint selection", f"""On the common Padova testing cohort, **R6 seed 123 reduces 60-minute MAE from {number(at60, 'A0_mae')} to {number(at60, 'R6_mae')} mg/dL** ({number(at60, 'mae_improvement_pct', 2)}%). Low, normal, high and overall threshold accuracy rise by {change(at60, 'low_threshold_accuracy_change_pp', decimals=2)}, {change(at60, 'normal_threshold_accuracy_change_pp', decimals=2)}, {change(at60, 'high_threshold_accuracy_change_pp', decimals=2)} and {change(at60, 'threshold_accuracy_change_pp', decimals=2)} percentage points (pp). Recall improves and false alarms increase. At six hours, MAE is {number(at360, 'R6_mae')} mg/dL and high accuracy is {accuracy(at360, 'R6', 'high_threshold_accuracy')}%.

R6 is the stronger of these two research forecasts through 90 minutes on this cohort. Long-range results are mixed and the original Phase 27 broader recommendation remains S3 under its precommitted criteria. For bolus optimization, the R6 optimized arm has higher time in range ({number(opt, 'time_in_range_pct')}% vs {number(a0opt, 'time_in_range_pct')}%) and more severe-low exposure ({number(opt, 'below_54_pct')}% vs {number(a0opt, 'below_54_pct')}%) than A0 optimized. Keep the dosing result exploratory.

Seed 123 ranked first among R6 checkpoints and met the Phase 27 validation eligibility criteria in both modes on **10,881 windows**. Phase 27 gives 30/60/120 minutes weights of 20/60/20%. Each horizon score combines balanced threshold accuracy (65%), overall threshold accuracy (20%) and mean low/high detection F1 (15%). The selection and checkpoint digests were locked in commit `{audit['selection_commit'][:12]}` before assembling the Phase 29 testing comparison. A0 is deterministic, with seed 123 used as the comparison key only.

{validation}

At 60 minutes in deployment validation, R6 versus A0 gained 14.90 pp low, 2.47 pp normal, 8.38 pp high and 3.24 pp overall accuracy. All four gains retained their sign on testing. The high-range gain was largest on testing. Archived seed-123 testing passed the original acceptance and low-detection recovery checks in both modes. This paired comparison leaves Phase 27’s all-checkpoint decision intact."""
    yield "Original A0 and the active R6 pipeline", """**A0** is a GRU–Hovorka hybrid. The encoder receives 24 hours of five-minute history. It compresses the 288 completed rows into 96 fifteen-minute tokens, with glucose and basal averaged and the legacy bolus and carbohydrate channels summed and divided by three. It appends the current boundary token and normalizes four channels using the frozen checkpoint statistics. A two-layer 64-unit GRU with 0.1 dropout concatenates the last and mean hidden states. A 64-unit SiLU head estimates seven bounded log-space physiological parameters: si1, si2, si3, tmax_i, tmax_g, egp0 and f01. The 70 kg, ten-state Hovorka model uses RK4 with five one-minute substeps per five-minute interval. Six hours of replay repeatedly aligns Q1 to observed glucose before the forecast. The forecast holds the estimated parameters fixed within each simulation.

A0 checkpoint metadata records a 15-epoch fine-tune at 0.00025, batch size 2,048 and 2× high-target weighting. The exact original fine-tune source is unavailable. Phase 21 reconstructed the objective using normalized squared and Smooth L1 error, the existing high weight, a log-parameter prior and AdamW.

| Active component | Verified effect in R6 seed 123 |
| --- | --- |
| **F5 encoder** | Initializes from A0, appends four causal channels (bolus and basal IOB at 55 minutes, COB at 40 and 80 minutes), and zero-initializes the new input connections. Additional feature normalization is development-only. The saved F5 checkpoint used five epochs, 90 updates and a 0.5 penalty on mean squared excess of X3 above 1, the negative-EGP region. |
| **G2 and C4 absorption** | The historical G2 rule adapts tmax_g from completed meals (14 days, minimum four, gain scale 0.25, cap 0.5). C4 adds a 28-day meal-size-matched estimate with 0.5 blend. The frozen pipeline transfers the C4-to-A0 tmax_g ratio to F5 within its original 10–180-minute bounds. |
| **S3 state estimation** | Damped EKF adjusts Q2 and gut D1/D2 during historical replay, with Q1 alignment preserved. The locked rule uses a 15-minute correction cadence, scaled initial/process SD 0.35/0.05, 10 mg/dL observation SD and a 25% relative adjustment cap. |
| **R4 and P15-G5 readout** | Uses a seven-day completed A0+G2 residual ledger, matched on origin trend, with 0.5 mg/dL/min trend threshold and ±8 mg/dL cap. The frozen G5 low and trend gates moderate the residual. |
| **Phase 24 R6 readout** | Adds a bounded velocity correction attenuated by reversal, unstable direction, predicted stabilization and low-glucose risk. Locked strength is 0.5, with an envelope peaking at 30 minutes and reaching zero at 120 minutes. G5 and R6 affect the forecast readout without updating physiological compartments. |

All results use the locked checkpoint identities and no model is retrained. See [implementation audit](phase29/architecture_audit.json) for the full rules and checkpoint digests."""
    mae = table(
        ("Horizon (min)", "A0 MAE", "R6 MAE", "Reduction (mg/dL)", "Improvement (%)"),
        [(row["horizon_min"], number(row, "A0_mae"), number(row, "R6_mae"),
          change(row, "mae_reduction"), change(row, "mae_improvement_pct", decimals=2)) for row in forecast],
    )
    yield "Deployment-proxy forecast error", f"""Each model uses preceding observed history and the same Phase 27 origin-known inputs. Basal is held at the forecast-origin rate. No new meals or boluses after the origin and no future CGM enter the predictor. The GRU runs at the forecast origin. Both models use **12,870 common six-hour-eligible windows** across six testing patients (2,145 each). The last two origins for each patient lack complete 360-minute targets. No windows were excluded for numerical reasons. R6 inherits exact Phase 27 outputs through 120 minutes. From 125 through 360 minutes, it follows its own physiological simulation with no extrapolation of G5 or R6 offsets. The handoff may retain the bounded G5 seam at 120 minutes.

{mae}

The original **12,882-window** cohort gives these short-horizon A0/R6 MAEs in mg/dL: {', '.join(f"{r['horizon_min']} min {number(r, 'A0_mae')}/{number(r, 'R6_mae')}" for r in original)}. All five match the archived individual seed-123 endpoint table to rounding precision. All archived compatible 30/60/120-minute metrics, two-hour trajectory metrics and six-hour seed-123 metrics were also reproduced, pooled and per patient."""
    acc = table(
        ("Horizon (min)", "Low A0 → R6", "Normal A0 → R6", "High A0 → R6", "Overall A0 → R6"),
        [(row["horizon_min"], *(f"{accuracy(row, 'A0', k)} → {accuracy(row, 'R6', k)}" for k in ACCURACIES))
         for row in forecast],
    )
    detection = (
        ("Trajectory MAE (mg/dL)", "mae", 1, 3),
        ("Trajectory RMSE (mg/dL)", "rmse", 1, 3),
        ("Trajectory signed bias (mg/dL)", "bias", 1, 3),
        ("Low recall (%)", "low_recall", 100, 2),
        ("High recall (%)", "high_recall", 100, 2),
        ("False low / high counts", "false", 1, 0),
        ("Missed low / high counts", "missed", 1, 0),
    )
    trajectory = table(
        ("Full six-hour trajectory metric", "A0", "R6"),
        [(label, *(f"{float(t[f'{model}_{key}']) * scale:,.{digits}f}" if key not in ("false", "missed")
                   else " / ".join(number(t, f"{model}_{key}_{r}_count", 0) for r in ("low", "high"))
                   for model in ("A0", "R6"))) for label, key, scale, digits in detection],
    )
    yield "Accuracy and alert trade-offs", f"""Percent threshold accuracy, by range of the actual glucose, on the common 12,870 windows.

{acc}

{trajectory}

The trajectory covers 926,640 overlapping forecast points. MAE falls by {number(t, 'mae_reduction')} mg/dL ({number(t, 'mae_improvement_pct', 2)}%) while RMSE rises by {abs(float(t['rmse_reduction'])):.3f} mg/dL. Both models underpredict on average. At 60 minutes R6 raises low/high recall by {change(at60, 'low_recall_change_pp', decimals=2)}/{change(at60, 'high_recall_change_pp', decimals=2)} pp with {change(at60, 'false_low_count_change', decimals=0)}/{change(at60, 'false_high_count_change', decimals=0)} false-low/high counts and {change(at60, 'missed_low_count_change', decimals=0)}/{change(at60, 'missed_high_count_change', decimals=0)} missed-low/high counts versus A0. The risk of false alarms prevents a strict no-worsening conclusion.

Both models deteriorate after 120 minutes, particularly for high glucose. Held basal and the lack of subsequent meals and boluses make this a difficult deployment proxy. The 360-minute R6 high-range accuracy is lower than A0’s despite slightly lower pooled MAE."""
    by_patient = read_csv("forecast_comparison_by_patient.csv")
    patients = list(audit["six_hour_per_patient"])
    patient_table = []
    for pid in patients:
        rows = [row for row in by_patient if row["patient_id"] == pid]
        vals = [by_horizon([r for r in rows if r["scope"] == "endpoint"], h) for h in (60, 360)]
        vals += [next(r for r in rows if r["scope"] == "trajectory")]
        patient_table.append((pid, *(f"{number(r, 'A0_mae')} → {number(r, 'R6_mae')}" for r in vals)))
    yield "Patient results and numerical checks", f"""MAE in mg/dL. The [per-patient forecast CSV](phase29/forecast_comparison_by_patient.csv) provides all endpoints, threshold accuracy and detection metrics for each patient.

{table(('Patient', '60-minute A0 → R6', '360-minute A0 → R6', 'Trajectory A0 → R6'), patient_table)}

No forecast had a non-finite or nonpositive glucose value or invalid state on the common evaluation windows. At 360 minutes, the cumulative negative-EGP boundary frequency is 2.834% for A0 and 1.473% for R6. [Forecast numerical checks](phase29/forecast_numerical_stability.csv)

On **adolescent#008, January 2–5**, the rolling 60-minute plot uses {rolling['predictions']} matched five-minute targets with deployment-proxy inputs. MAE is {rolling['A0_mae']:.3f} mg/dL for A0 and {rolling['R6_mae']:.3f} mg/dL for R6. The first scorable target is Jan 2 at 01:00 because the first origin needs 24 hours of history. The figure uses five-minute ledger origins. The archived test cohort uses 120-minute origins."""
    bolus_table = table(
        ("Metric", *BOLUS_LABELS),
        [(label, *(number(bolus[arm], field, 0 if field == "episodes" else 3) for arm in BOLUS_ARMS))
         for label, field in BOLUS_METRICS],
    )
    yield "Bolus outcomes on the Phase 28.1 cohort", f"""Identical **3,949 patient-days across 23 development and validation patients**, weighted equally by patient. All four simulations retain their model-specific initialization, 11 refreshes and observed initial CGM. Each arm then advances using only its own simulated glucose and delivered doses. Recorded CGM defines the common actual column. The 22 missing terminal CGM values are masked in all aligned outcome comparisons, leaving {bolus_audit['observation_targets']:,} matched outcome points. All episodes are retained.

{bolus_table}

The unchanged optimizer searches 41 doses from 0 to 20 U at 0.5 U spacing, with zero insulin penalty, 240-minute simulation horizon, recorded meal schedule, origin-held basal, original glucose penalties, 54 mg/dL hard-minimum rejection, smallest-dose tie rule and zero dose when none are feasible. A0 and R6 each choose and simulate their own doses. For R6, the F5+C4+S3 physical model generates both outcome arms. G5/R6 change the optimized **candidate readout through 120 minutes**. Minutes 125–240 use the same physical rollout. No historical ledger is updated using a hypothetical dose outcome.

The recalculated metrics match every archived episode for the five selected arms. The historical A0 optimized TIR of 93.786% used all simulated boundaries. The observed-CGM-aligned mask gives 93.785%, as in Phase 28.1."""
    delta = read_csv("bolus_changes.csv")
    selected_delta = [r for r in delta if r["comparison"] != "recorded_minus_actual"]
    delta_fields = ("time_in_range_pct", "below_70_pct", "below_54_pct", "above_180_pct", "above_250_pct")
    delta_table = table(
        ("Comparison (pp)", "TIR", "Below 70", "Below 54", "Above 180", "Above 250"),
        [(r["model"] + (" optimized vs recorded" if r["comparison"] == "optimized_minus_recorded" else " optimized vs actual"),
          *(change(r, k) for k in delta_fields)) for r in selected_delta],
    )
    numerical = read_csv("bolus_numerical_diagnostics.csv")
    rejection = table(
        ("Optimized arm", "Decisions", "Numerical candidate rejects", "Hard-minimum rejects", "No feasible"),
        [(r["arm"], *(number(r, k, 0) for k in ("evaluations", "numerical_rejections", "hard_min_rejections", "no_feasible")))
         for r in numerical if r["arm"].endswith("_optimized")],
    )
    yield "Optimizer change, fidelity and safety limitations", f"""{delta_table}

Under recorded doses, R6 has lower trajectory MAE ({number(rec, 'trajectory_mae_mg_dl')} vs {number(bolus['A0_recorded'], 'trajectory_mae_mg_dl')} mg/dL), lower RMSE and less underprediction than A0. Within its own model, A0 predicts a larger TIR gain and larger reduction below 54 mg/dL. R6 optimized predicts the best absolute TIR, with worse severe-low exposure than A0 optimized and {float(opt['total_bolus_u']) - float(a0opt['total_bolus_u']):.3f} U more bolus per day. Differences versus actual CGM include simulation fidelity and dose effects together.

{rejection}

All 3,949 episodes completed in every arm, with zero numerical outcome failures and zero S3 fallbacks. Candidate rejections follow the original policy. The models score candidate doses and simulate the consequences using their own physiology. Recorded-dose fidelity is observable against actual CGM. Optimized-dose glucose has no recorded counterfactual. These results do not establish clinical benefit or dosing safety. [Per-patient bolus results](phase29/bolus_metrics_by_patient.csv) · [Episode-level results](phase29/bolus_metrics_by_episode.csv) · [Numerical diagnostics](phase29/bolus_numerical_diagnostics.csv)"""
    yield "Metric definitions and reproducibility", f"""- **MAE, RMSE and bias:** mean absolute error, square root of mean squared error and mean prediction minus observed CGM. Endpoint metrics use the specified forecast step only. Trajectory metrics pool all five-minute steps. MAE reduction is A0 minus R6, and percentage improvement divides that reduction by A0 MAE.
- **Threshold accuracy:** percentage of absolute errors strictly below 22 mg/dL for actual low (<70) and normal (70–180), or 30 mg/dL for high (>180). Overall accuracy pools these criteria. Balanced accuracy in the validation score weights the three ranges equally.
- **Detection:** recall is the fraction of actual low/high points classified into the same range. Precision is the fraction of predicted low/high points confirmed by the target. F1 is the harmonic mean of precision and recall. False alarms count predicted low/high with an actual value outside that class. Misses count actual low/high with a prediction outside that class. Counts are per forecast point, and overlapping windows are dependent.
- **Bolus metrics:** time in range and outside thresholds are fractions of aligned five-minute samples. Below 54 and above 250 are subsets of below 70 and above 180. Mean and population SD summarize each day's glucose, and daily bolus sums all deliveries in that episode. Episode metrics are averaged within each patient before equal-patient averaging. Simulated MAE, RMSE and bias are relative to the matched actual CGM, including for the unobserved optimized-dose counterfactual.
- **Negative EGP:** fraction of simulated boundaries with X3 >1, where the Hovorka EGP term changes sign. The forecast statistic covers boundaries up to each horizon. Bolus statistics use the committed physical outcome steps.

The original Padova testing patients were evaluated in earlier phases. This is an exploratory retest on virtual subjects with prior model and dataset exposure. A0 has earlier development training exposure. Only `model_ready_5min.parquet` was used. Its SHA-256 is `{audit['dataset_sha256']}`, versus expected A0 data digest `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`. The existing research-only hash override applies and production integrity checks remain unchanged.

Run `python run_phase29.py`, `python phase29_architecture.py`, `python plot_phase29.py`, `python report_phase29.py` and `python phase29_pdf.py` from this directory with the existing research dependencies and ReportLab for the PDF. The evaluation verifies the committed selection, checkpoints, dataset and archived metrics. Phase 28.1 local trajectory caches are reused if present. Missing selected arms regenerate using the original simulator. The raw trajectory caches and checkpoints remain local."""


def main():
    lines = ["# Phase 29 — Final A0 vs R6 seed 123 evaluation",
             "*Frozen research models · Padova · deployment-proxy forecasts and offline bolus simulation*"]
    for heading, body in report_sections():
        lines.extend((f"## {heading}", body))
    lines.append("## Presentation figures\n\n" + "\n".join(
        f"- {label} — [PNG](phase29/figures/{stem}.png) · [PDF](phase29/figures/{stem}.pdf)"
        for stem, label in FIGURES
    ))
    REPORT.write_text("\n\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
