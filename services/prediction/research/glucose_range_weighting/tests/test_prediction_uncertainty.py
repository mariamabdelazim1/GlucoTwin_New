from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from prediction_uncertainty import (history_error_features,fit_tree,tree_predict,fit_distribution,
    forecast_distribution,interval_score,events,detection,lock_threshold,matched_recall,attenuate,drift_factor)
from phase26_features import prepare


def windows():
    return pd.DataFrame({"patient_id":["a"]*6+["b"]*6,
                         "origin":list(pd.date_range("2025-01-01",periods=6,freq="30min"))*2})


def test_history_completion_is_horizon_specific_and_patient_specific():
    records=windows()
    p=np.arange(12.)+100.
    y=np.full(12,100.)
    short=history_error_features(records,p,p+2.,y,30)
    long=history_error_features(records,p,p+2.,y,120)
    assert short[1,7]==1 and long[1,7]==0
    assert long[4,7]==1 and short[4,7]==4
    assert short[6,7]==0 and long[6,7]==0
    changed=y.copy()
    changed[3:]=500.
    again=history_error_features(records,p,p+2.,changed,30)
    np.testing.assert_array_equal(short[:4],again[:4])


def test_fit_tree_predicts_bounded_positive_scale():
    x=np.arange(200.)[:,None]
    y=np.where(x[:,0]<100,6.,35.)
    rule=fit_tree(x,y,2,20)
    p=tree_predict(rule,x)
    assert np.all(p[:100]==6.) and np.all(p[100:]==35.)
    assert (p>0.).all()


def test_empirical_interval_and_probability_coherence():
    point=np.linspace(50.,220.,2000)
    error=np.tile(np.linspace(-25.,25.,100),20)
    target=point+error
    scale=np.full(len(point),20.)
    rule=fit_distribution(point,target,scale,conditional=True)
    lower,upper,pl,ph=forecast_distribution(rule,point,scale)
    assert (pl>=0.).all() and (ph>=0.).all() and (pl+ph<=1.+1e-12).all()
    assert (lower[.95]<=lower[.80]).all() and (upper[.95]>=upper[.80]).all()
    assert (lower[.95]>0.).all()
    assert abs(interval_score(target,lower[.90],upper[.90],.90)["coverage"]-.90)<.04


def test_locked_probability_threshold_and_exact_matched_recall():
    y=np.array([60.,65.,100.,55.,110.,80.])
    point=np.array([60.,90.,60.,55.,100.,120.])
    score=np.array([.9,.8,.1,.7,.2,.1])
    lock=lock_threshold(score,y,point,"low")
    assert lock["achieved_recall"]>=lock["reference_recall"]
    match=matched_recall(score,y,point,point,"low")
    original=detection(events(y,"low"),events(point,"low"))
    assert match["tp"]==original["tp"] and match["fn"]==original["fn"]
    assert match["delta_false_alarms"]==-1
    tied=matched_recall(np.full(len(y),.5),y,point,point,"low")
    assert tied["tp"]==original["tp"]


def test_confidence_attenuation_preserves_120_and_trajectory_envelope():
    parent=np.full((3,24),130.)
    r6=parent+np.sin(np.linspace(0.,np.pi,24))*12.
    r6[:,-1]=parent[:,-1]
    factors=np.array([[1.,.5,0.],[.25,.5,.75],[0.,0.,0.]])
    result=attenuate(parent,r6,factors)
    np.testing.assert_array_equal(result[:,-1],parent[:,-1])
    assert ((result>=parent)&(result<=r6+1e-12)).all()
    np.testing.assert_array_equal(result[2],parent[2])
    high=drift_factor(np.array([25.]),np.array([-.3]),np.array([10.,20.]),{"gate":"utility","strength":1.})
    supported=drift_factor(np.array([25.]),np.array([.5]),np.array([10.,20.]),{"gate":"utility","strength":1.})
    assert 0.<=high[0]<supported[0]==1.


def test_testing_cannot_enter_uncertainty_cache():
    with pytest.raises(ValueError):
        prepare("testing","unauthorized")
