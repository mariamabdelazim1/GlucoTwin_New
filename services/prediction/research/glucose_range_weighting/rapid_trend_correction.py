"""Origin-causal bounded trajectory corrections for frozen F5+S3 paths."""
from __future__ import annotations

import numpy as np

from adaptive_selection import MINUTES, POSITIONS, glucose_range

BASE = "F5+S3"
FAMILIES = tuple(f"P24-R{i}" for i in range(1, 8))
CAP = 20.


def ramp(value, lower, upper):
    return np.clip((value-lower)/(upper-lower), 0., 1.)


def smoothstep(value):
    x=np.clip(value,0.,1.)
    return x*x*(3.-2.*x)


def envelope(peak,tail):
    """Zero at the origin, smooth maximum, controlled long-horizon decay."""
    return smoothstep(MINUTES/peak)*(1.-(1.-tail)*smoothstep((MINUTES-peak)/(120.-peak)))


def directional(signal,gate,direction):
    return [signal*gate*(direction>0.),signal*gate*(direction<0.)]


def signals(history, origin, proxy):
    """Construct indicators from only the historic feature channels and causal proxy path.

    The phase 22 cache includes additional disagreement fields. Explicitly limit
    all corrections to the first twelve historical columns.
    """
    if history.ndim!=2 or history.shape[1]!=12 or proxy.shape!=(len(history),24) or len(origin)!=len(history):
        raise ValueError("Expected aligned historical indicators and deployment forecasts")
    if not np.isfinite(history).all() or not np.isfinite(proxy).all() or not np.isfinite(origin).all():
        raise ValueError("Nonfinite origin-causal inputs")
    s5,s15,s30,acc=(history[:,i] for i in range(1,5))
    carbs60,carbs120,bolus60,bolus_iob,basal_iob,cob40,cob80=(history[:,i] for i in range(5,12))
    past15=2.*s30-s15
    proxy15=(proxy[:,2]-origin)/15.
    proxy_acc=((proxy[:,5]-proxy[:,2])/15.-proxy15)/15.
    slope_gap=30.*(s15-proxy15)
    velocity=30.*s15
    speed=ramp(np.abs(s15),.4,1.2)
    upward=s15>0.
    velocity_terms=directional(slope_gap,speed,s15)+directional(velocity,speed,s15)
    acceleration_gate=ramp(np.abs(acc),.015,.065)
    acceleration_gap=450.*(acc-proxy_acc)
    acceleration_terms=(directional(acceleration_gap,acceleration_gate,acc)
                        +directional(450.*acc,acceleration_gate,acc))
    consistent=(s5*s15>0.)&(s15*s30>0.)
    persistence=consistent*ramp(np.minimum.reduce([np.abs(s5),np.abs(s15),np.abs(s30)]),.3,1.)
    reversed_direction=(s5*past15<0.)
    reversal=reversed_direction*ramp(np.minimum(np.abs(s5),np.abs(past15)),.35,1.1)
    persistent_gap=30.*(.5*s5+.3*s15+.2*s30-proxy15)
    reversed_gap=20.*(s5-proxy15)
    persistence_terms=directional(persistent_gap,persistence,s15)+directional(reversed_gap,reversal,s5)
    # These are exposure proxies and observed trend support, not insulin-dose
    # calculations. Concurrent carb/insulin exposure attenuates the evidence.
    carbs=np.tanh((.6*cob40+.4*cob80+.2*carbs60+.05*carbs120)/35.)
    insulin=np.tanh((bolus_iob+.25*basal_iob+.15*bolus60)/3.)
    overlap=1.-.4*np.minimum(carbs,insulin)
    support=np.where(upward,carbs,insulin)*overlap*speed
    context_terms=directional(slope_gap,support,s15)+directional(velocity,support,s15)
    later_rate=(proxy[:,11]-proxy[:,5])/30.
    trend_confidence=persistence*(1.-ramp(-np.sign(s15)*acc,.015,.065))
    trend_confidence*=ramp(np.sign(s15)*later_rate,-.15,.65)
    # Downweight positive corrections when the causal trajectory already
    # contains a possible low. Do not infer excursions from recorded futures.
    low_support=ramp(np.minimum(origin,proxy[:,:12].min(axis=1)),65.,85.)
    trend_confidence*=np.where(upward,low_support,1.)
    confidence_terms=(directional(slope_gap,trend_confidence,s15)
                      +directional(velocity,trend_confidence,s15))
    full=np.column_stack((origin,proxy))
    peak_index=full.argmax(axis=1)
    peak_height=full.max(axis=1)-origin
    interior=(peak_index>=4)&(peak_index<=20)
    rise=ramp(s15,.2,1.)
    meal_support=carbs*ramp(s5,-.15,.4)
    peak_confidence=interior*ramp(peak_height,10.,30.)*np.maximum(rise,meal_support)
    return {
        FAMILIES[0]:np.column_stack(velocity_terms),
        FAMILIES[1]:np.column_stack(acceleration_terms),
        FAMILIES[2]:np.column_stack(persistence_terms),
        FAMILIES[3]:np.column_stack(context_terms),
        FAMILIES[4]:peak_confidence[:,None],
        FAMILIES[5]:np.column_stack(confidence_terms),
    }


def fit_rule(name,config,basis,base,target,fit):
    """Ridge-calibrate a small residual amplitude using only supplied fit patients.

    base has seed, mode, window, timestep; targets are development outcomes
    used for supervised calibration only. No future outcomes enter apply_rule.
    """
    if name==FAMILIES[4]:
        return {"variant":name,"config":config}
    shape=envelope(config["peak"],config["tail"])[POSITIONS]
    weights=np.where(glucose_range(target[fit][:,POSITIONS])==1,1.,config["excursion_weight"])
    weights=weights*np.array([.25,.60,.15])
    actual=target[fit][:,POSITIONS]
    n_features=basis.shape[-1]
    covariance=np.zeros((n_features,n_features))
    rhs=np.zeros(n_features)
    support=0.
    # Clip training residuals to limit extreme outlier influence. Average the
    # two conditions before calibration; both use the same causal indicators.
    for seed in range(len(base)):
        x=basis[seed,fit].astype(float)
        residual=np.clip(actual[None]-base[seed][:,fit][:,:,POSITIONS],-40.,40.).mean(axis=0)
        for k in range(3):
            design=x*shape[k]
            w=weights[:,k]
            covariance+=design.T@(design*w[:,None])
            rhs+=design.T@(w*residual[:,k])
            support+=w.sum()
    covariance/=support
    rhs/=support
    penalty=1.+.05*np.trace(covariance)/n_features
    beta=np.linalg.solve(covariance+penalty*np.eye(n_features),rhs).clip(-1.,1.)
    return {"variant":name,"config":config,"coefficients":beta.tolist()}


def bounded_delta(base,increment,cap=CAP):
    """Smoothly saturate, then uniformly scale a window if positivity requires it."""
    if base.shape!=increment.shape or base.ndim!=2 or base.shape[1]!=24:
        raise ValueError("Expected matched 24-point trajectories")
    if not np.isfinite(base).all() or not np.isfinite(increment).all() or (base<=0.).any():
        raise ValueError("Invalid base or proposed correction")
    delta=cap*np.tanh(increment/cap)
    limit=np.divide(base-1.,-delta,out=np.full_like(delta,np.inf),where=delta<0)
    scale=np.clip(limit.min(axis=1),0.,1.)
    return delta*scale[:,None]


def peak_warp(base,origin,shift):
    """Advance the forward path by a smooth monotone time map with fixed ends."""
    times=np.concatenate(([0.],MINUTES))
    warped=MINUTES[None,:]+shift[:,None]*np.sin(np.pi*MINUTES[None,:]/120.)**2
    if (np.diff(warped,axis=1)<=0.).any() or (warped>120.+1e-9).any():
        raise ValueError("Nonmonotone or out-of-domain peak map")
    warped=np.minimum(warped,120.)
    # Linear interpolation of sampled glucose between original boundaries.
    positions=warped/5.
    left=np.floor(positions).astype(int).clip(0,23)
    fraction=positions-left
    full=np.column_stack((origin,base))
    ix=np.arange(len(base))[:,None]
    return full[ix,left]*(1.-fraction)+full[ix,left+1]*fraction-base


def apply_rule(rule,basis,base,origin):
    name=rule["variant"]
    config=rule["config"]
    if name==FAMILIES[-1]:
        updates=[apply_rule(part,basis,base,origin)-base for part in rule["components"]]
        raw=config["strength"]*sum(updates)
    elif name==FAMILIES[4]:
        confidence=basis[name][:,0]
        gate=ramp(confidence,config["min_confidence"],1.)
        shift=config["advance_minutes"]*gate
        raw=peak_warp(base,origin,shift)
    else:
        amplitude=basis[name]@np.asarray(rule["coefficients"])
        raw=config["strength"]*amplitude[:,None]*envelope(config["peak"],config["tail"])[None,:]
    return base+bounded_delta(base,raw)


def smoothness(origin,prediction,target,base,jump_limit):
    """Diagnostic motion and incremental correction smoothness, with the observed origin."""
    velocity=np.diff(np.column_stack((origin,prediction)),axis=1)/5.
    actual=np.diff(np.column_stack((origin,target)),axis=1)/5.
    accel=np.diff(velocity,axis=1)/5.
    actual_accel=np.diff(actual,axis=1)/5.
    delta=prediction-base
    correction_steps=np.diff(np.column_stack((np.zeros(len(delta)),delta)),axis=1)
    steps=np.abs(velocity).max(axis=1)*5.
    return {"velocity_mae":np.abs(velocity-actual).mean(),"acceleration_mae":np.abs(accel-actual_accel).mean(),
            "mean_abs_acceleration":np.abs(accel).mean(),"p99_max_step_mg_dl":np.quantile(steps,.99),
            "max_step_mg_dl":steps.max(),"large_step_windows":int((steps>jump_limit).sum()),
            "p99_max_correction_step":np.quantile(np.abs(correction_steps).max(axis=1),.99),
            "max_correction_step":np.abs(correction_steps).max(),
            "max_abs_correction":np.abs(delta).max(),"invalid_windows":int((~np.isfinite(prediction)|(prediction<=0.)).any(axis=1).sum())}
