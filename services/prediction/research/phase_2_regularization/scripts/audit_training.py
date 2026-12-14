#!/usr/bin/env python3
"""Audit the inherited training contract and save machine-readable evidence."""
from __future__ import annotations
import inspect, platform, sys, torch
from common import *

def main():
    loaded, frame, compatibility = load_contract()
    checkpoint = loaded.checkpoint
    audit = {
        "status":"complete", "checkpoint_sha256":sha256(BASELINE), "dataset_sha256":sha256(DATASET),
        "architecture":"two-layer GRU(4->64), pooled 15-minute history plus origin, 128-d encoding, 64-d SiLU head, seven bounded log parameters",
        "input_features":list(optimize.FEATURES), "history_steps":optimize.HISTORY, "training_horizon_steps":optimize.HORIZON,
        "hard_bounds":{"lower":LOWER.tolist(),"upper":UPPER.tolist()}, "differentiable_simulator":"float32 RK4, 5 substeps per five-minute interval",
        "verified_parent_loss":"0.5 normalized MSE + 0.5 normalized Huber + 1e-4 nominal log-parameter prior",
        "existing_regularization":["GRU dropout=0.1 between layers", "AdamW weight_decay=1e-5 in parent", "1e-4 nominal log-parameter prior in verified parent"],
        "exact_current_finetune_loss":"unavailable; checkpoint says high_weight=2.0 while optimize.py header says 1.25x",
        "optimizer":"AdamW; Phase 2 matched lr=0.00025, weight_decay=1e-5", "gradient_clip_norm":1.0,
        "checkpoint_config":checkpoint["config"], "split_counts":frame[["patient_id","split"]].drop_duplicates().split.value_counts().to_dict(),
        "patient_overlap":False, "current_checkpoint_validation_previously_exposed":True,
        "test_loaded_or_used":False, "mps_available":torch.backends.mps.is_available(), "cuda_available":torch.cuda.is_available(),
        "selected_device":"cpu", "device_reason":"measured differentiable batch CPU 0.49s versus MPS 1.32s; CPU gradient path reliable",
        "python":sys.version, "torch":torch.__version__, "platform":platform.platform(),
        "phase1_si3_vif_discrepancy":{"recommendation_text_approx":19.7,"raw_validation_24h":16.022572,"source_of_truth":"raw parameter_identifiability.csv"},
        "limitations":["exact current fine-tune implementation absent", "checkpoint-recorded original dataset bytes unavailable", "current validation patients were used by original checkpoint selection"],
    }
    write_json(RESULTS/"training_audit.json",audit); print(audit)
if __name__=="__main__": main()
