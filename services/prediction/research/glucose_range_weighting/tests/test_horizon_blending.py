from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from horizon_blending import SOURCES, combine, smoothness, weights


def example():
    origin = np.array([110., 140.])
    time = np.arange(1, 25.)
    paths = {
        "S3": origin[:, None] + 1.2*time + 15*np.sin(time/6),
        "C4": origin[:, None] + 2.*time - 10*np.sin(time/5),
        "A0": origin[:, None] - .6*time + 5*np.sin(time/2),
    }
    return origin, paths


@pytest.mark.parametrize("kind",["endpoints","linear","cubic","quintic","cosine"])
def test_exact_selected_endpoints_and_finite_positive_path(kind):
    origin, source = example()
    forecast = combine(origin, source, kind)
    assert forecast.shape == (2,24)
    for name,i in zip(SOURCES,(5,11,23),strict=True):
        np.testing.assert_array_equal(forecast[:,i], source[name][:,i])
    assert np.isfinite(forecast).all() and (forecast>0).all()


@pytest.mark.parametrize("kind",["linear","cubic","quintic","cosine"])
def test_convex_blend_has_no_point_discontinuity_or_overshoot(kind):
    origin, source = example()
    x = np.array([0, 30-1e-5,30,30+1e-5,60-1e-5,60,60+1e-5,120])
    mix=weights(kind,x)
    assert np.all(mix>=-1e-12)
    np.testing.assert_allclose(mix.sum(axis=1),1.,atol=1e-12)
    np.testing.assert_allclose(mix[[2,5,7]],np.eye(3),atol=1e-12)
    assert np.max(np.abs(np.diff(mix[1:4],axis=0)))<1e-5
    assert np.max(np.abs(np.diff(mix[4:7],axis=0)))<1e-5
    prediction=combine(origin,source,kind)
    stacked=np.stack(list(source.values()))
    assert (prediction<=stacked.max(axis=0)+1e-10).all()
    assert (prediction>=stacked.min(axis=0)-1e-10).all()
    if kind!="linear":
        assert np.max(np.abs(np.diff(mix[4:7],axis=0)))/1e-5 < 1e-6


def test_endpoint_only_comparison_has_linear_segments_and_origin_continuity():
    origin, source=example()
    forecast=combine(origin,source,"endpoints")
    delta=np.diff(np.column_stack((origin,forecast)),axis=1)
    for left,right in [(0,6),(6,12),(12,24)]:
        np.testing.assert_allclose(delta[:,left:right],np.repeat(delta[:,left:left+1],right-left,axis=1))


def test_smoothness_uses_actual_origin_and_flags_outside_parent_envelope():
    origin,source=example()
    prediction=combine(origin,source,"cubic")
    result=smoothness(origin,prediction,prediction,source,20.)
    assert result["velocity_mae_mg_dl_min"]==0.
    assert result["acceleration_mae_mg_dl_min2"]==0.
    assert result["outside_parent_envelope_windows"]==0
    modified=prediction.copy()
    modified[:,4]+=100.
    result=smoothness(origin,modified,prediction,source,20.)
    assert result["large_step_windows"]==len(origin)
    assert result["outside_parent_envelope_windows"]==len(origin)
    assert result["velocity_exceeds_parent_rate_windows"]==len(origin)


def test_blending_rejects_nonphysical_source_and_invalid_horizons():
    origin,source=example()
    source["S3"][0,0]=0.
    with pytest.raises(ValueError,match="positive finite"):
        combine(origin,source,"linear")
    with pytest.raises(ValueError,match="outside"):
        weights("cubic",[-5,30])
