"""Standalone What-If research simulations for GlucoTwin.

Place beside optimize.py and final_model_adapter.py in services/prediction.
No API, database, UI, model weights, or existing source files are modified.

Inputs:
  history: 289 chronological 5-minute rows, including the current boundary;
           columns: [cgm_mg_dl, basal_rate_u_per_hour, bolus_u, carbs_g].
  consumed_carbs_g: 289 confirmed-consumption values (grams), aligned to history.
  theta (optional): explicit 7-parameter override in native order:
         si1, si2, si3, tmax_i, tmax_g, egp0, f01.
         When omitted, the verified frozen R6 seed-123 encoder estimates
         these parameters from the original patient history automatically.
  scenarios: mapping from scenario names to lists of hypothetical events.
             Each event has minute (0, 5, 10, ...), and optional
             carbs_g, bolus_u, basal_rate_u_per_hour.
             A hypothetical basal-rate change persists until another change.

The baseline holds the current confirmed basal rate. Actual bolus and confirmed
carbohydrate consumption at the origin are included once in EVERY trajectory.
Hypothetical events at minute 0 are added to those actual boundary events.
Output points are at +5, +10, ... minutes; the current CGM is also returned
separately. This is raw physiological research simulation, NOT a clinical
forecast, dose recommendation, or the full learned R6 readout. Automatic
parameters come from the trained R6 encoder only, not the additional C4
long-history gastric correction or S3 state filter.

Example:
    result = run_what_if(
        history, consumed_carbs_g,
        scenarios={"meal": [{"minute": 15, "carbs_g": 30}]},
    )

Command line:
    python whatif.py inputs.json
    # JSON keys: history, consumed_carbs_g, scenarios;
    # optional theta (manual override) and horizon_minutes (default 120, maximum 240).
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

STEP_MINUTES = 5
HISTORY_ROWS = 289
PARAMETER_NAMES = ("si1", "si2", "si3", "tmax_i", "tmax_g", "egp0", "f01")
DEFAULT_HORIZON = 120
MAX_HORIZON = 240
MAX_SCENARIOS = 32
WEIGHT_KG = 70.0  # Preserve native model's fixed-weight assumption.


def _array(name: str, value: Any, shape: tuple[int, ...]) -> np.ndarray:
    try:
        out = np.array(value, dtype=np.float32, copy=True)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} must contain numeric values") from exc
    if out.shape != shape or not np.isfinite(out).all():
        raise ValueError(f"{name} must have shape {shape} and finite values")
    return out


def _nonnegative(name: str, value: Any) -> float:
    if isinstance(value, (bool, str, bytes)):
        raise ValueError(f"{name} must be a nonnegative number")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} must be a nonnegative number") from exc
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{name} must be finite and nonnegative")
    return number


def prepare_controls(history: Any, consumed_carbs_g: Any,
                     scenarios: Mapping[str, Sequence[Mapping[str, Any]]],
                     horizon_minutes: int = DEFAULT_HORIZON
                     ) -> tuple[np.ndarray, list[str], np.ndarray]:
    """Validate history and construct independent future control arrays.

    Returns physiology history, scenario names (baseline first), and stacked
    future arrays with columns [basal U/hour, bolus U, consumed carbs g].
    """
    if (isinstance(horizon_minutes, bool) or not isinstance(horizon_minutes, int)
            or not STEP_MINUTES <= horizon_minutes <= MAX_HORIZON
            or horizon_minutes % STEP_MINUTES):
        raise ValueError("horizon_minutes must be a multiple of 5 from 5 to 240")

    h = _array("history", history, (HISTORY_ROWS, 4))
    consumed = _array("consumed_carbs_g", consumed_carbs_g, (HISTORY_ROWS,))
    if (h[:, 0] <= 0).any() or (h[:, 1:] < 0).any() or (consumed < 0).any():
        raise ValueError("CGM must be positive; insulin and carbs must be nonnegative")

    if not isinstance(scenarios, Mapping) or not 1 <= len(scenarios) <= MAX_SCENARIOS:
        raise ValueError("Provide 1 to 32 named hypothetical scenarios")

    # GRU history may include announced meals; the physiology must use confirmed
    # consumption. Use a copy so the caller's original history is unchanged.
    h[:, 3] = consumed
    steps = horizon_minutes // STEP_MINUTES
    baseline = np.zeros((steps, 3), dtype=np.float32)
    baseline[:, 0] = h[-1, 1]
    baseline[0, 1:] = h[-1, 2:]  # Preserve actual origin events exactly once.

    names = ["baseline"]
    controls = [baseline]
    fields = {"minute", "carbs_g", "bolus_u", "basal_rate_u_per_hour"}
    for name, events in scenarios.items():
        if not isinstance(name, str) or not name.strip() or name.strip().lower() == "baseline":
            raise ValueError("Scenario names must be nonblank; baseline is reserved")
        if not isinstance(events, Sequence) or isinstance(events, (str, bytes)):
            raise ValueError(f"{name}: events must be a list")
        future = baseline.copy()
        basal_changes: dict[int, float] = {}
        for event in events:
            if not isinstance(event, Mapping) or set(event) - fields or "minute" not in event:
                raise ValueError(f"{name}: invalid event fields")
            if not (set(event) & (fields - {"minute"})):
                raise ValueError(f"{name}: event must contain at least one input")
            minute = event["minute"]
            if (isinstance(minute, bool) or not isinstance(minute, int)
                    or not 0 <= minute < horizon_minutes or minute % STEP_MINUTES):
                raise ValueError(f"{name}: minute must be on the 5-minute grid before the horizon")
            i = minute // STEP_MINUTES
            for key, column in (("bolus_u", 1), ("carbs_g", 2)):
                if key in event:
                    total = float(future[i, column]) + _nonnegative(key, event[key])
                    if total > np.finfo(np.float32).max:
                        raise ValueError(f"{name}: {key} exceeds numeric range")
                    future[i, column] = total
            if "basal_rate_u_per_hour" in event:
                if i in basal_changes:
                    raise ValueError(f"{name}: duplicate basal change at minute {minute}")
                rate = _nonnegative("basal_rate_u_per_hour", event["basal_rate_u_per_hour"])
                if rate > np.finfo(np.float32).max:
                    raise ValueError(f"{name}: basal rate exceeds numeric range")
                basal_changes[i] = rate
        for i, rate in sorted(basal_changes.items()):
            future[i:, 0] = rate
        names.append(name)
        controls.append(future)

    return h, names, np.stack(controls)


def estimate_parameters(history: Any, *, model: Any = None) -> np.ndarray:
    """Infer the seven raw Hovorka parameters with the frozen R6 encoder.

    Use the original four-feature history, including the announced-carbs
    feature. Confirmed consumption is substituted only for physiological
    replay, never for the GRU input. The existing R6 constructor verifies
    its checkpoint and locked assets; failures are surfaced, not replaced
    silently with nominal or A0 parameters.

    An already initialized R6Model may be supplied for repeated research
    calls. It must use the same verified seed-123 checkpoint.
    """
    h = _array("history", history, (HISTORY_ROWS, 4))
    if (h[:, 0] <= 0).any() or (h[:, 1:] < 0).any():
        raise ValueError("CGM must be positive; insulin and carbs must be nonnegative")
    if model is None:
        from r6_model import R6Model
        model = R6Model()
    result = model.parameters(h[None, :, :], a0=False)
    parameters = _array("R6 parameters", result, (1, len(PARAMETER_NAMES)))[0]
    return parameters


def run_what_if(history: Any, consumed_carbs_g: Any, theta: Any = None,
                scenarios: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
                horizon_minutes: int = DEFAULT_HORIZON) -> dict[str, Any]:
    """Infer parameters once and simulate all scenarios with the same vector.

    Omit theta to use R6 automatically; pass theta explicitly for a manual
    research override. Existing positional calls remain supported.
    """
    h, names, controls = prepare_controls(
        history, consumed_carbs_g, scenarios, horizon_minutes
    )
    if theta is None:
        from r6_model import MODEL_VERSION, CHECKPOINT_SHA
        parameters = estimate_parameters(history)
        parameter_source = "r6_encoder"
        parameter_model_version = MODEL_VERSION
        parameter_checkpoint_sha256 = CHECKPOINT_SHA
    else:
        parameters = _array("theta", theta, (len(PARAMETER_NAMES),))
        parameter_source = "explicit_override"
        parameter_model_version = None
        parameter_checkpoint_sha256 = None
    if (parameters <= 0).any():
        raise ValueError("Provide positive physiological parameters")

    import torch
    # This adapter imports simulate directly from the integrity-checked
    # optimize.py in the existing repository.
    from final_model_adapter import simulate, LOWER, UPPER

    lower = _array("native LOWER", LOWER, parameters.shape)
    upper = _array("native UPPER", UPPER, parameters.shape)
    if (parameters < lower).any() or (parameters > upper).any():
        raise ValueError("theta is outside the native parameter bounds")

    n = len(names)
    h_batch = torch.from_numpy(np.repeat(h[None, :, :], n, axis=0))
    theta_batch = torch.from_numpy(np.repeat(parameters[None, :], n, axis=0))
    future_batch = torch.from_numpy(controls)
    with torch.inference_mode():
        output = simulate(h_batch, future_batch, theta_batch,
                          weight=WEIGHT_KG, substeps=5)
    glucose = output.detach().cpu().numpy()
    if glucose.shape != controls.shape[:2]:
        raise RuntimeError("Native simulator returned an unexpected output shape")
    if not np.isfinite(glucose).all() or (glucose <= 0).any():
        raise RuntimeError("Native simulator returned an invalid glucose trajectory")
    baseline = glucose[0]
    return {
        "model": "native_hovorka_raw",
        "experimental": True,
        "parameter_source": parameter_source,
        "parameter_model_version": parameter_model_version,
        "parameter_checkpoint_sha256": parameter_checkpoint_sha256,
        "physiological_parameters": {
            name: float(value) for name, value in zip(PARAMETER_NAMES, parameters)
        },
        "weight_kg": WEIGHT_KG,
        "horizon_minutes": horizon_minutes,
        "current_glucose_mg_dl": float(h[-1, 0]),
        "minutes": list(range(STEP_MINUTES, horizon_minutes + 1, STEP_MINUTES)),
        "baseline_glucose_mg_dl": baseline.tolist(),
        "scenarios": [
            {
                "name": name,
                "glucose_mg_dl": glucose[i].tolist(),
                "difference_from_baseline_mg_dl": (
                    glucose[i].astype(np.float64) - baseline.astype(np.float64)
                ).tolist(),
            }
            for i, name in enumerate(names[1:], start=1)
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_json", type=Path)
    args = parser.parse_args()
    try:
        with args.input_json.open(encoding="utf-8") as stream:
            payload = json.load(stream)
        result = run_what_if(**payload)
    except (OSError, ValueError, TypeError, RuntimeError, ImportError) as exc:
        parser.exit(1, f"What-If simulation failed: {exc}\n")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
