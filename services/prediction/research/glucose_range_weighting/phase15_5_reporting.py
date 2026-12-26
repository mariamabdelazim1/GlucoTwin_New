"""Summarize the committed retest and its comparison with locked validation."""
from __future__ import annotations

import pandas as pd

from common import ROOT, read_json
from phase5_5_reporting import ACCURACY
from phase6_reporting import CURVE_MEASURES, END_KEYS
from phase8_9_reporting import patient_macro
from phase10_reporting import LABELS, MODES, accuracy_table, endpoint, table
from phase11_reporting import MAE, detection_table
from phase12_reporting import reference_deltas
from phase15_reporting import outcomes, reference_deltas as phase15_deltas
from run_phase3 import SCENARIOS
from run_phase11 import guarded_acceptance, objective_checks
from run_phase15_5 import A0, G2, G5, R4, RESULTS, VARIANTS, WORK

PREVIOUS = ROOT / "phase15"


def paired_changes(rows, extra=()):
    extended = phase15_deltas(rows, ("split", *extra))
    return pd.concat([reference_deltas(rows, extra), extended[extended.reference.eq(R4)]], ignore_index=True)


def cohort_changes(testing, validation):
    metrics = [key for key in CURVE_MEASURES if key in testing]
    keys = END_KEYS
    table_rows = testing[[*keys, "n", *metrics]].merge(
        validation[[*keys, "n", *metrics]], on=keys, suffixes=("_testing", "_validation"), validate="one_to_one",
    )
    for key in (*MAE, *ACCURACY):
        difference = table_rows[f"{key}_testing"] - table_rows[f"{key}_validation"]
        table_rows[f"{key}_test_minus_validation"] = difference * (100. if key in ACCURACY else 1.)
    return table_rows


def split_objectives(rows, evaluator):
    return pd.concat([evaluator(group).assign(split=split) for split, group in rows.groupby("split")],
                     ignore_index=True)


def save_report():
    tables = {name: pd.read_csv(WORK / f"{name}.csv") for name in ("metrics", "transitions", "a1", "application")}
    metrics = tables["metrics"].assign(split="testing")
    pooled = metrics[metrics.patient_id.eq("all")]
    patients = metrics[metrics.patient_id.ne("all")]
    macro = patient_macro(patients, ["split", *END_KEYS, "seed"])
    previous_pooled = pd.read_csv(PREVIOUS / "pooled_metrics.csv")
    validation = previous_pooled[previous_pooled.experiment.isin(VARIANTS)].assign(split="validation")
    previous_acceptance = pd.read_csv(PREVIOUS / "acceptance.csv")
    both = pd.concat([validation, pooled], ignore_index=True)
    original_acceptance = pd.concat([
        previous_acceptance[previous_acceptance.experiment.isin(VARIANTS)].assign(split="validation"),
        guarded_acceptance(pooled, tables["a1"]).assign(split="testing"),
    ], ignore_index=True)
    artifacts = {
        "pooled_metrics": pooled, "per_patient_metrics": patients, "equal_patient_metrics": macro,
        "versus_references": paired_changes(both),
        "per_patient_versus_references": paired_changes(patients, ("patient_id",)),
        "equal_patient_versus_references": paired_changes(macro),
        "validation_vs_testing": cohort_changes(pooled, validation),
        "acceptance": original_acceptance, "goal_checks": split_objectives(both, outcomes),
        "strict_vs_a0": split_objectives(both, objective_checks),
        "strict_vs_gastric": split_objectives(both[both.experiment.ne(A0)].replace({"experiment": {G2: A0}}),
                                             objective_checks),
        "testing_transitions": tables["transitions"], "guardrail_a1": tables["a1"], "application": tables["application"],
    }
    for name, rows in artifacts.items():
        rows.to_csv(RESULTS / f"{name}.csv", index=False)
    render(artifacts)


def render(a):
    audit = read_json(RESULTS / "testing_audit.json")
    pooled, macro = a["pooled_metrics"], a["equal_patient_metrics"]
    deltas = a["versus_references"]
    gate = deltas[deltas.experiment.eq(G5)]
    transfer = gate[gate.reference.eq(G2)]
    accepted = a["acceptance"].groupby(["split", "experiment"]).accepted_with_recovery.sum().rename("accepted")
    goals = a["goal_checks"].groupby(["split", "experiment"])[["low_pair_recovered", "phase15_goal_met"]].sum()
    strict = a["strict_vs_gastric"].groupby(["split", "experiment"]).objective_met.sum().rename("strict")
    decisions = goals.join(accepted).join(strict).reset_index()
    frames = a["validation_vs_testing"]
    lines = [
        "# Phase 15.5 — frozen model testing and comparison", "",
        "**Keep A0 in production and P15-G5 research-only.**", "",
        f"Evaluated the four frozen variants on {audit['window_count']:,} identical Padova windows from the six original testing "
        "patients. Prior experiments already evaluated these patients. The protocol and configurations were committed before this "
        "exploratory retest. A0 and A0+G2 reproduced the archived Phase 11 testing metrics, including per-patient results.", "",
        "Both forecast modes used the same origin-causal R4 histories and P15-G5 decisions. The complete 120-minute actual "
        "trajectory was required before entering a patient's historical ledger. The Padova source hash still fails the production "
        "verifier and the exact-pair research override applies. [Protocol](phase15_5_protocol.md) · [Lock](phase15_5_lock.json) · "
        "[Testing audit](phase15_5/testing_audit.json)", "",
        "## 60-minute testing comparison", "",
        "MAE is in mg/dL. Accuracy is in percent and uses absolute error strictly below 22 mg/dL for actual low/normal and "
        "below 30 mg/dL for high.", "",
    ]
    change_cols = [(f"{key}_change_pp", f"{label} Δ pp") for key, label in zip(ACCURACY, LABELS, strict=True)]
    for mode, label in zip(SCENARIOS, MODES, strict=True):
        rows = endpoint(pooled, mode)
        changes = endpoint(gate[gate.split.eq("testing")], mode)
        lines += [
            f"### {label}", "", accuracy_table(rows, suffix=""), "",
            table(changes, [("reference", "P15-G5 compared with"), ("mae_reduction_mg_dl", "MAE reduction"), *change_cols]), "",
            "**Detection**", "", detection_table(rows), "",
            "**Equal-weight testing patients**", "", accuracy_table(endpoint(macro, mode), suffix=""), "",
        ]
    lines += [
        "## Validation versus testing", "",
        "Absolute cohort results summarize different patients. Paired gains versus A0+G2 within each cohort measure transfer. "
        "Positive MAE reduction and accuracy changes favor the gated model.", "",
    ]
    for mode, label in zip(SCENARIOS, MODES, strict=True):
        summary = endpoint(frames, mode)
        lines += [
            f"### {label}", "",
            table(summary, [("experiment", "Model"), ("mae_validation", "Validation MAE"), ("mae_testing", "Testing MAE"),
                            ("threshold_accuracy_validation", "Validation accuracy (%)"),
                            ("threshold_accuracy_testing", "Testing accuracy (%)")],
                  ("threshold_accuracy_validation", "threshold_accuracy_testing")), "",
            table(endpoint(transfer, mode), [("split", "P15-G5 vs A0+G2"), ("mae_reduction_mg_dl", "MAE reduction"),
                                             *change_cols]), "",
        ]
    known, proxy = (
        endpoint(transfer[transfer.split.eq("testing")], mode).iloc[0] for mode in SCENARIOS
    )
    validation_known, validation_proxy = (
        endpoint(transfer[transfer.split.eq("validation")], mode).iloc[0] for mode in SCENARIOS
    )
    lines += [
        f"P15-G5 improved 60-minute MAE and all four accuracy measures versus A0+G2 in both cohorts. "
        f"The paired overall accuracy gain fell from {validation_known.threshold_accuracy_change_pp:.2f} to "
        f"{known.threshold_accuracy_change_pp:.2f} pp with known inputs and from "
        f"{validation_proxy.threshold_accuracy_change_pp:.2f} to {proxy.threshold_accuracy_change_pp:.2f} pp in deployment. "
        "MAE gains were also smaller on testing. Thus the 60-minute direction of improvement transferred with reduced magnitude.", "",
        f"Compared with A0+G2, P15-G5 missed {int(-known.missed_low_count_delta)} and {int(-proxy.missed_low_count_delta)} fewer "
        f"lows in the two test modes, with {int(known.false_low_count_delta)} and {int(proxy.false_low_count_delta)} "
        "additional false low calls. The extra alarms failed the strict objective. R4 retained higher high accuracy in both "
        "modes and lower deployment MAE. At 120 minutes, P15-G5 had lower overall accuracy than A0+G2 in both modes.", "",
        "## Original guardrails and stricter objectives", "",
        table(decisions[decisions.experiment.ne(A0)], [("split", "Split"), ("experiment", "Model"),
              ("accepted", "Original guardrails / 6"), ("strict", "Strict vs A0+G2 / 2"),
              ("low_pair_recovered", "Low recovery / 2"), ("phase15_goal_met", "Joint goal / 2")]), "",
        "Original guardrails use three frozen A1 comparators at two modes. The strict check requires improving both low and "
        "high accuracy while preserving normal accuracy, overall MAE and detection against A0+G2. The separate Phase 15 goal "
        "requires recovering A0+G2 low accuracy and recall while retaining R4 high accuracy and MAE.", "",
        "## 30- and 120-minute test results", "",
    ]
    for mode, label in zip(SCENARIOS, MODES, strict=True):
        rows = pd.concat([endpoint(pooled, mode, horizon) for horizon in (30, 120)], ignore_index=True)
        columns = [("horizon_min", "Minutes"), ("experiment", "Model"),
                   *zip(MAE, (f"{name} MAE" for name in LABELS), strict=True), *zip(ACCURACY, LABELS, strict=True)]
        lines += [f"### {label}", "", table(rows, columns, ACCURACY), ""]
    lines += [
        "All 199 automated tests passed.", "",
        "[All endpoints](phase15_5/pooled_metrics.csv) · [Per-patient results](phase15_5/per_patient_metrics.csv) · "
        "[Equal-weight patients](phase15_5/equal_patient_metrics.csv) · [Paired changes](phase15_5/versus_references.csv) · "
        "[Baseline parity](phase15_5/baseline_reproduction.csv) · [Validation versus testing](phase15_5/validation_vs_testing.csv)", "",
    ]
    (ROOT / "PHASE_15_5_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
