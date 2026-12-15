#!/usr/bin/env python3
"""Regression tests for bounded periodic parameter simulation."""
from __future__ import annotations
import inspect, json, sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch

HERE = Path(__file__).resolve(); ROOT = HERE.parents[1]; PREDICTION = HERE.parents[3]
sys.path.insert(0, str(PREDICTION)); sys.path.insert(0, str(HERE.parent))
import optimize  # noqa: E402
from temporal import (bounded_mean_one_profile, deterministic_offset_minutes,
                      periodic_multiplier, simulate_time_varying, temporal_theta)  # noqa: E402


def require(value, message):
    if not value: raise AssertionError(message)


def main():
    raw = torch.tensor([[1., -.5, .3, -1.]], requires_grad=True)
    blocks = bounded_mean_one_profile(raw)
    require(torch.allclose(blocks.mean(1), torch.ones(1), atol=1e-7), "profile mean is not one")
    require(bool(((blocks >= .8) & (blocks <= 1.2)).all()), "profile violates bounds")
    times = pd.date_range("2027-01-01", periods=288, freq="5min")
    curve = periodic_multiplier(blocks[0], times)
    require(abs(float(curve.mean().detach()) - 1) < 1e-6, "time-weighted daily mean is not one")
    around = periodic_multiplier(blocks[0], pd.to_datetime(["2027-01-01 23:59:59", "2027-01-02 00:00:00"]))
    require(abs(float((around[1] - around[0]).detach())) < 1e-4, "midnight interpolation is discontinuous")
    curve.square().mean().backward(); require(torch.isfinite(raw.grad).all(), "profile gradient is nonfinite")

    theta = torch.tensor([[.00512, .00082, .052, 55., 40., .0161, .0097]])
    varied, saturation = temporal_theta(theta, blocks, blocks, pd.to_datetime(["2027-01-01 12:00"]))
    require(abs(float((varied[0, 0] / varied[0, 1]).detach()) - float(theta[0, 0] / theta[0, 1])) < 1e-5,
            "shared SI multiplier changed SI ratios")
    require(saturation == 0, "unexpected physiological bound saturation")

    history = torch.zeros((1, 73)); history[:, :,] = 110.
    replay = torch.zeros((1, 72, 3)); replay[:, :, 0] = 1.
    future = torch.zeros((1, 24, 3)); future[:, :, 0] = 1.
    unity = torch.ones((1, 4)); origin = pd.to_datetime(["2027-01-10 00:00"])
    temporal, _, _ = simulate_time_varying(optimize, history, replay, future, theta, origin, unity, unity)
    native_inputs = torch.zeros((1, 73, 3)); native_inputs[:, :72] = replay
    native_history = torch.cat((history[:, :, None], native_inputs), dim=2)
    native = optimize.simulate(native_history, future, theta)
    require(torch.equal(temporal, native), "unity multipliers do not exactly reproduce constant simulation")
    first = deterministic_offset_minutes("d", "p", origin[0]); second = deterministic_offset_minutes("d", "p", origin[0])
    require(first == second and first != 0, "randomized clock offset is not deterministic/nonzero")
    require("future_glucose" not in inspect.signature(simulate_time_varying).parameters,
            "simulator accepts future glucose")
    output = {"passed": True, "checks": 11, "unity_max_abs_mg_dl": float((temporal-native).abs().max()),
              "daily_mean": float(curve.mean().detach()), "minimum_multiplier": float(blocks.min().detach()),
              "maximum_multiplier": float(blocks.max().detach()), "deterministic_offset_minutes": first}
    results = ROOT / "results"; results.mkdir(parents=True, exist_ok=True)
    (results / "regression_test_results.json").write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps(output, indent=2))


if __name__ == "__main__": main()
