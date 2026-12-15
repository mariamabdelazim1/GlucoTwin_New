#!/usr/bin/env python3
"""Numerical regression tests for the isolated UKF."""
from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

import numpy as np
import torch

HERE = Path(__file__).resolve(); ROOT = HERE.parents[1]; PREDICTION = HERE.parents[3]
sys.path.insert(0, str(PREDICTION)); sys.path.insert(0, str(HERE.parent))
from bolus_optimization.physiology import advance_state  # noqa: E402
from ukf import (UKFConfig, equilibrium_state, glucose_measurement, run_ukf,
                 sigma_points, sigma_weights)  # noqa: E402


def require(condition, message):
    if not condition: raise AssertionError(message)


def main():
    config = UKFConfig("test", .25, .005, 15., 1.0)
    mean = torch.tensor([[70., 40., 80., 80., 10., .01, .01, .1, 2., 3.]], dtype=torch.float64)
    covariance = torch.diag(torch.tensor([2., 3., 4., 5., 1., .001, .002, .003, .4, .5], dtype=torch.float64) ** 2)[None]
    points, wm, wc = sigma_points(mean, covariance, config)
    reconstructed_mean = torch.sum(wm[None, :, None] * points, dim=1)
    centered = points - reconstructed_mean[:, None]
    reconstructed_cov = torch.einsum("s,bsi,bsj->bij", wc, centered, centered)
    require(torch.allclose(reconstructed_mean, mean, atol=1e-12), "sigma mean reconstruction failed")
    require(torch.allclose(reconstructed_cov, covariance, atol=1e-11), "sigma covariance reconstruction failed")
    require(abs(float(sigma_weights(config)[0].sum()) - 1) < 1e-12, "mean weights do not sum to one")

    state = torch.zeros((1, 10), dtype=torch.float64); state[0, 0] = .16 * 70 * 100 / 18.01559
    require(abs(float(glucose_measurement(state)) - 100) < 1e-10, "Q1 measurement conversion failed")
    theta = torch.tensor([[.00512, .00082, .052, 55., 40., .0161, .0097]], dtype=torch.float64)
    inputs = torch.tensor([[1., 0., 0.]], dtype=torch.float64)
    initial = equilibrium_state(torch.tensor([110.], dtype=torch.float64), inputs, theta)
    direct = advance_state(initial, theta, inputs).state
    repeated = advance_state(initial.clone(), theta.clone(), inputs.clone()).state
    require(torch.equal(direct, repeated), "deterministic transition consistency failed")
    require(torch.isfinite(initial).all() and bool((initial >= 0).all()), "equilibrium state is nonphysical")

    glucose = torch.full((1, 73), 110., dtype=torch.float32)
    replay = torch.zeros((1, 72, 3), dtype=torch.float32); replay[:, :, 0] = 1.
    result = run_ukf(glucose, replay, theta.float(), config)
    require(torch.isfinite(result.state).all(), "UKF returned a nonfinite state")
    require(torch.isfinite(result.covariance).all(), "UKF returned nonfinite covariance")
    require(float(torch.linalg.eigvalsh(result.covariance.double()).min()) >= -1e-8, "UKF covariance is not PSD")
    require(result.innovations_mg_dl.shape == (1, 72), "incorrect innovation shape")
    require(result.transition_failures == 0 and result.fallback_count == 0, "unexpected transition fallback")

    missing = glucose.clone(); missing[0, 20] = torch.nan
    missing_result = run_ukf(missing, replay, theta.float(), config)
    require(missing_result.missing_updates == 1, "missing CGM update was not skipped")
    require(torch.isfinite(missing_result.state).all(), "missing CGM caused state failure")
    require("future" not in inspect.signature(run_ukf).parameters, "filter accepts future observations")

    output = {"passed": True, "checks": 13, "sigma_points": points.shape[1],
              "state_size": result.state.shape[1], "transition_failures": result.transition_failures,
              "psd_min_eigenvalue": float(torch.linalg.eigvalsh(result.covariance.double()).min()),
              "missing_update_skipped": True, "future_cgm_argument_absent": True}
    results = ROOT / "results"; results.mkdir(parents=True, exist_ok=True)
    (results / "regression_test_results.json").write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps(output, indent=2))


if __name__ == "__main__": main()
