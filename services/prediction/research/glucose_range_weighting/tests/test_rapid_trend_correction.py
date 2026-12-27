from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from rapid_trend_correction import (FAMILIES,apply_rule,bounded_delta,envelope,fit_rule,peak_warp,signals)
from run_phase24 import load_source


def history_and_proxy():
    history=np.zeros((3,12))
    history[:,0]=1.
    history[0,1:4]=[1.6,1.2,.9]
    history[1,1:4]=[-1.5,-.8,.5]  # recent direction reverses
    history[1,4]=-.08
    history[0,5]=35.
    history[0,10:12]=[30.,35.]
    origin=np.full(3,120.)
    curve=np.array([120.+50.*np.exp(-((t-65.)/30.)**2) for t in np.arange(5,121,5)])
    proxy=np.broadcast_to(curve,(3,24)).copy()
    return history,origin,proxy


def test_historical_features_exclude_future_or_disagreement_columns():
    history,origin,proxy=history_and_proxy()
    terms=signals(history,origin,proxy)
    assert set(terms)==set(FAMILIES[:-1])
    assert np.count_nonzero(terms[FAMILIES[0]][0])
    assert not np.count_nonzero(terms[FAMILIES[0]][2])
    assert np.count_nonzero(terms[FAMILIES[2]][1])
    assert not np.count_nonzero(terms[FAMILIES[5]][1])
    with pytest.raises(ValueError):
        signals(np.pad(history,((0,0),(0,4))),origin,proxy)


def test_calibration_does_not_read_held_patient_outcomes():
    x=np.ones((3,6,4))
    base=np.full((3,2,6,24),120.)
    y=np.full((6,24),125.)
    fit=np.array([True,True,True,False,False,False])
    config={"peak":30,"tail":0.,"excursion_weight":1.,"strength":1.}
    a=fit_rule(FAMILIES[0],config,x,base,y,fit)
    y[~fit]=250.
    b=fit_rule(FAMILIES[0],config,x,base,y,fit)
    assert a==b


def test_envelopes_and_bounded_delta_keep_positive_smooth_outputs():
    early=envelope(30,0.)
    long=envelope(60,.15)
    assert early[5]==1. and early[-1]==0.
    assert long[11]==1. and long[-1]==pytest.approx(.15)
    base=np.full((2,24),10.)
    change=bounded_delta(base,np.full_like(base,-100.))
    assert (base+change>=1.-1e-9).all()
    assert np.abs(change).max()<=20.
    np.testing.assert_allclose(bounded_delta(base,np.zeros_like(base)),0.)


def test_peak_warp_advances_interior_peak_with_original_terminal_value():
    _,origin,proxy=history_and_proxy()
    change=peak_warp(proxy,origin,np.full(3,15.))
    advanced=proxy+change
    assert (advanced.argmax(axis=1)<proxy.argmax(axis=1)).all()
    np.testing.assert_array_equal(advanced[:,-1],proxy[:,-1])
    assert np.isfinite(advanced).all()


def test_combined_correction_is_bounded_and_stable_windows_fall_back():
    history,origin,proxy=history_and_proxy()
    basis=signals(history,origin,proxy)
    component={"variant":FAMILIES[0],"config":{"peak":60,"tail":.15,"strength":1.},
               "coefficients":[1.,1.,1.,1.]}
    rule={"variant":FAMILIES[-1],"config":{"strength":.8},"components":[component,component]}
    result=apply_rule(rule,basis,proxy,origin)
    assert np.abs(result-proxy).max()<=20.
    np.testing.assert_array_equal(result[2],proxy[2])


def test_testing_cache_forbidden():
    with pytest.raises(ValueError):
        load_source("testing")
