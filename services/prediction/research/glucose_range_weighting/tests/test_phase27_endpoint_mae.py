"""Check endpoint MAE indexing and strict matched-array validation."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from phase27_endpoint_mae import endpoint_mae


def test_endpoint_mae_selects_only_requested_future_boundaries():
    target=np.full((2,24),100.)
    prediction=target+np.arange(1,25)[None,:]*np.array([[-1.],[2.]])
    np.testing.assert_array_equal(endpoint_mae(prediction,target),np.array([1,6,12,18,24])*1.5)


def test_endpoint_mae_requires_matched_finite_complete_trajectories():
    target=np.full((2,24),100.)
    with pytest.raises(ValueError):
        endpoint_mae(target[:1],target)
    with pytest.raises(ValueError):
        endpoint_mae(target[:,:23],target[:,:23])
    target[0,0]=np.nan
    with pytest.raises(ValueError):
        endpoint_mae(target,target)
