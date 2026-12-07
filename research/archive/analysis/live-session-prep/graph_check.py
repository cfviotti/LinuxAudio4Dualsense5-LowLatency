#!/usr/bin/env python3
"""Inspect a PipeWire graph for one named synthetic/real playback stream and sink.

Only reports anonymous counts, stereo-link state and channel pairs. Does not
capture audio or change routing. 'verified' describes graph links, not sound.
"""
import argparse
import json
import subprocess


def analyze(objects, source_name, sink_name):
    nodes = [o for o in objects if o.get('type') == 'PipeWire:Interface:Node']
    def named(name):
        return [o for o in nodes if o.get('info',{}).get('props',{}).get('node.name') == name]
    sources, sinks = named(source_name), named(sink_name)
    result = {'source_matches':len(sources), 'sink_matches':len(sinks), 'link_count':0,
              'active_links':0, 'channel_pairs':[], 'stereo_graph_verified':False}
    if len(sources) != 1 or len(sinks) != 1:
        return result
    ports = {o.get('id'):o.get('info',{}).get('props',{}).get('audio.channel')
             for o in objects if o.get('type') == 'PipeWire:Interface:Port'}
    links = [o.get('info',{}) for o in objects if o.get('type') == 'PipeWire:Interface:Link'
             and o.get('info',{}).get('output-node-id') == sources[0].get('id')
             and o.get('info',{}).get('input-node-id') == sinks[0].get('id')]
    result['link_count'] = len(links)
    result['active_links'] = sum(link.get('state') == 'active' for link in links)
    pairs = [(ports.get(link.get('output-port-id')),ports.get(link.get('input-port-id')))
             for link in links]
    result['channel_pairs'] = [list(pair) for pair in pairs]
    result['stereo_graph_verified'] = (len(links) == 2 and result['active_links'] == 2 and
                                       sorted(pairs, key=str) == [('FL','FL'),('FR','FR')])
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',required=True)
    parser.add_argument('--sink',required=True)
    args=parser.parse_args()
    dump=subprocess.run(['pw-dump'],check=True,capture_output=True,text=True,timeout=4)
    print(json.dumps(analyze(json.loads(dump.stdout),args.source,args.sink),sort_keys=True))


if __name__ == '__main__': main()
