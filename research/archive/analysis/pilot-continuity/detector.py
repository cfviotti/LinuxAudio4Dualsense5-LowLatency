"""Generated-only fixed-threshold pilot continuity experiment.

Inputs are already aligned and pilot-band filtered, not raw device streams.
Detection is experimental; 'known' means sufficient model energy under frozen
rules, not calibrated confidence or proof of physical signal integrity.
"""
import numpy as np

def scan(ref_l, ref_r, mic, noise, *, rate=48000, fit=(.8,1.4),
         start=1.5, stop=2.5, width_ms=5, hop_ms=1):
    arrays=[np.asarray(a,dtype=float) for a in (ref_l,ref_r,mic)]
    if any(a.ndim != 1 or not np.all(np.isfinite(a)) for a in arrays):
        raise ValueError('finite one-dimensional signals required')
    if len({len(a) for a in arrays}) != 1 or not np.isfinite(noise) or noise < 0:
        raise ValueError('invalid lengths or off energy')
    if rate<=0 or width_ms<=0 or hop_ms<=0:
        raise ValueError('invalid window settings')
    x=np.column_stack(arrays[:2]);y=arrays[2];n=len(y)
    i,j=round(fit[0]*rate),round(fit[1]*rate)
    out={'status':'unknown','reason':None,'off_energy':float(noise)}
    if not (0<=i<j<=n and j-i>=100):out['reason']='insufficient_fit';return out
    xx=x[i:j];yy=y[i:j];gram=xx.T@xx
    if not np.all(np.isfinite(gram)) or np.linalg.cond(gram)>1e8:
        out['reason']='singular_fit';return out
    coeff=np.linalg.solve(gram,xx.T@yy);pred=x@coeff
    denom=np.linalg.norm(pred[i:j])*np.linalg.norm(yy)
    corr=float(np.dot(pred[i:j],yy)/denom) if denom>1e-20 else 0
    out.update(coefficients=[float(c) for c in coeff],fit_correlation=corr)
    if corr<.35:out['reason']='weak_fit';return out
    width=round(width_ms*rate/1000);hop=round(hop_ms*rate/1000)
    indices=np.arange(round(start*rate),round(stop*rate),hop,dtype=int)
    if not len(indices) or indices[0]<0 or indices[-1]+width>n:
        out['reason']='insufficient_scan';return out
    def energy(v):
        cs=np.r_[0.,np.cumsum(v*v)]
        return (cs[indices+width]-cs[indices])/width
    pe=energy(pred);me=energy(y)
    known=(pe>=9*noise)&(pe>1e-20)
    score=np.full(len(indices),np.nan)
    score[known]=np.sqrt(np.maximum(me[known]-noise,0)/pe[known])
    out.update(status='ok',reason=None,indices=indices,width=width,
               known=known,flags=known&(score<.50),score=score)
    return out

def event_summary(result,event,rate=48000):
    if result['status']!='ok':return {'state':'unknown','known':0,'windows':0}
    ix=result['indices'];w=result['width'];mask=(ix<event[1])&(ix+w>event[0])
    count=int(mask.sum());known=int((mask&result['known']).sum())
    if not count or known/count<.80:return {'state':'unknown','known':known,'windows':count}
    return {'state':'flagged' if (mask&result['flags']).any() else 'not_flagged',
            'known':known,'windows':count}

def background_summary(result,rate=48000,exclude=(1.9,2.1)):
    if result['status']!='ok':return {'known_seconds':0.,'clusters':0,'coverage':0.}
    ix=result['indices'];w=result['width'];a,b=(round(rate*x) for x in exclude)
    eligible=~((ix<b)&(ix+w>a));known=eligible&result['known'];flagged=known&result['flags']
    # A sample hop, not a 5 ms count, represents the time covered by each row.
    hop=int(ix[1]-ix[0]) if len(ix)>1 else 0
    clusters=int(np.sum(flagged & ~np.r_[False,flagged[:-1]]))
    return {'known_seconds':round(int(known.sum())*hop/rate,4),'clusters':clusters,
            'coverage':round(float(known.sum()/max(1,eligible.sum())),4)}
