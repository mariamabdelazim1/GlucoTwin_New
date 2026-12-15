"""Patient temporal-profile calibration with corrected best-candidate selection."""
from __future__ import annotations
import math, time

import numpy as np
import pandas as pd
import torch

from temporal import bounded_mean_one_profile, simulate_time_varying


def profile_penalty(profile):
    unity = (profile - 1).square().mean()
    smooth = (profile - torch.roll(profile, 1, dims=-1)).square().mean()
    return unity, smooth


def profile_objective(optimize, family, raw_si, raw_egp, base, gh, replay, future,
                      target, origins, unity_lambda, smoothness_lambda):
    si = bounded_mean_one_profile(raw_si) if family in ("V1", "V3") else torch.ones(4)
    egp = bounded_mean_one_profile(raw_egp) if family in ("V2", "V3") else torch.ones(4)
    prediction, _, saturation = simulate_time_varying(optimize, gh, replay, future, base,
                                                       origins, si, egp)
    endpoint = torch.stack([prediction[:, j] - target[:, j] for j in [5, 11, 23]], 1) / 50
    glucose = .5 * endpoint.square().mean() + .5 * torch.nn.functional.smooth_l1_loss(endpoint, torch.zeros_like(endpoint), beta=1.)
    profiles = [x for active, x in [(family in ("V1", "V3"), si), (family in ("V2", "V3"), egp)] if active]
    penalties = [profile_penalty(x) for x in profiles]
    unity = torch.stack([x[0] for x in penalties]).mean(); smooth = torch.stack([x[1] for x in penalties]).mean()
    return glucose + unity_lambda * unity + smoothness_lambda * smooth, glucose, unity, smooth, prediction, saturation, si, egp


def strict_improvement(value, best):
    tolerance = max(1e-10, 1e-8 * abs(best)); return math.isfinite(value) and value < best - tolerance


def calibrate_profile(optimize, family, base, gh, replay, future, target, origins,
                      unity_lambda, smoothness_lambda, learning_rate=.05, max_updates=20):
    started = time.perf_counter(); raw_si = torch.zeros(4, requires_grad=True); raw_egp = torch.zeros(4, requires_grad=True)
    variables = [raw_si] if family == "V1" else [raw_egp] if family == "V2" else [raw_si, raw_egp]
    optimizer = torch.optim.Adam(variables, lr=learning_rate)
    with torch.no_grad(): initial = profile_objective(optimize, family, raw_si, raw_egp, base, gh, replay, future, target, origins, unity_lambda, smoothness_lambda)
    best = (float(initial[0]), [x.detach().clone() for x in variables], 0); evaluated = [{"iteration": 0, "loss": best[0]}]
    for update in range(1, max_updates + 1):
        optimizer.zero_grad(set_to_none=True)
        value = profile_objective(optimize, family, raw_si, raw_egp, base, gh, replay, future, target, origins, unity_lambda, smoothness_lambda)[0]
        if not torch.isfinite(value): break
        value.backward(); gradient = float(torch.nn.utils.clip_grad_norm_(variables, 5.))
        if not math.isfinite(gradient): break
        optimizer.step()
        with torch.no_grad(): evaluated_value = float(profile_objective(optimize, family, raw_si, raw_egp, base, gh, replay, future, target, origins, unity_lambda, smoothness_lambda)[0])
        evaluated.append({"iteration": update, "loss": evaluated_value})
        if strict_improvement(evaluated_value, best[0]): best = (evaluated_value, [x.detach().clone() for x in variables], update)
    with torch.no_grad():
        for variable, selected in zip(variables, best[1]): variable.copy_(selected)
        final = profile_objective(optimize, family, raw_si, raw_egp, base, gh, replay, future, target, origins, unity_lambda, smoothness_lambda)
    reproduction_error = abs(float(final[0]) - best[0]); tolerance = max(1e-7, 1e-6 * abs(best[0]))
    if reproduction_error > tolerance: raise RuntimeError("profile best loss did not reproduce")
    return {"success": True, "family": family, "initial_loss": float(initial[0]), "selected_loss": best[0],
        "recomputed_loss": float(final[0]), "reproduction_error": reproduction_error, "best_iteration": best[2],
        "updates_completed": len(evaluated) - 1, "si_profile": final[6].numpy(), "egp_profile": final[7].numpy(),
        "glucose_loss": float(final[1]), "unity_penalty": float(final[2]), "smoothness_penalty": float(final[3]),
        "bound_saturation": int(final[5]), "runtime_seconds": time.perf_counter() - started,
        "zero_retained": best[2] == 0, "evaluated_candidates": evaluated}
