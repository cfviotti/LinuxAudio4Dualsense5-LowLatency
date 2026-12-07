"""Sampled graph fence: sole player-to-Neo stereo route, not exclusive HID."""
from graph_check import analyze as original_analyze
_recorder_pid=None
_recorder_process=None
_player_pid=None

def bind_recorder_pid(pid):
    global _recorder_pid
    if type(pid) is not int or pid<=0:raise RuntimeError('owned recorder PID unavailable')
    _recorder_pid=pid

def bind_recorder_process(process):
    global _recorder_process
    bind_recorder_pid(getattr(process,'pid',None))
    if not callable(getattr(process,'poll',None)):raise RuntimeError('owned recorder liveness unavailable')
    _recorder_process=process

def recorder_alive():
    try:return _recorder_process is not None and _recorder_process.poll() is None
    except Exception:return False

def bind_player_pid(pid):
    global _player_pid
    if type(pid) is not int or pid<=0:raise RuntimeError('owned player PID unavailable')
    _player_pid=pid

def analyze(objects,source_name,sink_name):
    unknown={'source_matches':0,'sink_matches':0,'link_count':0,'active_links':0,
             'channel_pairs':[],'stereo_graph_verified':False,'route_isolation':'ambiguous'}
    try:
        if not isinstance(objects,list) or any(not isinstance(o,dict) for o in objects):return unknown
        ids=[o.get('id') for o in objects]
        if any(type(i) is not int or i<0 for i in ids) or len(ids)!=len(set(ids)):return unknown
        nodes=[o for o in objects if o.get('type')=='PipeWire:Interface:Node']
        def named(name):return [o for o in nodes if o.get('info',{}).get('props',{}).get('node.name')==name]
        sources,sinks=named(source_name),named(sink_name)
        if len(sources)>1 or len(sinks)>1:return unknown
        if not sources or not sinks:return {**unknown,'route_isolation':'pending'}
        sid,did=sources[0]['id'],sinks[0]['id']
        if sid==did:return unknown
        def owned_by(node,pid):
            props=node.get('info',{}).get('props',{})
            client_id=props.get('client.id') if isinstance(props,dict) else None
            clients=[o for o in objects if o.get('type')=='PipeWire:Interface:Client' and o['id']==client_id]
            if type(client_id) is not int or len(clients)!=1:return False
            client_props=clients[0].get('info',{}).get('props',{})
            return isinstance(client_props,dict) and type(client_props.get('pipewire.sec.pid')) is int and client_props.get('pipewire.sec.pid')==pid
        if _player_pid is None or not owned_by(sources[0],_player_pid):return unknown
        nodeids={o['id'] for o in nodes};ports={}
        for obj in objects:
            if obj.get('type')!='PipeWire:Interface:Port':continue
            info=obj.get('info');props=info.get('props') if isinstance(info,dict) else None
            if not isinstance(props,dict):return unknown
            owner=props.get('node.id');direction=info.get('direction')
            if type(owner) is not int or owner not in nodeids or direction not in ('input','output'):return unknown
            ports[obj['id']]=(owner,direction,props.get('port.name'),props.get('audio.channel'))
        incoming=[];outgoing=[];sink_outgoing=[]
        for obj in objects:
            if obj.get('type')!='PipeWire:Interface:Link':continue
            info=obj.get('info')
            if not isinstance(info,dict):return unknown
            a,b=info.get('output-node-id'),info.get('input-node-id')
            ap,bp=info.get('output-port-id'),info.get('input-port-id')
            if any(type(v) is not int for v in (a,b,ap,bp)):return unknown
            if a not in nodeids or b not in nodeids or ports.get(ap,())[:2]!=(a,'output') or ports.get(bp,())[:2]!=(b,'input'):return unknown
            if b==did:incoming.append(info)
            if a==sid:outgoing.append(info)
            if a==did:sink_outgoing.append(info)
        result=original_analyze(objects,source_name,sink_name)
        if not isinstance(result,dict):return unknown
        recorders=named('edge-four-channel-raw-test')
        if _recorder_pid is None or len(recorders)>1:return unknown
        recid=recorders[0]['id'] if recorders else None
        if recorders and not owned_by(recorders[0],_recorder_pid):return unknown
        expected={('monitor_FL','FL','input_RL','RL'),('monitor_FR','FR','input_RR','RR')}
        monitor_pairs=[]
        for link in sink_outgoing:
            outp=ports[link['output-port-id']];inp=ports[link['input-port-id']]
            monitor_pairs.append((outp[2],outp[3],inp[2],inp[3]))
        monitor_conflict=(len(sink_outgoing)>2 or any(v.get('input-node-id')!=recid for v in sink_outgoing) or
                          any(pair not in expected for pair in monitor_pairs) or len(set(monitor_pairs))!=len(monitor_pairs))
        monitor_ready=(not sink_outgoing or (len(sink_outgoing)==2 and set(monitor_pairs)==expected and
                       all(v.get('state')=='active' for v in sink_outgoing)))
        conflict=(len(incoming)>2 or len(outgoing)>2 or monitor_conflict or
                  any(v.get('output-node-id')!=sid for v in incoming) or
                  any(v.get('input-node-id')!=did for v in outgoing))
        isolated=(len(incoming)==2 and len(outgoing)==2 and monitor_ready and
                  all(v.get('output-node-id')==sid and v.get('input-node-id')==did and v.get('state')=='active' for v in incoming+outgoing))
        verified=result.get('stereo_graph_verified') is True and isolated and not conflict
        result['monitor_links']='none' if not sink_outgoing else 'verified' if monitor_ready and not monitor_conflict else 'unverified'
        result['route_isolation']='verified' if verified else 'conflict' if conflict else 'pending'
        result['stereo_graph_verified']=verified
        return result
    except (KeyError,TypeError,ValueError,AttributeError):return unknown
