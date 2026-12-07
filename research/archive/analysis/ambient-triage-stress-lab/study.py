#!/usr/bin/env python3
"""Deterministic synthetic stress study of f2aec7f; no audio/device/file input."""
import hashlib,json,math,random,sys
from collections import Counter
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]/'ambient-noise-triage-lab'
if hashlib.sha256((BASE/'triage.py').read_bytes()).hexdigest()!='f1b442038f4b378666efc5abe647a95fc4376344af1191b279751d5d7538def0':raise RuntimeError('triage source differs')
sys.path.insert(0,str(BASE))
from triage import measures,classify,WINDOW,RATE
W=WINDOW;N=5*W;START=3*W;BASE_START=W;COUNT=64
LABELS=('consistent_with_reference','unexplained_energy_or_distortion','attenuation_or_cancellation','low_fit_and_unexplained_energy','unassessable')

def rms(values):return math.sqrt(sum(x*x for x in values)/len(values))
def gen(seed,rank_deficient=False):
    rng=random.Random(seed);l=[];r=[];a=b=0.0
    for _ in range(N):
        a=.72*a+.28*rng.gauss(0,1);b=.72*b+.28*rng.gauss(0,1)
        l.append(a);r.append(a if rank_deficient else b)
    return l,r

def room(left,right,cut=0,only_left=False,repeat=0,clip=False,mix=(.8,.2)):
    # This illustrative impulse response is not fitted to the user's room.
    low=[];z=0.0;begin=START+(W-cut)//2;end=begin+cut
    rep_at=START+W//2
    for i,(a,b) in enumerate(zip(left,right)):
        if begin<=i<end:a=0.0;b=b if only_left else 0.0
        if repeat and rep_at<=i<rep_at+repeat:a=left[i-repeat];b=right[i-repeat]
        v=mix[0]*a+mix[1]*b
        if clip:v=max(-.20,min(.20,v))
        z=.35*v+.65*z;low.append(z)
    # 1.7 ms and 3.5 ms sparse echoes, including inversion on one path.
    return [v+(.32*low[i-82] if i>=82 else 0)-(.12*low[i-168] if i>=168 else 0) for i,v in enumerate(low)]

def speech_like(seed):
    # Invented voiced/noisy harmonics and syllabic envelope; not speech or a recording.
    rng=random.Random(seed+100000);out=[];z=0.0
    for i in range(N):
        t=i/RATE; envelope=max(0,math.sin(2*math.pi*3.3*t+.7))**1.5
        f0=150+25*math.sin(2*math.pi*1.1*t)
        z=.8*z+.2*rng.gauss(0,1)
        value=envelope*(math.sin(2*math.pi*f0*t)+.45*math.sin(2*math.pi*f0*2*t)+.25*math.sin(2*math.pi*f0*3*t)+.25*z)
        out.append(value)
    return out

def evaluate(seed):
    left,right=gen(seed);ref=list(zip(left,right));base=room(left,right)
    noise=speech_like(seed);noise_rms=rms(noise[START:START+W]);speech_scale=.75*rms(base[START:START+W])/noise_rms
    variants={
      'clean_room':(base,0,False),
      'shift_0p5ms_uncompensated':(base,24,False),
      'shift_2ms_uncompensated':(base,96,False),
      'shift_2ms_known_compensated':(base,96,True),
      'speech_like_only':([v+speech_scale*n for v,n in zip(base,noise)],0,False),
      'crosstalk_changed_50_50':(room(left,right,mix=(.5,.5)),0,False),
      'cut_1ms_both':(room(left,right,cut=48),0,False),
      'cut_5ms_both':(room(left,right,cut=240),0,False),
      'cut_5ms_left_only':(room(left,right,cut=240,only_left=True),0,False),
      'cut_20ms_both':(room(left,right,cut=960),0,False),
      'repeat_5ms_both':(room(left,right,repeat=240),0,False),
      'clipping':(room(left,right,clip=True),0,False),
    }
    cut=room(left,right,cut=240)
    variants['cut_5ms_plus_speech']=([v+speech_scale*n for v,n in zip(cut,noise)],0,False)
    result={}
    for gain in (1.0,.03):
        baseline=measures(ref[BASE_START:BASE_START+W],[gain*v for v in base[BASE_START:BASE_START+W]])
        bg=baseline['gain'] if baseline else 0.0
        for name,(sig,delay,compensated) in variants.items():
            x=ref[START-delay:START-delay+W] if compensated else ref[START:START+W]
            y=[gain*v for v in sig[START-delay:START-delay+W]]
            result[f'{name}@{gain:g}']=classify(measures(x,y),bg)
    l,r=gen(seed,True);same=list(zip(l,r));b=room(l,r)
    result['rank_deficient@1']=classify(measures(same[START:START+W],b[START:START+W]),0.0)
    return result

def run():
    counts={};pairs=Counter()
    for seed in range(4200,4200+COUNT):
        rows=evaluate(seed)
        for key,label in rows.items():counts.setdefault(key,Counter())[label]+=1
        for scenario in ('clean_room','shift_0p5ms_uncompensated','speech_like_only','cut_1ms_both','cut_5ms_both','cut_5ms_plus_speech','clipping'):
            if rows[scenario+'@1']!=rows[scenario+'@0.03']:pairs[scenario]+=1
    return {'seeds':COUNT,'sample_rate':RATE,'window_ms':20,'same_seed_scale_label_changes':dict(pairs),
            'label_counts':{k:{label:v[label] for label in LABELS if v[label]} for k,v in sorted(counts.items())},
            'interpretation':'Generated observations only. Labels do not identify cause. 0.03 and 1.0 are arbitrary digital gains, not SPL or this Deck calibration.'}
if __name__=='__main__':print(json.dumps(run(),indent=2,sort_keys=True))
