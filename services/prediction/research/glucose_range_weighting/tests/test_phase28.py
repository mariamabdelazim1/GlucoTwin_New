"""Parity and causal-history checks for the offline batched bolus experiment."""
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd
import torch

from common import PREDICTION
from bolus_optimization.migrated_configuration import load_migrated_configuration
from bolus_optimization.physiology import initialize_state, predict_from_state
from bolus_optimization.scoring import calculate_score_components
from phase28_engine import candidate_paths, historical_outstanding, select
from phase28_priors import contexts, residual_profiles


def test_candidate_solver_and_score_match_native():
    policy=load_migrated_configuration(PREDICTION/"bolus_optimization/migrated_selected_configuration.json")
    theta=torch.tensor([.0015,.00012,.011,140.,65.,.0058,.0027])
    history=torch.zeros(72,3)
    history[:,0]=.8
    state=initialize_state(torch.full((73,),145.),history,theta).state
    doses=np.arange(41,dtype=np.float32)*.5
    paths,_=candidate_paths(state.numpy()[None],theta.numpy()[None],np.array([.8],np.float32),np.array([45.]),doses,np.array([1/3]*3,np.float32))
    controls=torch.zeros(41,48,3)
    controls[:,:,0]=.8
    controls[:,0,1]=torch.from_numpy(doses)
    controls[:,:3,2]=15.
    native=predict_from_state(state,theta,controls).glucose_mg_dl.numpy()
    np.testing.assert_array_equal(np.isfinite(paths[0]),np.isfinite(native))
    np.testing.assert_allclose(paths[0],native,atol=.002,rtol=0.)
    selected,*_=select(paths,policy.scoring,doses)
    feasible=[(calculate_score_components(torch.tensor(x),float(d),policy.scoring).total_score,float(d))
              for x,d in zip(native,doses) if np.isfinite(x).all() and x.min()>=54.]
    minimum=min(s for s,d in feasible)
    expected=min(d for s,d in feasible if abs(s-minimum)<=1e-9+1e-9*minimum)
    assert selected[0]==expected


def test_no_feasible_candidate_falls_back_to_zero():
    policy=load_migrated_configuration(PREDICTION/"bolus_optimization/migrated_selected_configuration.json")
    paths=np.full((1,41,48),53.,dtype=np.float32)
    paths[0,0,10:]=np.nan
    dose,valid,numerical,hard,_=select(paths,policy.scoring,np.arange(41)*.5)
    assert dose[0]==0. and not valid[0] and numerical[0]==1 and hard[0]==40


def test_meal_context_and_outstanding_are_prefix_causal():
    announced=np.zeros((1,80))
    announced[0,10]=40.
    announced[0,55]=80.
    consumed=np.zeros_like(announced)
    consumed[0,11]=20.
    before=contexts(announced,np.array([288]))
    mass=historical_outstanding(announced,consumed)
    announced[0,55]=100.
    consumed[0,55]=95.
    np.testing.assert_array_equal(contexts(announced,np.array([288]))[:,:55],before[:,:55])
    np.testing.assert_array_equal(historical_outstanding(announced,consumed)[:,:55],mass[:,:55])
    assert before[0,10]==1 and before[0,34]==1 and before[0,35]==0 and before[0,55]==3


def test_residual_profiles_exclude_unfinished_and_later_responses():
    times=pd.date_range("2027-01-01",periods=12,freq="2h")
    records=pd.DataFrame({"patient_id":"p","origin":times,"recent_slope_mg_dl_min":0.})
    queries=pd.DataFrame({"patient_id":["p"],"start_timestamp":[times[6]]})
    residual=np.full((12,24),4.)
    recipe={"trend_threshold":.5,"days":3,"cap":8.}
    cfg={"minimum_completed":6,"support_prior":8.}
    expected,support=residual_profiles(records,residual,queries,recipe,cfg)
    assert support[0,1]==6
    residual[6:]=999.
    new,_=residual_profiles(records,residual,queries,recipe,cfg)
    np.testing.assert_array_equal(new,expected)
    np.testing.assert_allclose(expected[0,1],24/14)
