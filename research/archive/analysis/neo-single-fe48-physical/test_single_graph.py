"""Fabricated graph counterexamples; no live PipeWire access."""
from pathlib import Path
import copy,sys,unittest
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE))
sys.path.insert(0,str(HERE.parent/'live-session-prep'))
import single_graph as guard
guard.bind_recorder_pid(1234)
guard.bind_player_pid(1235)
from graph_check import analyze as old

def node(i,name):return {'id':i,'type':'PipeWire:Interface:Node','info':{'props':{'node.name':name}}}
def port(i,channel,owner,direction,name=None):return {'id':i,'type':'PipeWire:Interface:Port','info':{'direction':direction,'props':{'audio.channel':channel,'node.id':owner,'port.name':name}}}
def link(i,src,dst,sp,dp,state='active'):
 return {'id':i,'type':'PipeWire:Interface:Link','info':{'output-node-id':src,'input-node-id':dst,'output-port-id':sp,'input-port-id':dp,'state':state}}
def base():
 player=node(1,'player');player['info']['props']['client.id']=6
 client={'id':6,'type':'PipeWire:Interface:Client','info':{'props':{'pipewire.sec.pid':1235}}}
 return [player,client,node(2,'neo'),node(3,'other'),port(10,'FL',1,'output'),port(11,'FR',1,'output'),port(20,'FL',2,'input'),port(21,'FR',2,'input'),port(40,'FL',3,'output'),port(41,'FL',3,'input'),port(22,'FL',2,'output','monitor_FL'),port(23,'FR',2,'output','monitor_FR'),
                   link(30,1,2,10,20),link(31,1,2,11,21)]
class TestGraph(unittest.TestCase):
 def test_clean_exact_route_is_accepted(self):
  r=guard.analyze(base(),'player','neo');self.assertTrue(r['stereo_graph_verified']);self.assertEqual(r['route_isolation'],'verified')
 def test_extra_input_and_extra_output_defeat_old_but_not_new(self):
  for extra in (link(32,3,2,40,20),link(32,1,3,10,41),link(32,2,3,22,41),link(32,3,2,40,20,'paused')):
   objects=base()+[extra]
   with self.subTest(extra=extra):
    self.assertTrue(old(objects,'player','neo')['stereo_graph_verified'])
    self.assertFalse(guard.analyze(objects,'player','neo')['stereo_graph_verified']);self.assertEqual(guard.analyze(objects,'player','neo')['route_isolation'],'conflict')
 def test_wrong_player_client_pid_is_ambiguous(self):
  for bad in (9999,True,None):
   objects=base();client=next(o for o in objects if o['id']==6);client['info']['props']['pipewire.sec.pid']=bad
   self.assertEqual(guard.analyze(objects,'player','neo')['route_isolation'],'ambiguous')
 def test_owned_recorder_monitor_links_are_allowed(self):
  rec=node(4,'edge-four-channel-raw-test');rec['info']['props']['client.id']=5
  client={'id':5,'type':'PipeWire:Interface:Client','info':{'props':{'pipewire.sec.pid':1234}}}
  objects=base()+[rec,client,port(50,'RL',4,'input','input_RL'),port(51,'RR',4,'input','input_RR'),
                  link(33,2,4,22,50),link(34,2,4,23,51)]
  result=guard.analyze(objects,'player','neo')
  self.assertTrue(result['stereo_graph_verified']);self.assertEqual(result['monitor_links'],'verified')
  self.assertEqual(guard.analyze(objects[:-1],'player','neo')['route_isolation'],'pending')
  client['info']['props']['pipewire.sec.pid']=9999
  self.assertEqual(guard.analyze(objects,'player','neo')['route_isolation'],'ambiguous')
  client['info']['props']['pipewire.sec.pid']=True
  self.assertEqual(guard.analyze(objects,'player','neo')['route_isolation'],'ambiguous')
 def test_missing_or_ambiguous_links_are_unverified(self):
  variants=[base()[:-1],base()+[node(4,'neo')],base()+[{'id':42,'type':'PipeWire:Interface:Link','info':{}}],base()+[link(32,3,2,10,20)],base()+[port(10,'FR',3,'output')],base()+[node(True,'bad')],[],None]
  for value in variants:
   with self.subTest(value=value):self.assertFalse(guard.analyze(value,'player','neo')['stereo_graph_verified'])
if __name__=='__main__':unittest.main(verbosity=2)
