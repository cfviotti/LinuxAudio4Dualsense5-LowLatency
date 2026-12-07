#!/usr/bin/env python3
"""Sequential generated-only private bridge results; no real audio verdict."""
import hashlib,json,math,os,pathlib,signal,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parents[2]
SOURCE='edge-game-comparison'
CASES=('positive','encoded-loss')
PINS={
'linuxaudio':('fa81286e983c381a04caef14330414aa3cc75a90278ed20d9206afbde4272076','c0590cac48a7337d5d89e213743dfd9fa7e8f7a02638962044568fce4b936149','04809edef4f7ef8d307fbf4cf1bdf748c1f4ee797707f2eb892389809963998f','39dfb376a7d4908b45d7b2ef45a58214cb999df4a5072fb9859b863505ef1a55'),
'neo':('7d268b51bca75269672a691725a2c85fa75e497f6e7305276a309758e3a85ca7','a7c9995c26f34f04f70d1fe5880bdc649ad2b4cf356f5ff96caa1d92284f97e1','201b716a53542105a4aecbcc58059475ac1774e68730385e7ca3fe5328b966b0','39dfb376a7d4908b45d7b2ef45a58214cb999df4a5072fb9859b863505ef1a55'),
'vds':('bf263be4b82085a3bdcfec2d86bc2ccdc32e3eab1754d5754385d240caca39bd','be249bbd4c95542e9701b62ecb565d1f89e6c69fd88d4d126367a1729039338b','3a432e6133adcc5c04aaad1b77ecd6fd95709e12f3bf617691f83859f4547183','afe85748804b0f3c4e1f47bc3ec3ff8810add04300de17d74caf6ef5b7aa6a0b')}
BRIDGE='f6cc55cf397578ba2e1f1509f3cefc385ac189945bb13de021d01202be24ebc3'
ENCODER='228b9e91c9e191cf5004ffc2a6ea297a1e3a2c144fc7f2bef814b5e3536ace0d'
SINK={'linuxaudio':'ds5_edge_research_only','neo':'edge-neo-candidate','vds':'edge-vds-candidate'}

def duplicate_safe(pairs):
 d={}
 for k,v in pairs:
  if k in d:raise ValueError('duplicate JSON key')
  d[k]=v
 return d

def jload(s):return json.loads(s,object_pairs_hook=duplicate_safe,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite JSON')))
def integer(x):return type(x) is int and x>=0
def number(x):return type(x) in (int,float) and math.isfinite(x)

def pins(path):
 lab=ROOT/'analysis'/f'{path}-decoded-capture-lab'
 for name,digest in zip(('run.sh','prepare_variant.py','forward.py','check_bridge.py'),PINS[path]):
  if hashlib.sha256((lab/name).read_bytes()).hexdigest()!=digest:raise ValueError('fixture hash mismatch: '+name)
 if hashlib.sha256((lab/'bridge.c').read_bytes()).hexdigest()!=BRIDGE:raise ValueError('bridge hash mismatch')
 if path=='vds' and hashlib.sha256((lab/'encoder.cpp').read_bytes()).hexdigest()!=ENCODER:raise ValueError('vDS adapter hash mismatch')
 return lab/'run.sh'

def parse(path,scenario,stdout,stderr):
 lines=stdout.splitlines()
 if len(lines)!=2 or not lines[1].startswith('PASS: '):raise ValueError('missing scoped fixture output')
 result=jload(lines[0]);
 if not isinstance(result,dict):raise ValueError('summary is not an object')
 expected='selected injected encoded-report loss' if scenario=='encoded-loss' else 'generated fake-peer decoded stream'
 if expected not in lines[1] or result.get('status')!='trajectory_available' or result.get('frames')!=1200000:raise ValueError('unexpected summary')
 channels={}
 for name in ('1','2'):
  c=result['channels'][name];a=c['accepted_windows'];t=c['total_windows'];q=c['near_silent'];count=q['count'];intervals=q['first_intervals_s']
  if type(c['reference']) is not int or c['reference']!=int(name) or not integer(a) or not integer(t) or t!=86 or not 30<=a<=t or not integer(count) or not isinstance(intervals,list):raise ValueError('invalid channel summary')
  previous=0;visible=0.0
  for interval in intervals:
   if not isinstance(interval,list) or len(interval)!=2 or not all(number(v) for v in interval) or not previous<=interval[0]<=interval[1]<=23.01:raise ValueError('invalid interval')
   previous=interval[1];visible+=interval[1]-interval[0]
  total=q['total_flagged_s']
  if len(intervals)!=min(count,5) or not number(total) or not 0<=total<=23.01 or (count==0 and total!=0) or total+0.01<visible or (count<=5 and abs(total-visible)>0.01):raise ValueError('invalid silence summary')
  if scenario=='encoded-loss' and not any(a<b and a<5.5 and b>2.0 for a,b in intervals):raise ValueError('selected loss flag missing')
  channels[name]={'reference':c['reference'],'accepted_windows':a,'total_windows':t,'near_silence':q}
 prefix='PRIVATE_VDS_DECODED ' if path=='vds' else 'PRIVATE_DECODED_BRIDGE '
 telemetry=[jload(line[len(prefix):]) for line in stderr.splitlines() if line.startswith(prefix)]
 graph=[jload(line) for line in stderr.splitlines() if line.startswith('{') and 'private_capture_frames' in line]
 if len(telemetry)!=1 or len(graph)!=1:raise ValueError('missing or duplicate telemetry')
 g=graph[0];d=telemetry[0]
 if g.get('private_capture_frames')!=1200000 or g.get('source')!=SOURCE or g.get('sink')!=SINK[path] or not integer(g.get('graph_samples')) or g['graph_samples']<6:raise ValueError('unexpected graph telemetry')
 for k in ('forwarded_reports','injected_report_losses','sampled_frames','sampled_underflow_frames','sampled_pipe_bytes'):
  if not integer(d.get(k)):raise ValueError('bad bridge telemetry')
 prebuffer=d.get('sampled_prebuffer_frames',0)
 if not integer(prebuffer) or d['sampled_pipe_bytes']+4*(d['sampled_underflow_frames']+prebuffer)>4*d['sampled_frames']:raise ValueError('impossible bridge accounting')
 if d['sampled_frames']<=0 or d['sampled_pipe_bytes']<=0 or d['forwarded_reports']<200 or d['injected_report_losses']!=(24 if scenario=='encoded-loss' else 0) or d['sampled_underflow_frames']>d['sampled_frames'] or not number(d.get('sampled_stats_span_s')) or d['sampled_stats_span_s']<=0:raise ValueError('inconsistent bridge telemetry')
 return {'outcome':'summary_completed' if scenario=='positive' else 'selected_fault_flagged','frames':1200000,'sampled_graph_checks':g['graph_samples'],'bridge_telemetry':d,'channels':channels}

def one(path,scenario):
 result={'path':path,'scenario':scenario,'scope':'handler_only' if path=='vds' else 'research_candidate_with_fake_peer'}
 try:runner=pins(path)
 except (OSError,ValueError) as e:return {**result,'outcome':'inconclusive','reason':str(e)}
 env=os.environ.copy();env.update(ADAPTER_SOURCE=SOURCE,ADAPTER_SCENARIO=scenario)
 env.pop('ADAPTER_SINK',None)
 try:
  p=subprocess.Popen(['bash',str(runner)],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True,text=True,errors='replace')
  try:out,err=p.communicate(timeout=160)
  except subprocess.TimeoutExpired:
   try:os.killpg(p.pid,signal.SIGKILL)
   except ProcessLookupError:pass
   try:p.communicate(timeout=3)
   except subprocess.TimeoutExpired:
    for stream in (p.stdout,p.stderr):
     if stream is not None:stream.close()
    try:p.wait(timeout=3)
    except subprocess.TimeoutExpired:pass
   return {**result,'outcome':'timed_out','reason':'fixture exceeded 160 seconds; nested container cleanup not independently verified'}
 except OSError as e:return {**result,'outcome':'inconclusive','reason':str(e)}
 if p.returncode:return {**result,'outcome':'failed','exit_code':p.returncode,'stderr_tail':err[-3000:]}
 try:return {**result,**parse(path,scenario,out,err)}
 except (AttributeError,KeyError,OverflowError,RecursionError,TypeError,ValueError) as e:return {**result,'outcome':'inconclusive','reason':str(e),'stdout_tail':out[-1500:],'stderr_tail':err[-1500:]}

def main():
 results=[]
 for path in ('linuxaudio','neo','vds'):
  for scenario in CASES:
   print(f'running {path} {scenario}',file=sys.stderr,flush=True)
   result=one(path,scenario);results.append(result)
   print(f"finished {path} {scenario}: {result['outcome']}",file=sys.stderr,flush=True)
 print(json.dumps({'kind':'generated_private_graph_comparison','results':results,'physical_sound':'unknown','physical_latency':'unknown','limits':'No quality ranking, continuous monitoring, graph privacy, controller, radio or PS5 parity claim.'},sort_keys=True,allow_nan=False))
 return 0 if all(x['outcome'] in ('summary_completed','selected_fault_flagged') for x in results) else 1
if __name__=='__main__':sys.exit(main())
