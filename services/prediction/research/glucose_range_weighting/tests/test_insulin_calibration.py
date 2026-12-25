from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from adaptive_calibration import Evidence, rolling_evidence
from common import optimize
from insulin_calibration import TI, correct_insulin_time, insulin_episodes, insulin_strength


def frame():
    timestamps = pd.date_range("2024-01-01", periods=900, freq="5min")
    return pd.DataFrame({
        "dataset": "fixture", "patient_id": "a", "split": "development",
        "timestamp": timestamps, "cgm_measurement_timestamp": timestamps, "source_minute_count": 5,
        "cgm_mg_dl": 100., "basal_rate_u_per_hour": 1., "bolus_u": 0., "carbs_g": 0.,
    })


def test_insulin_response_excludes_later_meals_and_large_prior_dose_residual():
    data = frame()
    data.loc[[350, 500, 590, 800], "bolus_u"] = [2., 10., 1., 4.]
    data.loc[[350, 810], "carbs_g"] = 30.
    settings = {"minimum_bolus_u": 1., "prior_meal_minutes": 120, "prior_bolus_minutes": 180,
                "residual_time_constant_minutes": 90, "max_residual_fraction": .35}
    episodes, audit = insulin_episodes(data, "development", settings)
    assert list(episodes.records.meal_start) == list(data.timestamp.iloc[[350, 500]])
    assert list(episodes.records.coannounced_meal_g) == [30., 0.]
    assert (episodes.records.response_end - episodes.records.meal_start == pd.Timedelta(hours=2)).all()
    assert audit.iloc[0].later_event_overlap == 1
    assert audit.iloc[0].high_residual == 1


def test_insulin_timing_respects_fallback_and_keeps_all_other_parameters():
    lower, upper = np.asarray(optimize.LOWER), np.asarray(optimize.UPPER)
    theta = np.tile((lower + upper) / 2., (3, 1))
    corrected = correct_insulin_time(theta, [-200., 10., 200.], [1., 0., 1.])
    np.testing.assert_array_equal(corrected[:, TI], [lower[TI], theta[1, TI], upper[TI]])
    np.testing.assert_array_equal(np.delete(theta, TI, axis=1), np.delete(corrected, TI, axis=1))


def test_insulin_gate_waits_for_completed_same_patient_evidence():
    time = pd.Timestamp("2024-01-01")
    responses = pd.DataFrame({
        "dataset": "fixture", "patient_id": ["a", "b"], "split": "development",
        "meal_start": time, "response_end": time + pd.Timedelta(hours=2),
    })
    origins = pd.DataFrame({
        "dataset": "fixture", "patient_id": "a", "split": "development",
        "origin": [time + pd.Timedelta(minutes=119), time + pd.Timedelta(hours=2)],
    })
    result = rolling_evidence(origins, np.ones(2), responses, np.ones(2), np.array([.4, 10.]), [7])[7]
    np.testing.assert_array_equal(result.count, [0, 1])
    np.testing.assert_array_equal(result.mean_gain, [0., .4])
    gate = {"adaptive_gate": {"minimum_responses": 4, "gain_scale": .25, "confidence_prior_responses": 8},
            "evidence_probe_strength": .25}
    insufficient = insulin_strength({"strength_cap": .5}, result, gate)
    np.testing.assert_array_equal(insufficient, [0., 0.])
    supported = Evidence(np.array([8]), np.array([.4]), np.array([1.]), result.latest_response_end[1:])
    assert 0 < insulin_strength({"strength_cap": .5}, supported, gate)[0] < .5
