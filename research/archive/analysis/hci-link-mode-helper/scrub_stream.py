#!/usr/bin/python3 -IB
"""One-shot monitor FIFO reducer. No raw HCI or addresses in output."""
import json, struct, sys
H=struct.Struct('>8sII'); R=struct.Struct('>IIIIQ'); EPOCH=0x00E03AB44A676000

def exact(n):
    b=sys.stdin.buffer.read(n)
    if len(b)!=n: raise ValueError('truncated')
    return b

def main():
    if len(sys.argv)!=1 or H.unpack(exact(H.size))!=(b'btsnoop\0',1,2001): raise ValueError('header')
    handles=set(); modes=[]; count=0; drops=False; first=None; last=None; overflow=False
    while True:
        h=sys.stdin.buffer.read(R.size)
        if not h: break
        if len(h)!=R.size: h+=exact(R.size-len(h))
        original,included,flags,drop,stamp=R.unpack(h);count+=1
        if count>100000 or original>1048576 or included!=original or stamp<EPOCH: raise ValueError('record')
        drops|=bool(drop); first=stamp if first is None else min(first,stamp); last=stamp if last is None else max(last,stamp)
        opcode,index=flags&65535,flags>>16
        if index==0 and opcode==4:
            if included<4: raise ValueError('acl')
            a,l=struct.unpack('<HH',exact(4))
            if l+4!=included: raise ValueError('acl')
            handles.add(a&4095); remain=included-4
        elif index==0 and opcode==3:
            if included<2: raise ValueError('event')
            e,l=exact(2)
            if l!=included-2: raise ValueError('event')
            if e==20:
                if l!=6: raise ValueError('mode')
                status,handle,mode,interval=struct.unpack('<BH BH',exact(6))
                if mode>3 or handle>4095: raise ValueError('mode')
                if len(modes)<64: modes.append((handle,status,mode,interval,stamp))
                else: overflow=True
                remain=0
            else: remain=included-2
        else: remain=included
        while remain:
            n=min(8192,remain);exact(n);remain-=n
    if not count: raise ValueError('empty')
    sole=next(iter(handles)) if len(handles)==1 else None
    events=[{'status':s,'mode':m,'interval_slots':i,'relative_us':t-first} for h,s,m,i,t in modes if h==sole]
    out={'schema':1,'adapter_index':0,'stream_integrity':'framed_complete','record_count':count,'reported_drops_nonzero':drops,'outgoing_handle_count':len(handles),'initial_mode':'unknown','target_attribution':'single_outgoing_handle_unverified_edge' if sole is not None else 'unknown','mode_events_for_single_handle':events if sole is not None else None,'other_mode_events':sum(h!=sole for h,_,_,_,_ in modes),'events_truncated':overflow,'no_drops_does_not_prove_complete_observation':True}
    print(json.dumps(out,separators=(',',':')))
try: main()
except (ValueError,OSError,struct.error):
    print('{"schema":1,"status":"invalid_stream","reason":"record_bounds"}')
    sys.exit(2)
