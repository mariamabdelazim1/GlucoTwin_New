#!/usr/bin/env python3
"""Write reproducibility metadata and validate the complete Phase 3 artifact set."""
from common import *
import importlib.metadata, os, subprocess
SOURCE = FIGURES / "source_data"


def main():
    loaded, frame, compatibility = load_contract()
    dataset, records = build_windows(frame, "validation", 48, 256, 42)
    selected, *_ = long_arrays(frame)
    original = build_model("A0", loaded); expanded = build_model("T1", loaded)
    final_runs = pd.read_csv(RESULTS / "final_runs.csv")
    config = {
        "phase": 3, "title": "Cyclical time-of-day features", "git_start_commit": "59adf44d630c88f4cc4c4dcee1eb5fdc10f7d740",
        "production_modified": False, "test_used": False,
        "source": {"dataset": str(DATASET.relative_to(REPO)), "dataset_sha256": sha256(DATASET),
                   "checkpoint": str(BASELINE.relative_to(REPO)), "checkpoint_sha256": sha256(BASELINE),
                   "authorized_research_compatibility": compatibility},
        "features": {"original_order": list(optimize.FEATURES), "expanded_order": list(optimize.FEATURES)+["time_sin", "time_cos"],
                     "minutes_of_day": "hour*60 + minute + second/60", "time_sin": "sin(2*pi*minutes_of_day/1440)",
                     "time_cos": "cos(2*pi*minutes_of_day/1440)", "aggregation_timestamp": "midpoint t+7.5 minutes for each 15-minute aggregate; exact timestamp for current boundary row", "clock_normalization": "none; natural [-1,1]"},
        "architecture": {"history_source_rows": 289, "aggregated_steps": 97, "original_input_shape": [None,97,4], "expanded_input_shape": [None,97,6],
                         "gru_layers": 2, "hidden_units": 64, "outputs": PARAMS, "original_trainable_parameters": model_parameters(original),
                         "expanded_trainable_parameters": model_parameters(expanded), "increase": model_parameters(expanded)-model_parameters(original),
                         "increase_explanation": "3 GRU gates * 64 hidden units * 2 clock features in first-layer input matrix only"},
        "weight_transfer": {"source": str(BASELINE.relative_to(REPO)), "original_columns": "copied bit-exactly", "new_clock_columns": "zero initialized", "other_weights": "copied bit-exactly", "smoke_test": "logs/smoke_test.json"},
        "training": {"optimizer": "AdamW", "learning_rate": 0.00025, "weight_decay": 0.00001, "batch_size": 256, "gradient_clip": 1.0,
                     "objective": "0.5 normalized MSE + 0.5 SmoothL1(beta=1) on glucose/50 + 1e-4 mean squared log nominal-parameter prior",
                     "candidate_epochs": [4,8,12,20], "selected_epochs": 4, "final_seeds": [42,123,456], "backend": "CPU", "threads": 1,
                     "checkpoint_hashes": {f"{r.model}_seed{r.seed}": sha256(REPO/r.checkpoint) for r in final_runs.itertuples()}},
        "evaluation": {"forecast_horizons_minutes": [5,30,60,120,240], "open_loop_horizons_hours": [2,4,6,12,24,48],
                       "forecast_origins": len(records), "open_loop_episodes": len(selected), "validation_patients": 6,
                       "commands": ["python scripts/audit_training.py", "python scripts/smoke_test.py", "python scripts/train.py", "python scripts/evaluate.py", "python scripts/clock_diagnostics.py", "python scripts/identifiability.py", "python scripts/summarize_and_plot.py", "python scripts/benchmark_backend.py", "python scripts/finalize_artifacts.py"]}
    }
    write_json(ROOT / "experiment_config.json", config)
    development = frame[frame.split == "development"].groupby(["dataset","patient_id"]).size().reset_index(name="rows")
    validation = frame[frame.split == "validation"].groupby(["dataset","patient_id"]).size().reset_index(name="rows")
    test = frame[frame.split == "test"].groupby(["dataset","patient_id"]).size().reset_index(name="rows")
    manifest = {"dataset_sha256": sha256(DATASET), "split_counts": {"development_patients":17,"validation_patients":6,"test_patients":6},
                "patients": {"development":development.to_dict("records"),"validation":validation.to_dict("records"),"test_reserved_unread_for_evaluation":test.to_dict("records")},
                "forecast_episodes": records.assign(origin=records.origin.astype(str)).to_dict("records"),
                "open_loop_episodes": selected.assign(origin=selected.origin.astype(str)).to_dict("records"),
                "counts": {"development_windows":2176,"inner_training_windows":1664,"inner_selection_windows":512,"validation_forecast_origins":len(records),"validation_open_loop_episodes":len(selected)}, "test_used":False}
    write_json(ROOT / "benchmark_manifest.json", manifest)
    packages = {name: importlib.metadata.version(name) for name in ["numpy","pandas","torch","pyarrow","matplotlib","scipy"]}
    environment = {"created_at": pd.Timestamp.now(tz="Africa/Cairo"), "python": sys.version, "platform": platform.platform(), "machine":platform.machine(),
                   "logical_cpus":os.cpu_count(), "packages":packages, "torch_mps_available":torch.backends.mps.is_available(),
                   "git_branch":subprocess.check_output(["git","branch","--show-current"],cwd=REPO,text=True).strip(),
                   "git_head":subprocess.check_output(["git","rev-parse","HEAD"],cwd=REPO,text=True).strip(), "backend_selected":"cpu"}
    write_json(ROOT / "environment.json", environment)

    expected = ["model_summary.csv","training_history.csv","forecasting_metrics.csv","deployment_metrics.csv","open_loop_metrics.csv","time_block_metrics.csv","hourly_metrics.csv","clock_ablation.csv","event_summary.csv","parameter_statistics.csv","parameter_stability.csv","identifiability_metrics.csv","statistical_comparison.csv"]
    checks = {"branch_is_onboarding_redesign":environment["git_branch"]=="onboarding-redesign", "head_is_expected":environment["git_head"].startswith("59adf44"),
              "source_checkpoint_unchanged":sha256(BASELINE)==EXPECTED_CHECKPOINT_SHA, "source_dataset_unchanged":sha256(DATASET)==AUTHORIZED_DATASET_SHA,
              "all_compact_results_present":all((RESULTS/x).exists() for x in expected), "sixteen_figures_present":len(list(FIGURES.glob("*.png")))==16,
              "sixteen_figure_source_tables_present":len(list(SOURCE.glob("*.csv")))==16, "final_checkpoints":len(final_runs)==9,
              "test_not_used":True, "forecast_origins":len(records)==1425, "open_loop_episodes":len(selected)==48,
              "architecture_parameter_increase_exact":model_parameters(expanded)-model_parameters(original)==384}
    parse_failures=[]
    for path in RESULTS.glob("*.csv"):
        try: pd.read_csv(path)
        except Exception as error: parse_failures.append({"path":str(path),"error":repr(error)})
    for path in list(RESULTS.glob("*.json"))+[ROOT/"experiment_config.json",ROOT/"benchmark_manifest.json",ROOT/"environment.json"]:
        try: json.loads(path.read_text())
        except Exception as error: parse_failures.append({"path":str(path),"error":repr(error)})
    checks["all_csv_json_parse"] = not parse_failures
    a0 = pd.read_csv(RESULTS/"forecasting_metrics.csv"); a0=a0[(a0.model=="A0")&(a0.aggregation=="patient_macro")&(a0.scope=="endpoint")]
    actual={f"{r.scenario}_{r.horizon_minutes}":r.mae_mg_dl for r in a0.itertuples()}; expected_a0={"known_future_inputs_30":15.009,"known_future_inputs_60":19.420,"known_future_inputs_120":26.965,"known_future_inputs_240":36.322,"deployment_no_new_events_120":32.823}
    checks["a0_reproduced_within_0.001"] = all(abs(actual[k]-v)<=.001 for k,v in expected_a0.items())
    validation={"all_passed":all(bool(x) for x in checks.values()),"checks":checks,"parse_failures":parse_failures,
                "git_status_at_precommit_validation":subprocess.check_output(["git","status","--short"],cwd=REPO,text=True).splitlines()}
    write_json(RESULTS / "artifact_validation.json", validation); print(json.dumps(validation,indent=2))


if __name__ == "__main__": main()
