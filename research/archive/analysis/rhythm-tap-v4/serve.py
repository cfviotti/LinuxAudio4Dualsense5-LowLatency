#!/usr/bin/env python3
"""Loopback-only 30-second rhythm tap test; stores aggregates, never raw input."""
import argparse
import json
import math
import os
from pathlib import Path
import select
import statistics
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'analysis/edge-input-observer-press'))
import observer

PERIOD_NS = 416_666_667  # 144 BPM; phase wraps at approximately +/-208 ms
MEASURE_SECONDS = 30
ASSETS = {'/': ('index.html', 'text/html; charset=utf-8'), '/app.js': ('app.js', 'text/javascript; charset=utf-8'), '/style.css': ('style.css', 'text/css; charset=utf-8')}


def summarize(stamps, t0_ns):
    """Nearest-beat signed phase; first press per beat, no input times returned."""
    phases = {}
    duplicate = 0
    for stamp in stamps:
        beat = (stamp - t0_ns + PERIOD_NS // 2) // PERIOD_NS
        if beat < 0: continue
        if beat in phases:
            duplicate += 1
            continue
        phases[beat] = (stamp - (t0_ns + beat * PERIOD_NS)) / 1_000_000
    values = sorted(phases.values())
    if not values: return {'tap_count': 0, 'duplicate_taps': duplicate, 'median_phase_ms': None, 'iqr_ms': None, 'boundary_warning': True}
    median = statistics.median(values)
    lo = values[(len(values)-1)//4]; hi = values[(3*(len(values)-1))//4]
    # Avoid presenting an ordinary median as meaningful across the wrap boundary.
    boundary = abs(median) >= 165 or (values[0] < -165 and values[-1] > 165)
    return {'tap_count': len(values), 'duplicate_taps': duplicate, 'median_phase_ms': round(median,2), 'iqr_ms': round(hi-lo,2), 'boundary_warning': boundary}


class Session:
    def __init__(self, expected, out):
        self.expected, self.out = expected, out
        self.lock = threading.Lock(); self.running = False; self.status = {'state':'idle'}
        self.cancel = threading.Event(); self.thread = None

    def begin(self, route, clock_rtt_ms):
        if route not in ('edge', 'speakers') or isinstance(clock_rtt_ms,bool) or not isinstance(clock_rtt_ms,(int,float)) or not math.isfinite(clock_rtt_ms) or not 0 <= clock_rtt_ms <= 500:
            raise ValueError('invalid route or clock')
        with self.lock:
            if self.running: raise ValueError('round already active')
            d = observer.LinuxDevice()  # O_RDONLY, O_NONBLOCK, no EVIOCGRAB
            if d.name != self.expected:
                d.close(); raise ValueError('selected controller does not match')
            self.cancel.clear(); self.running=True
            t0=time.monotonic_ns()+3_000_000_000
            self.status={'state':'waiting','route_label':route,'taps':0,'warmup':0}
            self.thread=threading.Thread(target=self.collect,args=(d,t0,route,clock_rtt_ms),daemon=True)
            self.thread.start()
            return {'t0_server_ms':t0/1_000_000,'period_ms':PERIOD_NS/1_000_000,'measurement_seconds':MEASURE_SECONDS}

    def collect(self,d,t0,route,clock_rtt_ms):
        stamps=[];reason='completed';deadline=t0+120_000_000_000;first_stamp=None;warmup=0
        try:
            while time.monotonic_ns()<deadline and not self.cancel.is_set():
                ready,_,_=select.select([d.fd],[],[],.1)
                if not ready: continue
                try: batch=d.read_batch()
                except BlockingIOError: continue
                if not batch: reason='device_removed';break
                for sec,usec,kind,code,value in batch:
                    if kind==observer.EV_SYN and code==observer.SYN_DROPPED:
                        reason='input_sync_lost';self.cancel.set();break
                    if kind==observer.EV_KEY and code==observer.BTN_SOUTH and value==1:
                        stamp=sec*1_000_000_000+usec*1000
                        if t0 <= stamp <= deadline and len(stamps)<200:
                            if first_stamp is None and warmup < 4:
                                warmup+=1
                                with self.lock:self.status['warmup']=warmup
                                continue
                            if first_stamp is None:
                                first_stamp=stamp;deadline=stamp+MEASURE_SECONDS*1_000_000_000
                                with self.lock:self.status['state']='running'
                            stamps.append(stamp)
                            with self.lock:self.status['taps']=len(stamps)
            if self.cancel.is_set() and reason=='completed':reason='stopped'
            if first_stamp is None and reason=='completed':reason='no_first_tap'
            if reason=='completed' and not d.stable():reason='identity_changed'
        except (OSError,ValueError):reason='input_unavailable'
        finally:
            d.close()
            row={'state':'complete' if reason=='completed' else 'inconclusive','reason':reason,'route_label':route,
                 'period_ms':PERIOD_NS/1_000_000,'measurement_seconds':MEASURE_SECONDS,
                 'clock_rtt_ms':round(clock_rtt_ms,2),**summarize(stamps,t0)}
            # Only aggregate output is retained; route is a user label, not routing proof.
            with self.lock:
                self.out.write(json.dumps(row,allow_nan=False,separators=(',',':'))+'\n');self.out.flush()
                self.status=row;self.running=False
            print('Round:',row['state'],'route:',route,'taps:',row['tap_count'],'median phase:',row['median_phase_ms'],'ms',flush=True)


def make_handler(s,port):
    host=f'127.0.0.1:{port}'
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def reply(self,code,obj,kind='application/json'):
            data=obj if isinstance(obj,bytes) else json.dumps(obj,allow_nan=False).encode()
            self.send_response(code);self.send_header('Content-Type',kind);self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
        def do_GET(self):
            if self.headers.get('Host')!=host:self.reply(403,{});return
            if self.path=='/clock': self.reply(200,{'server_ms':time.monotonic_ns()/1_000_000});return
            if self.path=='/status':
                with s.lock:row=dict(s.status)
                self.reply(200,row);return
            if self.path not in ASSETS:self.reply(404,{});return
            f,k=ASSETS[self.path];self.reply(200,(HERE/f).read_bytes(),k)
        def do_POST(self):
            if self.headers.get('Host')!=host or self.headers.get('Origin')!='http://'+host or self.headers.get_content_type()!='application/json':self.reply(403,{});return
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 1<=n<=1024:raise ValueError('invalid size')
                body=json.loads(self.rfile.read(n),parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite')))
                if self.path=='/start' and isinstance(body,dict) and set(body)=={'route','clock_rtt_ms'}:result=s.begin(body['route'],body['clock_rtt_ms'])
                elif self.path=='/stop' and body=={}:s.cancel.set();result={'stopping':True}
                else:raise ValueError('invalid action')
                self.reply(200,result)
            except (OSError,ValueError,observer.Inconclusive):self.reply(400,{'error':'Controller unavailable or test could not start.'})
    return Handler


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--event',required=True,help='verified Bluetooth Edge event basename');p.add_argument('--port',type=int,default=8794);p.add_argument('--output',required=True,type=Path);a=p.parse_args()
    if not a.event.startswith('event') or not a.event[5:].isdigit() or not 1024<=a.port<=65535:p.error('invalid selection')
    fd=os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0),0o600)
    with os.fdopen(fd,'w') as out:
        state=Session(a.event,out);server=ThreadingHTTPServer(('127.0.0.1',a.port),make_handler(state,a.port))
        print('READY http://127.0.0.1:%d/'%a.port,flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
        finally:
            state.cancel.set();server.server_close()
            if state.thread is not None:state.thread.join(timeout=2)

if __name__=='__main__':main()
