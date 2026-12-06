"""Frozen generated-audio sweep; never reads hardware or writes raw samples."""
from collections import Counter
import json
from pathlib import Path
import sys
import numpy as np
from detector import scan,event_summary,background_summary

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'loopback-audio'))
from test_loopback_audio import opus_stereo_roundtrip
RATE=48000;N=4*RATE;DELAY=7200;START=2*RATE
SEEDS=(251,503,977,1709)
MIXES=((.5,-.5),(.8,.2),(.15,-.85))
NOISES=(.002,.01,.03)
CASES=('clean','content_only','pilot_only','whole_1ms','whole_5ms','whole_20ms',
       'mix_flip','noise_spike')

def band(x,lo,hi):
    hz=np.fft.rfftfreq(len(x),1/RATE)
    return np.fft.irfft(np.fft.rfft(x)*((hz>=lo)&(hz<=hi)),len(x))
def target_rms(x,rms):return x*(rms/np.sqrt(np.mean(x*x)))

def run():
    rows=[]
    for seed in SEEDS:
        rng=np.random.default_rng(seed)
        content=[target_rms(band(rng.normal(size=N),300,2500),.10) for _ in range(2)]
        pilot=[target_rms(band(rng.normal(size=N),4000,7000),.02) for _ in range(2)]
        for p in pilot:p[:RATE//2]=0
        encodes={}
        for source_case in ('clean','content_only','pilot_only'):
            c=[v.copy() for v in content];p=[v.copy() for v in pilot]
            if source_case=='content_only':
                for v in c:v[START:START+960]=0
            elif source_case=='pilot_only':
                for v in p:v[START:START+960]=0
            signal=np.stack([c[i]+p[i] for i in range(2)],axis=1)
            peak=float(np.max(np.abs(signal)))
            if peak>.8:raise ValueError('synthetic source peak exceeds bound')
            encoded,lookahead=opus_stereo_roundtrip(signal[:,0],signal[:,1])
            encodes[source_case]=(encoded,lookahead,peak)
        for mixidx,(a,b) in enumerate(MIXES):
            for noiseidx,noise_rms in enumerate(NOISES):
                noise=np.random.default_rng(seed+10000*noiseidx).normal(0,noise_rms,N)
                for case in CASES:
                    source_case=case if case in ('content_only','pilot_only') else 'clean'
                    encoded,lookahead,peak=encodes[source_case];lag=DELAY+lookahead
                    signal=a*encoded[:,0]+b*encoded[:,1]
                    recording=np.r_[np.zeros(DELAY),signal[:-DELAY]]+noise
                    dur_ms=int(case.split('_')[1][:-2]) if case.startswith('whole_') else 20
                    q=START+lag;end=q+round(dur_ms*RATE/1000)
                    if case.startswith('whole_'):recording[q:end]=noise[q:end]
                    elif case=='mix_flip':
                        # At the event, keep both channels but invert one weight.
                        recording[q:end]-=2*b*encoded[START+lookahead:START+lookahead+(end-q),1]
                    elif case=='noise_spike':recording[q:end]+=4*noise[q:end]
                    filtered=band(recording,4000,7000)[lag:]
                    left=pilot[0][:len(filtered)];right=pilot[1][:len(filtered)]
                    off=filtered[round(.1*RATE):round(.4*RATE)]
                    noise_energy=float(np.mean(off*off))
                    result=scan(left,right,filtered,noise_energy)
                    outcome=event_summary(result,(START,START+round(dur_ms*RATE/1000)))
                    bg=background_summary(result)
                    rows.append({'seed':seed,'mix':[a,b],'noise_rms':noise_rms,'case':case,
                      'sample_peak':round(peak,4),'detector_status':result['status'],
                      'detector_reason':result['reason'],'fit_correlation':round(result.get('fit_correlation',0),4),
                      'outcome':outcome,'background':bg})
    summary={}
    for case in CASES:
        selected=[r for r in rows if r['case']==case]
        counts=Counter(r['outcome']['state'] for r in selected)
        known_seconds=sum(r['background']['known_seconds'] for r in selected)
        clusters=sum(r['background']['clusters'] for r in selected)
        summary[case]={'cases':len(selected),'event_outcomes':dict(counts),
                       'background_known_seconds':round(known_seconds,4),'background_clusters':clusters,
                       'background_clusters_per_known_second':round(clusters/known_seconds,3) if known_seconds else None}
    return {'scope':'Generated source, Opus codec, simulated mix/noise. No microphone, physical hardware or RF.',
      'preregistered':'dc86d6f plus 44b6e8c; unchanged frozen parameters.',
      'limits':'Ideal noncausal FFT band filter; synthetic oracle lag; repeated seeds/noise and paired cases; short events and adjacent windows not independent; cannot estimate physical accuracy, audible quality or latency.',
      'cases':len(rows),'summary':summary,'rows':rows}
if __name__=='__main__': print(json.dumps(run(),indent=2,allow_nan=False))
