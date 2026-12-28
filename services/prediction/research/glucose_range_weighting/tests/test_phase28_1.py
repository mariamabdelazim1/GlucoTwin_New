"""Verify model-specific outcome propagation and aligned dataset scoring."""
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd
import torch

from common import ROOT, read_json
from run_phase28 import configuration, run_arm
from run_phase28_1 import summaries


class FixedEncoder(torch.nn.Module):
    def __init__(self, parameters):
        super().__init__()
        self.register_buffer("theta",torch.tensor(parameters,dtype=torch.float32))

    def forward(self,history):
        return self.theta.expand(len(history),-1)


def test_model_specific_recorded_outcome_uses_its_own_parameters(tmp_path):
    policy,doses=configuration()
    records=pd.DataFrame({"episode_id":["e"],"dataset":["PadovaBaseline"],"patient_id":["p"],
                          "split":["development"],"patient_start_row":[288]})
    previous=np.zeros((1,289,5),np.float32);previous[:,:,0]=140.;previous[:,:,1]=.8
    events=np.zeros((1,288,4),np.float32);events[:,:,0]=.8
    base=FixedEncoder([.0015,.00012,.011,140.,65.,.0058,.0027])
    other=FixedEncoder([.0011,.0001,.009,110.,52.,.0051,.0025])
    evidence={"g2":np.ones(1),"c4":np.ones((1,4))}
    plan=read_json(ROOT/"phase19_3_plan.json")
    rule=read_json(ROOT/"phase19_3/validation_lock.json")["rules"]["S3"]
    run_arm("A0_recorded",records,previous,events,base,base,policy,doses,None,None,None,None,
            model_kind="A0",recorded_arm=True,own_outcome=True,work=tmp_path)
    run_arm("R6-42_recorded",records,previous,events,base,other,policy,doses,evidence,plan,rule,None,
            model_kind="R6",recorded_arm=True,own_outcome=True,work=tmp_path)
    with np.load(tmp_path/"A0_recorded.npz") as a0,np.load(tmp_path/"R6-42_recorded.npz") as r6:
        assert a0["fail"][0]==r6["fail"][0]==-1
        np.testing.assert_array_equal(r6["initial_parameters"][0],other.theta.numpy())
        np.testing.assert_array_equal(a0["initial_parameters"][0],base.theta.numpy())
        np.testing.assert_array_equal(a0["deliveries"],r6["deliveries"])
        np.testing.assert_allclose(a0["initial_states"][:,0],r6["initial_states"][:,0],atol=1.e-5)
        assert not np.allclose(a0["glucose"],r6["glucose"])
        assert a0["refresh_count"][0]==r6["refresh_count"][0]==11


def test_actual_timestamp_mask_and_variability():
    records=pd.DataFrame({"episode_id":["e"],"patient_id":["p"],"dataset":["PadovaBaseline"],
                         "split":["validation"],"start_timestamp":[pd.Timestamp("2027-01-02")]})
    actual=np.array([[60.,120.,200.,np.nan]])
    prediction=np.array([[70.,130.,180.,999.]])
    doses=np.array([[1.,2.,3.,4.]])
    mask=np.isfinite(actual)
    metrics=summaries(records,prediction,doses,np.array([True]),mask,"A0_recorded",actual=actual)
    assert metrics.observed_glucose_samples.iloc[0]==3
    assert metrics.time_in_range_pct.iloc[0]==100.
    assert metrics.total_bolus_u.iloc[0]==10.
    np.testing.assert_allclose(metrics.trajectory_mae_mg_dl.iloc[0],40/3)
    np.testing.assert_allclose(metrics.trajectory_rmse_mg_dl.iloc[0],np.sqrt(200.))
    np.testing.assert_allclose(metrics.trajectory_bias_mg_dl.iloc[0],0.)
    np.testing.assert_allclose(metrics.glucose_sd_mg_dl.iloc[0],np.std([70.,130.,180.]))
