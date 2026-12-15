#!/usr/bin/env python3
"""Generate matched independent UVA/Padova counterfactual reference branches."""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[1]
OUTPUT = ROOT / "cache" / "counterfactual_source"
RESULTS = ROOT / "results"
PADOVA = HERE.parents[6] / "attempts" / "GlucoTwin_Padova"
sys.path.insert(0, str(PADOVA / "src"))

from glucotwin_baseline.rollout import (ExplicitBolusAction, create_planning_branch,
                                        rollout_branch)
from glucotwin_baseline.runner import run_patient
from glucotwin_baseline.settling import generate_settling_events
from glucotwin_meals.generation import load_experiment_config
from glucotwin_meals.storage import load_events

EVALUATION_RUN = PADOVA / "results" / "meal_scenarios" / "evaluation_180d_v1"
PATIENTS = ["adolescent#008", "adolescent#009", "adult#001", "adult#002", "child#001", "child#006"]
SCENARIOS = {
    "factual": (1.0, 1.0, 1.0, 0),
    "basal_minus20": (0.8, 1.0, 1.0, 0), "basal_plus20": (1.2, 1.0, 1.0, 0),
    "bolus_minus25": (1.0, 0.75, 1.0, 0), "bolus_plus25": (1.0, 1.25, 1.0, 0),
    "carbs_minus25": (1.0, 1.0, 0.75, 0), "carbs_plus25": (1.0, 1.0, 1.25, 0),
    "timing_minus60": (1.0, 1.0, 1.0, -60), "timing_plus60": (1.0, 1.0, 1.0, 60),
    "combined_minus25": (1.0, 0.75, 0.75, 0), "combined_plus25": (1.0, 1.25, 1.25, 0),
}


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader(); writer.writerows(rows)


def main():
    if OUTPUT.exists(): shutil.rmtree(OUTPUT)
    OUTPUT.mkdir(parents=True)
    RESULTS.mkdir(parents=True, exist_ok=True)
    config = load_experiment_config()
    evaluation_start = datetime.fromisoformat(config["meal_scenarios"]["simulation_start_datetime"])
    all_events = load_events(EVALUATION_RUN / "meal_events.csv")
    settling_minutes = int(float(config["baseline_simulation"]["settling"]["default_duration_hours"]) * 60)
    trace_rows, scenario_rows, reproduction_rows = [], [], []
    for patient_id in PATIENTS:
        patient_events = [event for event in all_events if event.patient_id == patient_id and evaluation_start <= event.timestamp < evaluation_start + timedelta(days=10)]
        post_calibration_day = [event for event in patient_events if event.timestamp.date() == (evaluation_start + timedelta(days=9)).date()]
        decision = min(post_calibration_day, key=lambda event: event.timestamp)
        aligned_decision = decision.timestamp - timedelta(minutes=decision.timestamp.minute % 5)
        origin = aligned_decision - timedelta(minutes=90)
        settling = generate_settling_events(patient_id=patient_id, split="testing", evaluation_start=evaluation_start,
                                             settling_minutes=settling_minutes, config=config)
        captured = []
        actual_root = OUTPUT / "actual" / patient_id.replace("#", "_")
        summary = run_patient(run_id=f"phase8-counterfactual-{patient_id}", patient_id=patient_id, split="testing",
            events=sorted(settling + patient_events, key=lambda event: event.timestamp), evaluation_start=evaluation_start,
            usable_days=10, settling_minutes=settling_minutes, output_dir=actual_root, config=config,
            checkpoint_interval_minutes=1440, snapshot_callback=lambda trusted, planning: captured.append((trusted, planning)),
            snapshot_times={origin})
        if summary["status"] != "completed" or len(captured) != 1: raise RuntimeError(f"snapshot failed for {patient_id}")
        _, planning = captured[0]
        patient_dir = actual_root / patient_id.replace("#", "_")
        with (patient_dir / "meal_bolus_events.csv").open(newline="", encoding="utf-8") as handle:
            dose_by_meal = {row["meal_id"]: float(row["actual_delivered_bolus_u"]) for row in csv.DictReader(handle)}
        with (patient_dir / "timeseries.csv").open(newline="", encoding="utf-8") as handle:
            actual_by_time = {row["timestamp"]: float(row["simulator_glucose_mg_dl"]) for row in csv.DictReader(handle)}
        horizon_end = origin + timedelta(minutes=240)
        base_future = [event for event in patient_events if origin < event.timestamp < horizon_end]
        if decision not in base_future: raise RuntimeError("decision meal outside branch")
        for scenario_id, (basal_factor, bolus_factor, carb_factor, timing_offset) in SCENARIOS.items():
            future = []
            actions = []
            for event in base_future:
                changed = event.meal_id == decision.meal_id
                modified = replace(event,
                    timestamp=event.timestamp + timedelta(minutes=timing_offset if changed else 0),
                    carbohydrates_g=event.carbohydrates_g * (carb_factor if changed else 1.0),
                    scenario_id=f"phase8::{patient_id}::{scenario_id}")
                if not origin < modified.timestamp < horizon_end: raise RuntimeError("modified meal outside branch")
                future.append(modified)
                actions.append(ExplicitBolusAction(timestamp=modified.timestamp,
                    bolus_u=dose_by_meal[event.meal_id] * (bolus_factor if changed else 1.0),
                    duration_minutes=3, action_id=f"{scenario_id}::{event.meal_id}"))
            branch = create_planning_branch(planning, future_meals=tuple(future),
                planning_scenario_id=f"phase8::{patient_id}::{scenario_id}",
                planning_noise_master_seed=int(config["randomness"]["planning_scenario_seed"]))
            branch.requested_basal_u_per_min *= basal_factor
            branch.delivered_basal_u_per_min *= basal_factor
            result = rollout_branch(branch, horizon_minutes=240, insulin_actions=actions)
            if result.status != "completed" or result.completed_intervals != 240: raise RuntimeError(f"branch failed {patient_id} {scenario_id}")
            for minute, row in enumerate(result.trace, start=1):
                trace_rows.append({"patient_id": patient_id, "scenario": scenario_id, "origin": origin.isoformat(timespec="minutes"),
                    "minute": minute, "interval_end": row["interval_end"], "reference_glucose_mg_dl": row["simulator_glucose_mg_dl"],
                    "basal_rate_u_per_hour": float(row["delivered_basal_rate_u_per_min"]) * 60,
                    "bolus_u": row["delivered_bolus_u"], "carbs_g": row["meal_consumed_g"]})
            scenario_rows.append({"patient_id": patient_id, "scenario": scenario_id, "origin": origin.isoformat(timespec="minutes"),
                "decision_meal_id": decision.meal_id, "decision_time": decision.timestamp.isoformat(timespec="minutes"),
                "decision_carbs_g": decision.carbohydrates_g, "baseline_delivered_bolus_u": dose_by_meal[decision.meal_id],
                "basal_factor": basal_factor, "bolus_factor": bolus_factor, "carb_factor": carb_factor,
                "timing_offset_minutes": timing_offset, "status": result.status,
                "delivered_insulin_total_u": result.delivered_insulin_total_u})
            if scenario_id == "factual":
                exact = []
                for row in result.trace:
                    exact.append(float(row["simulator_glucose_mg_dl"]) == actual_by_time[row["timestamp"]])
                reproduction_rows.append({"patient_id": patient_id, "origin": origin.isoformat(timespec="minutes"),
                    "minutes": len(exact), "exact_glucose_minutes": sum(exact), "exact_reproduction": all(exact)})
        print("counterfactual reference", patient_id, flush=True)
    write_csv(OUTPUT / "reference_minute.csv", trace_rows)
    write_csv(RESULTS / "counterfactual_scenarios.csv", scenario_rows)
    write_csv(RESULTS / "counterfactual_factual_reproduction.csv", reproduction_rows)
    manifest = {"status": "complete", "independent_reference": "simglucose 0.2.11 UVA/Padova 2008",
        "patients": len(PATIENTS), "scenarios_per_patient": len(SCENARIOS), "horizon_minutes": 240,
        "all_factual_minutes_exact": all(row["exact_reproduction"] for row in reproduction_rows),
        "source_root": str(PADOVA), "source_config_sha256": sha256(PADOVA / "config" / "experiment.json"),
        "source_split_sha256": sha256(PADOVA / "config" / "patient_split.json"),
        "reference_file_sha256": sha256(OUTPUT / "reference_minute.csv")}
    (RESULTS / "counterfactual_reference_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2), flush=True)


if __name__ == "__main__": main()
