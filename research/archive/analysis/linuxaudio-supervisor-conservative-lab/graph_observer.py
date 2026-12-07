"""Test-only conservative graph query; an observer, not a lifecycle fence."""
import json
import subprocess

def inspect(run=subprocess.run):
    try:
        p=run(['pw-dump'],capture_output=True,text=True,timeout=2)
        if p.returncode!=0 or not isinstance(p.stdout,str) or len(p.stdout)>2_000_000:
            return {'state':'unknown','reason':'query_failed'}
        data=json.loads(p.stdout)
        if not isinstance(data,list):return {'state':'unknown','reason':'invalid_graph'}
        matches=0
        for item in data:
            if not isinstance(item,dict) or not isinstance(item.get('type'),str):
                return {'state':'unknown','reason':'invalid_graph'}
            if item['type']!='PipeWire:Interface:Node':continue
            info=item.get('info');props=info.get('props') if isinstance(info,dict) else None
            name=props.get('node.name') if isinstance(props,dict) else None
            if not isinstance(name,str):return {'state':'unknown','reason':'missing_node_identity'}
            if name=='ds5_edge_research_only':matches+=1
        return {'state':'present' if matches else 'absent','matching_nodes':matches}
    except (OSError,subprocess.TimeoutExpired,ValueError,TypeError,RecursionError):
        return {'state':'unknown','reason':'query_failed'}
