#!/usr/bin/env python3
"""Offline synthetic calibration experiment; no live audio, devices, or recordings."""
import hashlib, json, math, random, sys
from collections import Counter
from pathlib import Path
SOURCE = Path(__file__).resolve().parents[1] / 'ambient-noise-triage-lab' / 'triage.py'
if hashlib.sha256(SOURCE.read_bytes()).hexdigest() != 'f1b442038f4b378666efc5abe647a95fc4376344af1191b279751d5d7538def0':
    raise RuntimeError('original triage source differs from pinned comparison')
sys.path.insert(0, str(SOURCE.parent))
from triage import measures, classify

RATE=48000
W=960
P=120
TRAIN_START=P
VALID_START=P+3*W
TEST_START=P+5*W
N=TEST_START+W+P
LAGS=(0,4,12)
SHIFTS=(-12,0,12)
TRAIN_SEEDS=range(100,124)
TEST_SEEDS=range(2000,2048)

def solve(a,b):
    a=[row[:] for row in a]; b=b[:]; n=len(b)
    for i in range(n):
        k=max(range(i,n),key=lambda j:abs(a[j][i]))
        if abs(a[k][i])<1e-8: return None
        a[i],a[k]=a[k],a[i];b[i],b[k]=b[k],b[i]
        v=a[i][i]
        for j in range(i,n):a[i][j]/=v
        b[i]/=v
        for k in range(n):
            if k==i:continue
            v=a[k][i]
            for j in range(i,n):a[k][j]-=v*a[i][j]
            b[k]-=v*b[i]
    return b

def features(l,r,i):
    return [l[i-d] for d in LAGS]+[r[i-d] for d in LAGS]

def fit(l,r,y):
    size=2*len(LAGS); a=[[0.]*size for _ in range(size)];b=[0.]*size
    for i in range(TRAIN_START,VALID_START,2):
        x=features(l,r,i)
        for j in range(size):
            b[j]+=x[j]*y[i]
            for k in range(size):a[j][k]+=x[j]*x[k]
    # Singular or near-silent training is explicitly unknown; no ridge hides it.
    diag=max(a[i][i] for i in range(size))
    if diag<1e-8:return None
    if min(a[i][i] for i in range(size))<diag*1e-8:return None
    return solve(a,b)

def metric(l,r,y,start,model,shift=0):
    pp=yp=yy=0.
    for j in range(W):
        i=start+j; p=sum(a*b for a,b in zip(model,features(l,r,i-shift)));v=y[i]
        pp+=p*p;yp+=p*v;yy+=v*v
    if pp<1e-12:return None
    gain=yp/pp
    # Ratio to clean fitted baseline energy, not raw unscaled reference.
    residual=math.sqrt(max(0.,yy-2*gain*yp+gain*gain*pp)/pp)
    return gain,residual

def make(seed,heldout=False,rank=False):
    rng=random.Random(seed);l=[];r=[];a=b=0.
    for i in range(N):
        a=.60*a+.40*rng.gauss(0,1);b=.60*b+.40*rng.gauss(0,1)
        l.append(a);r.append(a if rank else b)
    c=[.7+rng.uniform(-.1,.1),.16+rng.uniform(-.05,.05),-.07,
       .22+rng.uniform(-.05,.05),-.05,.03]
    echo=rng.uniform(.04,.09) if not heldout else rng.uniform(.14,.24)
    y=[0.]*N
    for i in range(P,N):
        y[i]=sum(a*b for a,b in zip(c,features(l,r,i)))+echo*l[i-96]
    return l,r,y

def alters(l,r,base,kind,seed):
    rng=random.Random(seed+200000);y=base[:]
    if kind in ('shift6','shift12','shift24'):
        offset={'shift6':6,'shift12':12,'shift24':24}[kind]
        for i in range(TEST_START,TEST_START+W):y[i]=base[i-offset]
    elif kind=='room_change':
        for i in range(TEST_START,TEST_START+W):y[i]+=.3*l[i-96]
    elif kind=='ambient_cancellation':
        for i in range(TEST_START,TEST_START+W):y[i]+=-base[i]
    elif kind in ('cut1','cut5','cut20','cut5_speech'):
        count={'cut1':48,'cut5':240,'cut20':960,'cut5_speech':240}[kind]
        begin=TEST_START+(W-count)//2
        for i in range(begin,begin+count):y[i]=0.
    elif kind=='repeat5':
        for i in range(TEST_START+W//2,TEST_START+W//2+240):y[i]=base[i-240]
    elif kind=='clip':
        for i in range(TEST_START,TEST_START+W):y[i]=max(-.15,min(.15,base[i]))
    if kind in ('speech','cut5_speech'):
        z=0.
        for i in range(TEST_START,TEST_START+W):
            z=.8*z+.2*rng.gauss(0,1);t=(i-TEST_START)/RATE
            env=max(0.,math.sin(2*math.pi*6*t))
            y[i]+=.28*env*(math.sin(2*math.pi*170*t)+.4*math.sin(2*math.pi*340*t)+.3*z)
    return y

def inspect(l,r,y,start,model):
    rows=[metric(l,r,y,start,model,s) for s in SHIFTS]
    rows=[m for m in rows if m is not None]
    if not rows:return None
    return min(rows,key=lambda m:m[1])

def score(m,thresholds,calibration):
    if m is None or calibration is None:return 'unknown'
    gain,res=m; base_gain,base_res=calibration
    if base_gain <= .05:return 'unknown'
    # Account for each room's own held-out clean residual; this is still a
    # heuristic, not a statistical guarantee or a real room calibration.
    return 'flag' if res>max(thresholds['residual'],base_res*1.35) or gain<base_gain*.85 else 'consistent' 

def original(l,r,y,start,baseline):
    refs=list(zip(l[start:start+W],r[start:start+W]))
    label=classify(measures(refs,y[start:start+W]),baseline)
    return 'unknown' if label=='unassessable' else ('consistent' if label=='consistent_with_reference' else 'flag')

def thresholds():
    # Fixed before holdout: worst observed residual and gain, plus safety margins.
    vals=[]
    for seed in TRAIN_SEEDS:
        l,r,y=make(seed);model=fit(l,r,y)
        vals.append(inspect(l,r,y,VALID_START,model))
    return {'residual':max(m[1] for m in vals)*1.15,
            'method':'24 calibration rooms; max clean residual times 1.15; per-room clean residual times 1.35 and gain times 0.85'}

def run():
    lim=thresholds();counts={};scenarios=('clean','shift6','shift12','shift24','room_change','ambient_cancellation','speech','cut1','cut5','cut20','cut5_speech','repeat5','clip')
    for seed in TEST_SEEDS:
        l,r,base=make(seed,heldout=True)
        for scale in (1.,.03):
            scaled=[scale*v for v in base];model=fit(l,r,scaled)
            baseline=measures(list(zip(l[VALID_START:VALID_START+W],r[VALID_START:VALID_START+W])),scaled[VALID_START:VALID_START+W])['gain']
            clean_validation=inspect(l,r,scaled,VALID_START,model)
            for kind in scenarios:
                changed=alters(l,r,base,kind,seed);y=[scale*v for v in changed]
                for name,label in (('candidate',score(inspect(l,r,y,TEST_START,model),lim,clean_validation)),('original',original(l,r,y,TEST_START,baseline))):
                    key=f'{kind}@{scale:g}:{name}';counts.setdefault(key,Counter())[label]+=1
        l,r,base=make(seed,heldout=True,rank=True)
        model=fit(l,r,base)
        key='rank_deficient:candidate';counts.setdefault(key,Counter())['unknown' if model is None else score(inspect(l,r,base,TEST_START,model),lim,inspect(l,r,base,VALID_START,model))]+=1
    return {'training_seeds':len(TRAIN_SEEDS),'heldout_seeds':len(TEST_SEEDS),'thresholds':lim,
            'counts':{k:dict(v) for k,v in sorted(counts.items())},
            'scope':'Generated synthetic data only; flag is deviation, never source-fault attribution.'}

if __name__=='__main__':print(json.dumps(run(),indent=2,sort_keys=True))
