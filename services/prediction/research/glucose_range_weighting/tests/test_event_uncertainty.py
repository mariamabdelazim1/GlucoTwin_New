from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from event_uncertainty import FACTORIAL, INPUTS, attribution, disclose, event_pattern, timing_summary


def test_disclosure_preserves_origin_and_hides_only_unavailable_future_channels():
    known = np.array([[[1., 2., 35.], [1.5, 4., 45.], [1.5, 0., 0.]]])
    np.testing.assert_array_equal(disclose(known, ()), [[[1., 2., 35.], [1., 0., 0.], [1., 0., 0.]]])
    np.testing.assert_array_equal(disclose(known, ("boluses",)), [[[1., 2., 35.], [1., 4., 0.], [1., 0., 0.]]])
    np.testing.assert_array_equal(disclose(known, ("basal", "meals")), [[[1., 2., 35.], [1.5, 0., 45.], [1.5, 0., 0.]]])
    np.testing.assert_array_equal(disclose(known, INPUTS), known)
    np.testing.assert_array_equal(event_pattern(known, 0), [0])
    np.testing.assert_array_equal(event_pattern(known, 1), [7])


def test_factorial_attribution_shares_interactions_and_sums_to_the_oracle_difference():
    score = {
        key: np.array([2. * ("meals" in key) - 1. * ("boluses" in key) + 4. * ({"meals", "boluses"} <= set(key))])
        for key in FACTORIAL
    }
    contributions = attribution(score)
    np.testing.assert_allclose(contributions["meals"], [4.])
    np.testing.assert_allclose(contributions["boluses"], [1.])
    np.testing.assert_array_equal(contributions["basal"], [0.])


def test_crossing_timing_tracks_misses_and_offsets_from_normal_origins():
    target = np.array([[170., 185., 190.], [181., 195., 199.], [188., 191., 190.], [170., 185., 190.]])
    forecast = np.array([[174., 179., 188.], [155., 161., 176.], [183., 190., 199.], [185., 188., 192.]])
    stats = timing_summary(forecast, target, np.array([165., 170., 190., 160.]), "high")
    assert stats["actual_crossings"] == 3 and stats["missed_crossings"] == 1
    assert stats["early"] == stats["late"] == 1
    assert stats["median_absolute_offset_minutes"] == 5.
