"""Six-hour target matching and deployment-proxy continuation checks."""
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from phase27_six_hour import held_controls,extend_readout,extended_targets


def test_held_controls_preserve_original_prefix_without_new_events():
    proxy=np.zeros((2,24,3),dtype=np.float32)
    proxy[:,:,0]=np.array([.5,1.1])[:,None]
    proxy[:,0,1:]=[[2.,30.],[0.,15.]]
    long=held_controls(proxy)
    assert long.shape==(2,72,3)
    np.testing.assert_array_equal(long[:,:24],proxy)
    np.testing.assert_array_equal(long[:,:,0],np.broadcast_to(proxy[:,:1,0],(2,72)))
    assert not long[:,1:,1:].any()
    proxy[0,1,1]=1.
    with pytest.raises(ValueError):
        held_controls(proxy)


def test_corrected_readout_does_not_modify_physiological_tail():
    raw=np.tile(np.arange(72,dtype=np.float32)+100.,(2,1))
    prefix=raw[:,:24].astype(float)+4.
    corrected=extend_readout(raw,prefix)
    np.testing.assert_array_equal(corrected[:,:24],prefix)
    np.testing.assert_array_equal(corrected[:,24:],raw[:,24:])
    np.testing.assert_array_equal(raw[:,:24],prefix-4.)


def test_extended_windows_exclude_only_incomplete_future_and_match_prefix():
    time=pd.date_range("2027-01-01",periods=100,freq="5min")
    values=np.arange(100,dtype=np.float32)+100.
    frame=pd.DataFrame({"patient_id":"p","timestamp":time,"cgm_mg_dl":values})
    records=pd.DataFrame({"patient_id":["p","p"],"origin":time[[10,50]],"local_index":[10,50]})
    prepared=SimpleNamespace(records=records,data=SimpleNamespace(frame=frame),
                             target=np.stack([values[11:35],values[51:75]]))
    _,eligible,targets,exclusions=extended_targets(prepared)
    np.testing.assert_array_equal(eligible,[True,False])
    np.testing.assert_array_equal(targets[0],values[11:83])
    assert len(exclusions)==1 and exclusions.iloc[0].local_index==50
