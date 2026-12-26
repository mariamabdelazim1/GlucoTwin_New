"""Matched trajectory, peak, and hidden-state summaries for Phase 19.1."""
from __future__ import annotations

import numpy as np

from common import HORIZON_INDEX
from event_uncertainty import cohorts
from phase6_reporting import metric_row
from timing_state_diagnostics import STATE_NAMES

COHORTS = ("all", "no_future_events", "post_meal_at_origin", "post_new_meal_at_endpoint",
           "rapid_future_rise", "rapid_future_fall", "normal_to_high", "normal_to_low")


def trajectory_rows(name, mode, forecast, target, known, records, settings):
    origin = records.origin_glucose_mg_dl.to_numpy()
    pred_velocity = np.diff(np.column_stack((origin, forecast)), axis=1) / 5.
    true_velocity = np.diff(np.column_stack((origin, target)), axis=1) / 5.
    difference = pred_velocity - true_velocity
    acceleration_error = np.diff(difference, axis=1) / 5.
    for minute, pos in HORIZON_INDEX.items():
        masks = cohorts(records, target, known, minute, pos, settings)
        for condition in COHORTS:
            mask = masks[condition]
            if not mask.any():
                continue
            err = difference[mask, :pos+1]
            yield {"experiment": name, "scenario": mode, "horizon_min": minute, "cohort": condition,
                   "velocity_mae_mg_dl_min": float(np.abs(err).mean()),
                   "endpoint_velocity_bias_mg_dl_min": float(err[:, -1].mean()),
                   "acceleration_mae_mg_dl_min2": float(np.abs(acceleration_error[mask, :pos]).mean()),
                   **metric_row(forecast[mask, pos], target[mask, pos])}


def describe(values):
    return {"p05": float(np.quantile(values, .05)), "median": float(np.median(values)),
            "p95": float(np.quantile(values, .95)), "mean": float(np.mean(values))}


def origin_rows(name, states, innovations, records, target, known, settings):
    masks = cohorts(records, target, known, 60, HORIZON_INDEX[60], settings)
    for group in ("all", "rapid_future_rise", "rapid_future_fall", "no_future_events"):
        use = masks[group]
        if not use.any():
            continue
        streams = [states[use, i] for i in range(len(STATE_NAMES))]
        streams.extend([innovations[use, -1], np.sqrt((innovations[use]**2).mean(axis=1))])
        for state, values in zip((*STATE_NAMES, "last_Q1_innovation_mg_dl", "replay_Q1_rms_mg_dl"), streams, strict=True):
            yield {"experiment": name, "cohort": group, "state": state, "n": int(use.sum()), **describe(values)}


def meal_windows(history, known):
    logged = known[:, :, 2] > 0.
    at = logged.argmax(axis=1)
    clean = (logged.sum(axis=1) == 1) & (at <= 6) & ~(history[:, -19:-1, 3] > 0.).any(axis=1)
    return at, clean


def bolus_windows(history, known):
    logged = known[:, :, 1] > 0.
    at = logged.argmax(axis=1)
    clean = (logged.sum(axis=1) == 1) & (at <= 6) & ~(history[:, -37:-1, 2] > 0.).any(axis=1)
    coannounced = ((known[:, :, 2] > 0.) & (np.abs(np.arange(known.shape[1]) - at[:, None]) <= 2)).any(axis=1)
    return at, clean, coannounced


def peaks(path, start):
    eligible = np.arange(path.shape[1]) >= start[:, None]
    peak = np.where(eligible, path, -np.inf).argmax(axis=1)
    value = path[np.arange(len(path)), peak]
    return peak, value, (peak == start) | (peak == path.shape[1]-1)


def meal_peak_rows(name, forecast, target, known, history, trace=None, theta=None):
    start, selected = meal_windows(history, known)
    if not selected.any():
        return
    start = start[selected]
    observed, measured, observed_censored = peaks(target[selected], start)
    predicted, expected, predicted_censored = peaks(forecast[selected], start)
    interior = ~(observed_censored | predicted_censored)
    delay = (predicted[interior] - observed[interior]) * 5.
    row = {
        "experiment": name, "n": len(start), "matched_interior_peaks": int(interior.sum()),
        "actual_boundary_peaks": int(observed_censored.sum()), "predicted_boundary_peaks": int(predicted_censored.sum()),
        "median_delay_minutes": float(np.median(delay)) if len(delay) else None,
        "median_absolute_delay_minutes": float(np.median(np.abs(delay))) if len(delay) else None,
        "late_fraction_among_interior": float((delay > 0.).mean()) if len(delay) else None,
        "observed_peak_mean_mg_dl": float(measured.mean()), "predicted_peak_mean_mg_dl": float(expected.mean()),
        "peak_bias_mg_dl": float((expected - measured).mean()), "peak_mae_mg_dl": float(np.abs(expected - measured).mean()),
        "new_bolus_windows": int((known[selected, :, 1] > 0.).any(axis=1).sum()),
    }
    if trace is not None:
        rates = trace[selected, :, 9] / theta[selected, 4, None]
        peak, max_rate, censored = peaks(rates, start)
        row.update(appearance_peak_minutes=float(np.median(5. * (peak + 1 - start))),
                   appearance_boundary_peaks=int(censored.sum()),
                   appearance_peak_rate_mmol_min=float(np.median(max_rate)),
                   median_tmax_g_minutes=float(np.median(theta[selected, 4])))
    yield row


def insulin_peak_rows(name, trace, theta, known, history):
    start, selected, paired = bolus_windows(history, known)
    for label, mask in (("paired_meal", selected & paired), ("no_nearby_meal", selected & ~paired)):
        if not mask.any():
            continue
        states = trace[mask]
        tmax = theta[mask, 3]
        channels = {"depot_delivery_mU_min": states[:, :, 3] / tmax[:, None], "plasma_I_mU_L": states[:, :, 4],
                    "X1": states[:, :, 5], "X2": states[:, :, 6], "X3": states[:, :, 7]}
        for channel, values in channels.items():
            peak, magnitude, censored = peaks(values, start[mask])
            yield {"experiment": name, "cohort": label, "signal": channel, "n": len(tmax),
                   "median_tmax_i_minutes": float(np.median(tmax)),
                   "median_peak_minutes_from_bolus": float(np.median((peak + 1 - start[mask]) * 5.)),
                   "median_peak_magnitude": float(np.median(magnitude)), "boundary_peaks": int(censored.sum()),
                   "right_boundary_peaks": int((peak == states.shape[1]-1).sum())}
