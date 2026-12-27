from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from circadian_sensitivity import (clock_features,confidence_gate,context_features,eligibility,
    evaluate_population,exposure_gate,historical_profile,identifiability,population,separate_population)
from common import optimize
from phase25_forecasts import prepare,simulate_subset


def cohort():
    frames=[]
    for i in range(5):
        frames.append(pd.DataFrame({"patient_id":f"p{i}","origin":pd.date_range("2025-01-01",periods=12*40,freq="2h"),
                                    "minutes_since_last_meal":300.}))
    records=pd.concat(frames,ignore_index=True)
    hours,_=clock_features(records)
    features=np.zeros((len(records),12));features[:,9]=1.5
    context=context_features(features,np.full(len(records),120.))
    g=np.full(len(records),100.)
    stats={"valid":np.ones(len(records),dtype=bool),"strict":np.ones(len(records),dtype=bool),
           "g":g,"b":g*np.sin(2.*np.pi*hours/24.)*.10,
           "G":np.broadcast_to(np.ones((3,3))*100.,(len(records),3,3)).copy(),
           "B":np.broadcast_to(np.ones(3),(len(records),3)).copy(),
           "gain_plus":np.full(len(records),1.),"gain_minus":np.full(len(records),1.)}
    return records,hours,features,context,stats


def test_eligibility_excludes_completed_meals_boluses_and_recent_carbs():
    records,_,features,_,_=cohort()
    known=np.zeros((len(records),24,3));known[:,:,0]=1.
    known[0,12,2]=40.
    known[1,0,1]=4.
    features[2,11]=9.
    known[3,5,0]=2.
    clean,strict=eligibility(records,features,known)
    assert not clean[:4].any()
    assert clean[4:].all() and strict[4:].all()
    # Decision gate accepts only current history, regardless of future treatments.
    gate=exposure_gate(features,records.minutes_since_last_meal.to_numpy())
    assert gate[0]==gate[1]==1.


def test_population_uses_only_fit_patients_and_sinusoid_is_continuous():
    records,hours,_,context,stats=cohort()
    fit=records.patient_id.ne("p0").to_numpy()
    a=population(records,context,hours,stats,fit,"sin")
    changed={**stats,"b":stats["b"].copy()}
    changed["b"][~fit]=100000.
    assert a==population(records,context,hours,changed,fit,"sin")
    prediction=evaluate_population(a,np.array([0.,23.99999,24.]))
    assert np.abs(prediction[0]-prediction[1])<1e-5
    np.testing.assert_allclose(prediction[0],prediction[2],atol=1e-12)
    assert np.abs(evaluate_population(a,np.linspace(0.,24.,100))).max()<=.10000001


def test_personal_profile_excludes_same_origin_uncompleted_and_other_patient_responses():
    records,hours,_,context,stats=cohort()
    a,count,latest=historical_profile(records,hours,stats,context,np.zeros(5),28,"smooth")
    ix=200
    changed={**stats,"b":stats["b"].copy()}
    changed["b"][ix:480]=1e7  # current and subsequent responses of first patient
    changed["b"][480:]=5e6   # entirely different patients
    b,_,_=historical_profile(records,hours,changed,context,np.zeros(5),28,"smooth")
    np.testing.assert_allclose(a[:ix+1],b[:ix+1],atol=1e-12,rtol=0.)
    stamps=records.origin.to_numpy(dtype="datetime64[ns]").astype(np.int64)
    assert (latest<=stamps).all()
    assert count[0]==0 and a[0]==0.


def test_confidence_requires_completed_positive_probe_gains():
    records,hours,_,_,stats=cohort()
    proposal=np.full(len(records),.05)
    a,count=confidence_gate(records,hours,stats,proposal,28)
    assert a[0]==0. and count[0]==0.
    assert a[400]>0.
    changed={**stats,"gain_plus":stats["gain_plus"].copy()}
    changed["gain_plus"][200:480]=-100.
    b,_=confidence_gate(records,hours,changed,proposal,28)
    np.testing.assert_allclose(a[:201],b[:201])
    assert b[450]==0.
    bad={**stats,"gain_plus":np.full(len(records),-1.)}
    assert not confidence_gate(records,hours,bad,proposal,28)[0].any()


def test_rank_deficient_separate_sensitivities_fall_back():
    records,hours,_,context,stats=cohort()
    e,c=identifiability(np.ones((3,3)))
    assert e<.04 and c>50.
    rule=separate_population(records,context,hours,stats,np.ones(len(records),dtype=bool))
    assert not any(r["accepted"] for r in rule["identifiability"])
    np.testing.assert_array_equal(rule["profile"],np.zeros((4,3)))


def test_zero_log_exactly_reuses_r6_and_testing_is_prohibited():
    theta=np.broadcast_to(np.asarray(optimize.NOMINAL),(3,4,7)).copy()
    r6=np.full((3,2,4,24),123.)
    flags=np.zeros_like(r6,dtype=bool)
    model=SimpleNamespace(theta=theta,r6=r6,e=flags)
    ix=np.arange(4)
    path,negative,unchanged,active,fallback,filter_count=simulate_subset(model,0,ix,np.zeros((4,3)))
    np.testing.assert_array_equal(path,r6[0])
    np.testing.assert_array_equal(unchanged,theta[0])
    assert not active.any() and not fallback.any() and filter_count==0
    with pytest.raises(ValueError):
        prepare("testing","not-authorized")
