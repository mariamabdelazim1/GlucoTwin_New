"""Causal historical error features, empirical calibration and alert diagnostics."""
from __future__ import annotations

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.tree import DecisionTreeRegressor

HORIZONS=(30,60,120)
POSITIONS=np.array([5,11,23])
LEVELS=(.50,.80,.90,.95)
METHODS=tuple(f"P26-U{i}" for i in range(1,8))
NS_MINUTE=60_000_000_000
BANDS=np.array([70.,100.,140.,180.])
QUANTILES=np.linspace(0.,1.,401)


def events(actual,event):
    return actual<70. if event=="low" else actual>180.


def tolerance(actual):
    return np.where(actual>180.,30.,22.)


def history_error_features(records,proxy,parent,target,horizon):
    """Only same-patient errors whose target time has arrived can contribute."""
    p=np.asarray(proxy,dtype=float)
    y=np.asarray(target,dtype=float)
    residual=p-y
    gain=np.abs(parent-y)-np.abs(residual)
    values=np.column_stack((np.abs(residual),residual,residual**2,
                            np.abs(residual)>=tolerance(y),
                            (p<70.)&(y>=70.),(p>180.)&(y<=180.),gain))
    result=np.zeros((len(records),18))
    stamps=records.origin.to_numpy(dtype="datetime64[ns]").astype(np.int64)
    for _,positions in records.groupby("patient_id").indices.items():
        ix=np.asarray(positions)[np.argsort(stamps[positions])]
        now=stamps[ix]
        complete=now+horizon*NS_MINUTE
        hi=np.searchsorted(complete,now,side="right")
        prefix=np.vstack((np.zeros((1,values.shape[1])),values[ix].cumsum(axis=0)))
        for offset,minutes in ((0,1440),(8,10080)):
            lo=np.minimum(np.searchsorted(complete,now-minutes*NS_MINUTE,side="left"),hi)
            count=hi-lo
            aggregate=(prefix[hi]-prefix[lo])/np.maximum(count[:,None],1)
            aggregate[:,2]=np.sqrt(np.maximum(aggregate[:,2]-aggregate[:,1]**2,0.))
            result[ix,offset:offset+7]=aggregate
            result[ix,offset+7]=count
        available=hi>0
        previous=ix[np.maximum(hi-1,0)]
        result[ix[available],16]=np.abs(residual[previous[available]])
        result[ix[available],17]=(now[available]-complete[hi[available]-1])/(60.*NS_MINUTE)
        result[ix[~available],17]=168.
        if (complete[hi[available]-1]>now[available]).any():
            raise AssertionError("Prediction error before target completion")
    return result


def fit_tree(x,y,depth,min_leaf,*,minimum=3.,maximum=150.):
    if not len(x):
        return {"constant":0.,"minimum":minimum,"maximum":maximum}
    model=DecisionTreeRegressor(max_depth=depth,min_samples_leaf=min_leaf,random_state=42)
    model.fit(x,y)
    tree=model.tree_
    return {"feature":tree.feature.tolist(),"threshold":tree.threshold.tolist(),
            "left":tree.children_left.tolist(),"right":tree.children_right.tolist(),
            "value":tree.value[:,0,0].tolist(),"minimum":minimum,"maximum":maximum}


def tree_predict(rule,x):
    x=np.asarray(x,dtype=np.float32)
    if not np.isfinite(x).all():
        raise ValueError("Nonfinite uncertainty indicators")
    if "constant" in rule:
        output=np.full(len(x),rule["constant"])
    else:
        feature,threshold=np.asarray(rule["feature"]),np.asarray(rule["threshold"])
        left,right=np.asarray(rule["left"]),np.asarray(rule["right"])
        node=np.zeros(len(x),dtype=int)
        while (left[node]!=-1).any():
            active=np.flatnonzero(left[node]!=-1)
            n=node[active]
            node[active]=np.where(x[active,feature[n]]<=threshold[n],left[n],right[n])
        output=np.asarray(rule["value"])[node]
    return np.clip(output,rule["minimum"],rule["maximum"])


def safe_auc(actual,score,average_precision=False):
    if len(actual)==0 or not (actual.any() and (~actual).any()):
        return np.nan
    return float((average_precision_score if average_precision else roc_auc_score)(actual,score))


def scale_score(scale,prediction,target):
    from scipy.stats import spearmanr
    error=np.abs(target-prediction)
    miss=error>=tolerance(target)
    row={"scale_log_score":np.mean(np.log(scale)+error/scale),"scale_mae":np.abs(scale-error).mean(),
         "spearman_abs_error":spearmanr(scale,error).statistic if np.ptp(scale)>0 and np.ptp(error)>0 else np.nan,
         "threshold_miss_auc":safe_auc(miss,scale),"large_error_auc":safe_auc(error>=40.,scale)}
    for event in ("low","high"):
        call=events(prediction,event)
        row[f"false_{event}_auc"]=safe_auc(~events(target[call],event),scale[call])
    return row


def fit_distribution(prediction,target,scale,conditional=False):
    """Empirical quantile calibration of signed standardized completed residuals."""
    normalized=(target-prediction)/scale
    global_q=np.quantile(normalized,QUANTILES)
    profile={"global":global_q.tolist(),"conditional":conditional,"bands":[]}
    if conditional:
        group=np.digitize(prediction,BANDS)
        for j in range(len(BANDS)+1):
            values=normalized[group==j]
            if len(values)>=500:
                q=np.quantile(values,QUANTILES)
                weight=len(values)/(len(values)+500.)
                q=weight*q+(1.-weight)*global_q
            else:
                q=global_q
            profile["bands"].append({"count":len(values),"quantile":q.tolist()})
    return profile


def forecast_distribution(profile,prediction,scale):
    """Return central intervals and event probabilities, with forecast-time bands."""
    prediction=np.asarray(prediction)
    group=np.digitize(prediction,BANDS) if profile["conditional"] else np.zeros(len(prediction),dtype=int)
    lower,upper={},{}
    p_low,p_high=np.empty(len(prediction)),np.empty(len(prediction))
    for level in LEVELS:
        lower[level],upper[level]=np.empty(len(prediction)),np.empty(len(prediction))
    for j in np.unique(group):
        take=group==j
        q=np.asarray(profile["bands"][j]["quantile"] if profile["conditional"] else profile["global"])
        # Repeated quantiles correspond to finite empirical mass. A unique
        # quantile uses the rightmost probability to implement its CDF.
        unique,reverse=np.unique(q[::-1],return_index=True)
        probabilities=QUANTILES[len(q)-1-reverse]
        for level in LEVELS:
            l,u=np.interp([(1.-level)/2.,(1.+level)/2.],QUANTILES,q)
            lower[level][take]=np.maximum(1.,prediction[take]+scale[take]*l)
            upper[level][take]=np.maximum(lower[level][take],prediction[take]+scale[take]*u)
        l=(70.-prediction[take])/scale[take]
        h=(180.-prediction[take])/scale[take]
        p_low[take]=np.interp(l,unique,probabilities,left=0.,right=1.)
        p_high[take]=1.-np.interp(h,unique,probabilities,left=0.,right=1.)
    return lower,upper,p_low,p_high


def interval_score(target,lower,upper,level):
    return {"coverage":((target>=lower)&(target<=upper)).mean(),"width":(upper-lower).mean(),
            "interval_score":((upper-lower)+2./(1.-level)*(np.maximum(lower-target,0.)+
                                                            np.maximum(target-upper,0.))).mean()}


def detection(actual,called):
    tp=int((actual&called).sum())
    fp=int((~actual&called).sum())
    fn=int((actual&~called).sum())
    tn=int((~actual&~called).sum())
    return {"tp":tp,"fp":fp,"fn":fn,"tn":tn,"recall":tp/(tp+fn) if tp+fn else np.nan,
            "precision":tp/(tp+fp) if tp+fp else np.nan,"false_positive_rate":fp/(fp+tn) if fp+tn else np.nan}


def lock_threshold(probability,target,point,event):
    """Highest development score cutoff preserving the pooled point recall."""
    actual=events(target,event)
    reference=detection(actual,events(point,event))
    tp=reference["tp"]
    threshold=float(np.sort(probability[actual])[::-1][tp-1]) if tp else 1.000001
    result=detection(actual,probability>=threshold)
    return {"threshold":threshold,"reference_recall":reference["recall"],"achieved_recall":result["recall"],
            "reference_fp":reference["fp"],"probability_fp":result["fp"]}


def matched_recall(probability,target,point,reference,event):
    """Retrospective PR ranking at the reference's exact achieved TP count.

    Score ties are ordered by forecast-time point glucose and stable index.
    The retrospective cutoff is an evaluation diagnostic only.
    """
    actual=events(target,event)
    baseline=detection(actual,events(reference,event))
    secondary=point if event=="low" else -point
    order=np.lexsort((np.arange(len(point)),secondary,-probability))
    hits=np.cumsum(actual[order])
    count=baseline["tp"]
    calls=np.zeros(len(point),dtype=bool)
    if count:
        end=np.searchsorted(hits,count,side="left")+1
        calls[order[:end]]=True
    result=detection(actual,calls)
    if result["tp"]!=count:
        raise AssertionError("Matched recall did not match the reference TP count")
    return {**result,"reference_fp":baseline["fp"],"delta_false_alarms":result["fp"]-baseline["fp"],
            "reference_precision":baseline["precision"],"reference_recall":baseline["recall"],
            "reference_fn":baseline["fn"]}


def drift_factor(scale,utility,cutoffs,config):
    risk=np.clip((scale-cutoffs[...,0])/np.maximum(cutoffs[...,1]-cutoffs[...,0],1e-6),0.,1.)
    if config["gate"]=="utility":
        # Negative estimated gain reduces confidence, while high uncertainty
        # alone does not automatically suppress a historically useful update.
        unreliable=np.clip((.10-utility)/.60,0.,1.)
        risk=risk*unreliable
    return 1.-config["strength"]*risk


def attenuate(parent,r6,factors):
    """Smoothly shrink the frozen R6 increment; endpoints stay in source envelope."""
    minutes=np.arange(5.,121.,5.)
    first=np.clip((minutes-30.)/30.,0.,1.)
    second=np.clip((minutes-60.)/60.,0.,1.)
    first=first**2*(3.-2.*first)
    second=second**2*(3.-2.*second)
    weights=np.stack((1.-first,first-second,second))
    factor=factors@weights
    assert (factor>=0.).all() and (factor<=1.+1e-12).all()
    output=parent+factor*(r6-parent)
    if not np.isfinite(output).all() or (output<=0.).any():
        raise ValueError("Invalid attenuated trajectory")
    np.testing.assert_array_equal(output[:,-1],r6[:,-1])
    return output
