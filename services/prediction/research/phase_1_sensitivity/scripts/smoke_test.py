#!/usr/bin/env python3
"""Correctness and speed smoke test for the Phase 1 research harness."""

from __future__ import annotations

import json
from pathlib import Path
import time

import numpy as np
import torch

import run_phase1 as phase1


def main() -> None:
    started = time.time()
    phase1.LOGS.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(42); torch.set_num_threads(1)
    loaded, strict_error = phase1.phase05.authorized_load()
    frame, compatibility = phase1.phase05.load_and_validate(loaded, strict_error)
    frame = frame[frame.split.isin(["development", "validation"])].copy()
    candidates = phase1.classify_candidates(frame)
    selected = phase1.select_episodes(candidates, cap=1)
    arrays = phase1.build_episode_arrays(frame, selected, loaded)
    phase1.establish_baseline(arrays)
    reproduction = phase1.reproduce_native(arrays, loaded)
    if not reproduction["passed"]:
        raise RuntimeError(reproduction)
    theta = arrays["theta"].copy(); theta[:, 0] *= 1.01
    prediction, failures = phase1.simulate_candidates(
        arrays, np.arange(len(theta)), theta, "recomputed_state", "consumed"
    )
    if failures or not np.isfinite(prediction).all():
        raise RuntimeError(f"Perturbation smoke failed: {failures}")
    elapsed = time.time() - started
    # The smoke performs roughly three batched 48-hour simulations. The local
    # sweep performs 2 initialization modes x 7 parameters x 8 perturbations.
    estimated_local_seconds = elapsed * (2 * 7 * 8) / 3
    output = {
        "status": "passed",
        "strict_hash_check_rejected": True,
        "all_other_compatibility_checks": compatibility["status"],
        "development_validation_only": sorted(selected.split.unique().tolist()),
        "smoke_episodes": len(selected),
        "reproduction": reproduction,
        "finite_1pct_si1_perturbation": True,
        "elapsed_seconds": elapsed,
        "rough_local_sensitivity_runtime_estimate_seconds": estimated_local_seconds,
        "estimate_note": "simulation-count extrapolation; larger full-run batches add modest overhead",
        "hardware": {"cpu_count": phase1.os.cpu_count(), "torch_threads": torch.get_num_threads()},
    }
    path = phase1.LOGS / "smoke_test.json"
    path.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
