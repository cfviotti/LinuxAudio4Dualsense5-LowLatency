"""Validate scalar direct-client witness trace; no audio or device access."""
from collections import Counter
import csv
from io import StringIO
import json
import re
from pathlib import Path

META=re.compile(r'# direct-callback-v1,request_frames=(128|256|1024),rows=(\d+),overflow=(\d+),failed=(\d+),format_ok=(\d+),signalled=(\d+),expired=(\d+),run_result=(-?\d+)\Z')
HEADER=['mono_ns','time_status','pw_time_size','buffer_status','buffer_requested','selection','queue_status','queued_frames']


def parse(text, *, request=None, include_rows=False):
    lines=text.splitlines()
    if len(lines)<3 or not (m:=META.fullmatch(lines[0])):raise ValueError('Missing witness header metadata')
    req,count,overflow,failed,fmt,signalled,expired,ran=map(int,m.groups())
    if request is not None and req!=request:raise ValueError('Witness request differs')
    if (count<20 or count>32768 or overflow or failed or fmt!=1 or signalled!=1 or expired or ran<0):
        raise ValueError('Witness did not terminate cleanly')
    reader=csv.DictReader(StringIO('\n'.join(lines[1:])))
    if reader.fieldnames!=HEADER:raise ValueError('Witness trace columns differ')
    rows=list(reader)
    if len(rows)!=count:raise ValueError('Witness trace row count differs')
    previous=0; success=[]; missing=0
    for row in rows:
        if None in row or any(v is None for v in row.values()):raise ValueError('Malformed CSV row')
        try:
            mono=int(row['mono_ns']);ts=int(row['time_status']);bs=int(row['buffer_status'])
            tsz=int(row['pw_time_size']) if row['pw_time_size'] else None
            reqd=int(row['buffer_requested']) if row['buffer_requested'] else None
            qs=int(row['queue_status']) if row['queue_status'] else None
            queued=int(row['queued_frames']) if row['queued_frames'] else None
        except ValueError:raise ValueError('Malformed numeric field') from None
        if mono<=previous or (ts>=0)!=(tsz is not None) or (tsz is not None and tsz<0):
            raise ValueError('Invalid callback time or time-size availability')
        previous=mono
        if bs == -105:
            if any((reqd is not None,row['selection'],qs is not None,queued is not None)):
                raise ValueError('Empty callback carries fabricated buffer fields')
            missing+=1;continue
        if bs!=0 or reqd is None or reqd<0 or qs!=0 or queued is None or queued<=0:
            raise ValueError('Buffer or queue was not successfully observed')
        selection=row['selection']
        if (reqd>0 and (selection!='R' or queued!=reqd)) or (reqd==0 and
            (selection!='T' or ts<0 or not tsz or queued!=tsz)):
            raise ValueError('Queued frame count is inconsistent or clipped')
        success.append({'mono_ns':mono,'time_status':ts,'pw_time_size':tsz,
                        'buffer_requested':reqd,'selection':selection,'queued_frames':queued})
    if len(success)<20:raise ValueError('Too few successful callbacks')
    hist=lambda values:{str(k):v for k,v in sorted(Counter(values).items())}
    result = {'request_frames':req,'callbacks':count,'successful_callbacks':len(success),'empty_callbacks':missing,
            'first_queued_mono_ns':success[0]['mono_ns'],'last_queued_mono_ns':success[-1]['mono_ns'],
            'duration_s':round((success[-1]['mono_ns']-success[0]['mono_ns'])/1e9,6),
            'buffer_requested':hist(r['buffer_requested'] for r in success),
            'pw_time_size':hist(r['pw_time_size'] for r in success if r['pw_time_size'] is not None),
            'time_unavailable':sum(r['pw_time_size'] is None for r in success),
            'queued_frames':hist(r['queued_frames'] for r in success),
            'scope':'This witness callback, not pw-play, game input or physical audio delivery.'}
    if include_rows:
        result['successful_rows'] = success
    return result

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trace',type=Path);p.add_argument('--request',type=int,choices=(128,256,1024))
    a=p.parse_args();print(json.dumps(parse(a.trace.read_text(),request=a.request),indent=2))
