from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from adaptive_selection import (FEATURE_NAMES,GROUPS,MODELS,blend,conditional_cost,fit_policy,
                                forecast_weights,historical_indicators,horizon_weights,indicators,
                                model_cost,smoothness)
from phase22_forecasts import cache_paths


def test_history_and_proxy_indicators_do_not_receive_future_observations():
    history=np.zeros((3,289,4),dtype=np.float32)
    history[:,:,0]=np.array([65.,120.,190.])[:,None]
    history[:,-1,2:]=[3.,45.]
    raw=historical_indicators(history)
    np.testing.assert_array_equal(raw[:,0],[0,1,2])
    np.testing.assert_allclose(raw[:,8],3.)
    np.testing.assert_allclose(raw[:,10:12],45.)
    paths=np.ones((3,6,24))*100.
    features=indicators(raw,paths)
    assert features.shape==(3,len(FEATURE_NAMES))
    np.testing.assert_array_equal(features[:,12:],0.)
    paths[:,2,:]+=20.
    assert (indicators(raw,paths)[:,13]>0.).all()
    # Unknown future observations are never accepted as a history token.
    with pytest.raises(ValueError):
        historical_indicators(np.pad(history,((0,0),(0,24),(0,0))))


def synthetic():
    features=np.zeros((90,len(FEATURE_NAMES)))
    features[:,0]=np.repeat([0,1,2],30)
    features[:,1]=features[:,0]
    costs=np.full((90,len(MODELS),3),5.)
    for group in range(3):
        costs[features[:,0]==group,group,:]=0.
    return features,costs


def test_range_selection_uses_conditional_cost_and_whole_trajectory():
    x,y=synthetic()
    policy=fit_policy("M1",{"shrinkage":1},x,y,[.25,.5,.25])
    w=forecast_weights(policy,x)
    np.testing.assert_array_equal(w.argmax(axis=1)[:,0],x[:,0])
    np.testing.assert_array_equal(w,w[:,:,[0]].repeat(24,axis=2))
    source=np.broadcast_to(np.arange(100.,106.)[None,:,None],w.shape)
    np.testing.assert_allclose(blend(source,w),np.broadcast_to((100.+x[:,0])[:,None],(90,24)))


@pytest.mark.parametrize("variant",["M2","M3","M4","M5","M6","M7"])
def test_policy_only_reads_its_locked_features_and_is_convex(variant):
    x,y=synthetic()
    config={"depth":2,"min_leaf":5,"temperature":.3}
    p=fit_policy(variant,config,x,y,[.25,.5,.25])
    w=forecast_weights(p,x)
    changed=x.copy()
    excluded=set(range(x.shape[1]))-set(GROUPS[variant])
    for j in excluded:
        changed[:,j]=9000.
    np.testing.assert_array_equal(w,forecast_weights(p,changed))
    np.testing.assert_allclose(w.sum(axis=1),1.)
    assert (w>=0.).all()


def test_horizon_smoothstep_preserves_convex_endpoints():
    anchors=np.eye(6)[[0,1,2]][None,:,:]
    weights=horizon_weights(anchors)
    np.testing.assert_array_equal(weights[:,:,5],anchors[:,0])
    np.testing.assert_array_equal(weights[:,:,11],anchors[:,1])
    np.testing.assert_array_equal(weights[:,:,23],anchors[:,2])
    assert ((weights>=0)&(weights<=1)).all()
    np.testing.assert_allclose(weights.sum(axis=1),1.)
    source=np.broadcast_to(np.arange(110.,116.)[None,:,None],weights.shape)
    prediction=blend(source,weights)
    diagnostic=smoothness(np.array([110.]),prediction,prediction,source,5.)
    assert diagnostic["outside_source_envelope_windows"]==0
    assert diagnostic["invalid_windows"]==0


def test_cost_penalizes_missed_threshold_and_false_alarm():
    path=np.full((3,2,4,6,24),150.)
    actual=np.full((4,24),150.)
    path[:,:,:,0,:]=185.
    costs=model_cost(path,actual,{"excursion_weight":3.,"inaccuracy_weight":1.,"false_alarm_weight":1.5,
                                  "missed_weight":.75,"trajectory_weight":.15})
    assert costs.shape==(3,4,6,3)
    assert (costs[:,:,0,:]>costs[:,:,1,:]).all()


def test_testing_cannot_enter_forecast_cache():
    with pytest.raises(ValueError):
        cache_paths("testing")
