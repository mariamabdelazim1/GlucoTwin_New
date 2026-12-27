"""Circadian predictive sensitivity profiles from completed, low-confounding responses."""
from __future__ import annotations

import numpy as np

from insulin_dynamics import ADAPTIVE_SENSITIVITY

COMMON=np.asarray(ADAPTIVE_SENSITIVITY)
MAX_LOG=.10
FAMILIES=tuple(f"P25-D{i}" for i in range(1,8))
PERIODS=("overnight","morning","afternoon","evening")
DAY_NS=86_400_000_000_000
HORIZON_NS=7_200_000_000_000


def clock_features(records):
    stamp=records.origin.dt
    hours=stamp.hour.to_numpy()+stamp.minute.to_numpy()/60.
    return hours,(hours//6).astype(int)


def eligibility(records,features,known):
    """Qualify a completed *historical* response; never gate the current prediction."""
    carbs=(known[:,:,2]>0.).any(axis=1)
    boluses=(known[:,:,1]>0.).any(axis=1)
    stable=(np.abs(known[:,:,0]-known[:,:1,0])<1e-5).all(axis=1)
    prior_meal=records.minutes_since_last_meal.to_numpy()
    clean=(~carbs)&(~boluses)&stable&(prior_meal>180.)&(features[:,11]<8.)&(features[:,9]>.2)
    strict=clean&(prior_meal>240.)&(features[:,11]<2.)&(features[:,8]<.2)
    return clean,strict


def context_features(features,origin):
    """Fixed, causal scales for potential response confounders."""
    return np.column_stack(((origin-120.)/60.,features[:,2],(features[:,9]-1.5)/1.5,
                            features[:,8],features[:,11]/8.))


def exposure_gate(features,minutes_since_meal):
    """Only forecast-origin exposure; reduce extrapolation from clean basal windows."""
    active=np.clip(features[:,8]+features[:,9],0.,1.)
    meal=np.clip(minutes_since_meal/120.,0.,1.)*np.clip(1.-features[:,11]/40.,0.,1.)
    overlap=1.-.5*np.tanh(features[:,8]/3.)*np.tanh(features[:,11]/20.)
    return active*meal*overlap


def clock_basis(hours,kind):
    if kind=="bin":
        period=(hours//6).astype(int)
        return np.eye(4)[period][:,1:]
    angle=2.*np.pi*hours/24.
    return np.column_stack((np.sin(angle),np.cos(angle)))


def design_matrix(records,context,hours,indices,kind):
    patient=records.patient_id.to_numpy()[indices]
    one_hot=(patient[:,None]==np.unique(patient)[None,1:]).astype(float)
    return np.column_stack((np.ones(len(indices)),context[indices],clock_basis(hours[indices],kind),one_hot))


def support_by_period(records,hours,mask):
    periods=(hours//6).astype(int)
    return [{"windows":int((mask&(periods==i)).sum()),
             "patients":int(records.loc[mask&(periods==i),"patient_id"].nunique())}
            for i in range(4)]


def scalar_regression(records,context,hours,stats,mask,kind):
    indices=np.flatnonzero(mask)
    nclock=3 if kind=="bin" else 2
    if not len(indices):
        return np.zeros(5),np.zeros(nclock)
    x=design_matrix(records,context,hours,indices,kind)
    g=stats["g"][indices]
    b=stats["b"][indices]
    covariance=x.T@(g[:,None]*x)/len(x)
    rhs=x.T@b/len(x)
    regularization=1.+.02*g.mean()
    ridge=np.full(x.shape[1],regularization)
    ridge[0]*=.05
    ridge[6:6+nclock]*=2.
    beta=np.linalg.solve(covariance+np.diag(ridge),rhs)
    return beta[1:6],beta[6:6+nclock]


def centered_bins(clock):
    profile=np.concatenate(([0.],clock))
    return profile-profile.mean()


def supported(rows,minimum):
    return np.array([row["windows"]>=minimum and row["patients"]>=4 for row in rows])


def population(records,context,hours,stats,fit,kind):
    """Fit only fit-patient completed observations, adjusting for context and patient offsets."""
    use=fit&stats["valid"]
    strict=use&stats["strict"]
    nuisance,clock=scalar_regression(records,context,hours,stats,use,kind)
    _,robust=scalar_regression(records,context,hours,stats,strict,kind)
    support=support_by_period(records,hours,use)
    strict_support=support_by_period(records,hours,strict)
    reliable=supported(support,40)&supported(strict_support,20)
    if kind=="bin":
        first,second=centered_bins(clock),centered_bins(robust)
        reliable &= first*second>0.
        profile=np.where(reliable,np.clip(first,-MAX_LOG,MAX_LOG),0.)
    else:
        agreement=np.dot(clock,robust)/(max(np.linalg.norm(clock)*np.linalg.norm(robust),1e-12))
        # A sinusoid must remain sinusoidal throughout the clock. Insufficient
        # joint evidence disables the entire term, rather than cutting holes.
        enabled=bool(reliable.all() and agreement>.25)
        profile=clock if enabled else np.zeros_like(clock)
        norm=np.linalg.norm(profile)
        if norm>MAX_LOG:
            profile=profile*(MAX_LOG/norm)
    return {"kind":kind,"nuisance":nuisance.tolist(),"raw_clock":clock.tolist(),
            "strict_raw_clock":robust.tolist(),"profile":profile.tolist(),"support":support,
            "strict_support":strict_support,"reliable_periods":reliable.tolist()}


def evaluate_population(rule,hours):
    if rule["kind"]=="bin":
        return np.asarray(rule["profile"])[(hours//6).astype(int)]
    return clock_basis(hours,"sin")@np.asarray(rule["profile"])


def independent_regression(records,context,hours,stats,mask):
    ix=np.flatnonzero(mask)
    if not len(ix):
        return np.zeros((4,3))
    x=design_matrix(records,context,hours,ix,"bin")
    g=stats["G"][ix]
    b=stats["B"][ix]
    covariance=np.einsum("ni,nj,nab->iajb",x,x,g,optimize=True).reshape(x.shape[1]*3,-1)/len(ix)
    rhs=(x.T@b).reshape(-1)/len(ix)
    ridge=1.+.05*np.trace(covariance)/len(rhs)
    beta=np.linalg.solve(covariance+ridge*np.eye(len(rhs)),rhs).reshape(-1,3)
    values=np.vstack((np.zeros(3),beta[6:9]))
    return values-values.mean(axis=0)


def identifiability(matrix):
    scale=np.maximum(np.sqrt(np.maximum(np.diag(matrix),0.)),1e-9)
    normalized=matrix/(scale[:,None]*scale[None,:])
    eigen=np.linalg.eigvalsh(normalized)
    return float(max(eigen[0],0.)),float(eigen[-1]/max(eigen[0],1e-12))


def separate_population(records,context,hours,stats,fit):
    use=fit&stats["valid"]
    strict=use&stats["strict"]
    profile=independent_regression(records,context,hours,stats,use)
    robust=independent_regression(records,context,hours,stats,strict)
    periods=(hours//6).astype(int)
    support=support_by_period(records,hours,use)
    strict_support=support_by_period(records,hours,strict)
    reasons=[]
    for period in range(4):
        first=use&(periods==period)
        second=strict&(periods==period)
        e,c=identifiability(stats["G"][first].sum(axis=0))
        e2,c2=identifiability(stats["G"][second].sum(axis=0))
        rank_ok=(e>=.04 and c<=50 and e2>=.04 and c2<=50)
        adequate=supported([support[period]],40)[0] and supported([strict_support[period]],20)[0]
        agree=bool((profile[period]*robust[period]>0.).all())
        accepted=bool(rank_ok and adequate and agree)
        reasons.append({"period":PERIODS[period],"windows":support[period]["windows"],
                        "strict_windows":strict_support[period]["windows"],"min_eigen":e,"condition":c,
                        "strict_min_eigen":e2,"strict_condition":c2,"rank_ok":bool(rank_ok),
                        "direction_agreement":agree,"accepted":accepted})
        if not accepted:
            profile[period]=0.
    return {"profile":np.clip(profile,-MAX_LOG,MAX_LOG).tolist(),"identifiability":reasons}


def prefix_by_clock(values,clock,groups):
    weighted=np.eye(groups)[clock,:,None]*values[:,None,:]
    return np.concatenate((np.zeros((1,groups,values.shape[1])),weighted.cumsum(axis=0)),axis=0)


def historical_profile(records,hours,stats,context,nuisance,days,kind,minimum=6):
    """Same-patient profiles using only observations with response_end <= origin.

    The current completed-response eligibility/outcome is inaccessible until
    its two-hour forecast has ended. Within-patient centering removes an
    overall sensitivity bias from the circadian component.
    """
    shift=np.zeros(len(records))
    support=np.zeros(len(records))
    latest=np.full(len(records),np.iinfo(np.int64).min,dtype=np.int64)
    eligible=stats["valid"].astype(bool)
    adjusted=stats["b"]-stats["g"]*(context@np.asarray(nuisance))
    stamps=records.origin.to_numpy(dtype="datetime64[ns]").astype(np.int64)
    for _,positions in records.groupby("patient_id").indices.items():
        indices=np.asarray(positions)[np.argsort(stamps[positions])]
        evidence=indices[eligible[indices]]
        if not len(evidence):
            continue
        end=stamps[evidence]+HORIZON_NS
        now=stamps[indices]
        hi=np.searchsorted(end,now,side="right")
        lo=np.searchsorted(end,now-days*DAY_NS,side="left")
        lo=np.minimum(lo,hi)
        clock=(hours[evidence]//2).astype(int)
        values=np.column_stack((stats["g"][evidence],adjusted[evidence],np.ones(len(evidence))))
        prefix=prefix_by_clock(values,clock,12)
        sums=prefix[hi]-prefix[lo]
        total=sums.sum(axis=1)
        if kind=="bin":
            kernel=(((hours[indices]//6).astype(int)[:,None])==(np.arange(12)[None,:]//3)).astype(float)
        else:
            distance=np.abs((hours[indices,None]-(2.*np.arange(12)[None,:]+1.)+12.)%24.-12.)
            kernel=np.exp(-.5*(distance/2.5)**2)
        local=np.einsum("nk,nkj->nj",kernel,sums)
        local_count=local[:,2]
        overall=total[:,1]/(total[:,0]+10.*total[:,2]+1.)
        local_profile=local[:,1]/(local[:,0]+10.*local_count+1.)
        adequate=(local_count>=minimum)&(total[:,2]>=20.)&(local[:,0]>4.*local_count)
        value=(local_profile-overall)*local_count/(local_count+12.)
        shift[indices]=np.where(adequate,np.clip(value,-MAX_LOG,MAX_LOG),0.)
        support[indices]=local_count
        used=hi>lo
        latest[indices[used]]=end[hi[used]-1]
        if (latest[indices[used]]>now[used]).any():
            raise AssertionError("Circadian profile used an incomplete response")
    return shift,support,latest


def confidence_gate(records,hours,stats,proposals,days):
    """Prequential same-direction proof from previous exact common-factor probes."""
    confidence=np.zeros(len(records))
    count=np.zeros(len(records))
    valid=stats["valid"]&(np.abs(proposals)>.005)
    gains=np.where(proposals>0.,stats["gain_plus"],stats["gain_minus"])
    gains=gains*np.minimum(np.abs(proposals)/.08,1.)
    stamps=records.origin.to_numpy(dtype="datetime64[ns]").astype(np.int64)
    for _,positions in records.groupby("patient_id").indices.items():
        indices=np.asarray(positions)[np.argsort(stamps[positions])]
        now=stamps[indices]
        for direction in (-1,1):
            evidence=indices[valid[indices]&(np.sign(proposals[indices])==direction)]
            if not len(evidence):
                continue
            end=stamps[evidence]+HORIZON_NS
            hi=np.searchsorted(end,now,side="right")
            lo=np.minimum(np.searchsorted(end,now-days*DAY_NS,side="left"),hi)
            values=np.column_stack((np.ones(len(evidence)),gains[evidence],gains[evidence]>0.))
            prefix=prefix_by_clock(values,(hours[evidence]//2).astype(int),12)
            sums=prefix[hi]-prefix[lo]
            distance=np.abs((hours[indices,None]-(2.*np.arange(12)[None,:]+1.)+12.)%24.-12.)
            local=np.einsum("nk,nkj->nj",np.exp(-.5*(distance/2.5)**2),sums)
            n=local[:,0]
            mean=local[:,1]/np.maximum(n,1e-10)
            wins=local[:,2]/np.maximum(n,1e-10)
            use=(np.sign(proposals[indices])==direction)
            weight=np.where((n>=4.)&(wins>=.55)&(mean>0.),n/(n+8.)*np.clip(mean/.5,0.,1.),0.)
            confidence[indices[use]]=weight[use]
            count[indices[use]]=n[use]
            if ((hi>lo)&(end[np.maximum(hi-1,0)]>now)).any():
                raise AssertionError("Incomplete historical improvement")
    return confidence,count


def bounded_logs(scalar,gate,strength):
    return np.clip(scalar[:,None]*COMMON[None,:]*gate[:,None]*strength,-MAX_LOG,MAX_LOG)
