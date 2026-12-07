import json,unittest
from unittest.mock import patch
import compare

def sample(scenario='positive'):
 n={'count':1,'first_intervals_s':[[3.0,3.23]],'total_flagged_s':.23}
 c={'reference':1,'median_lag_ms':120,'accepted_windows':86,'total_windows':86,'near_silent':n}
 summary={'status':'trajectory_available','frames':1200000,'channels':{'1':c,'2':{**c,'reference':2}}}
 message='selected injected encoded-report loss' if scenario=='encoded-loss' else 'generated fake-peer decoded stream'
 out=json.dumps(summary)+'\nPASS: '+message+'\n'
 d={'forwarded_reports':2300,'injected_report_losses':24 if scenario=='encoded-loss' else 0,'sampled_frames':10000,'sampled_underflow_frames':3,'sampled_pipe_bytes':39988,'sampled_stats_span_s':2.0}
 g={'private_capture_frames':1200000,'graph_samples':8,'source':compare.SOURCE,'sink':compare.SINK['vds']}
 return out,'PRIVATE_VDS_DECODED '+json.dumps(d)+'\n'+json.dumps(g)+'\n'
class Checks(unittest.TestCase):
 def test_positive_records_mute_and_underflow(self):
  o,e=sample();r=compare.parse('vds','positive',o,e)
  self.assertEqual(r['channels']['1']['near_silence']['count'],1)
  self.assertEqual(r['bridge_telemetry']['sampled_underflow_frames'],3)
  self.assertEqual(r['outcome'],'summary_completed')
 def test_loss_and_wrong_injection(self):
  o,e=sample('encoded-loss');self.assertEqual(compare.parse('vds','encoded-loss',o,e)['outcome'],'selected_fault_flagged')
  with self.assertRaises(ValueError):compare.parse('vds','encoded-loss',o,e.replace('"injected_report_losses": 24','"injected_report_losses": 0'))
 def test_nonmatching_source_or_inconsistent_counts(self):
  o,e=sample()
  with self.assertRaises(ValueError):compare.parse('vds','positive',o,e.replace(compare.SOURCE,'wrong'))
  with self.assertRaises(ValueError):compare.parse('vds','positive',o.replace('"accepted_windows": 86','"accepted_windows": 87',1),e)
  with self.assertRaises(ValueError):compare.parse('vds','positive',o.replace('"reference": 1','"reference": true',1),e)
 def test_inconsistent_interval_and_empty_telemetry(self):
  o,e=sample()
  with self.assertRaises(ValueError):compare.parse('vds','positive',o.replace('\"total_flagged_s\": 0.23','\"total_flagged_s\": 0',1),e)
  with self.assertRaises(ValueError):compare.parse('vds','positive',o.replace('\"total_windows\": 86','\"total_windows\": 90',1),e)
  with self.assertRaises(ValueError):compare.parse('vds','positive',e and o,e.replace('\"sampled_frames\": 10000','\"sampled_frames\": 0'))
 def test_impossible_pipe_accounting_and_prebuffer(self):
  o,e=sample()
  with self.assertRaisesRegex(ValueError,'accounting'):compare.parse('vds','positive',o,e.replace('39988','40000'))
  neo=e.replace('PRIVATE_VDS_DECODED','PRIVATE_DECODED_BRIDGE').replace(compare.SINK['vds'],compare.SINK['neo'])
  good=neo.replace('\"sampled_stats_span_s\": 2.0','\"sampled_stats_span_s\": 2.0, \"sampled_prebuffer_frames\": 1').replace('39988','39984')
  self.assertEqual(compare.parse('neo','positive',o,good)['outcome'],'summary_completed')
  with self.assertRaisesRegex(ValueError,'accounting'):compare.parse('neo','positive',o,good.replace('39984','39988'))
 def test_zero_duration_not_loss_evidence(self):
  o,e=sample('encoded-loss');o=o.replace('3.23','3.0').replace('0.23','0.0')
  with self.assertRaisesRegex(ValueError,'loss flag missing'):compare.parse('vds','encoded-loss',o,e)
  # A rounded zero-width interval remains reportable in the positive case.
  positive=o.replace('selected injected encoded-report loss','generated fake-peer decoded stream')
  self.assertEqual(compare.parse('vds','positive',positive,e.replace('\"injected_report_losses\": 24','\"injected_report_losses\": 0'))['outcome'],'summary_completed')
 def test_missing_or_duplicate_data(self):
  o,e=sample()
  for out,err in ((o,''),(o+o,e),(o,e+e),('[]\nPASS: generated fake-peer decoded stream\n',e),('{"status":"x","status":"y"}\nPASS: generated fake-peer decoded stream\n',e)):
   with self.assertRaises((ValueError,KeyError)):compare.parse('vds','positive',out,err)
 def test_pins_and_nonzero_exit_preserved(self):
  with patch.object(compare,'pins',side_effect=ValueError('bad pin')):
   self.assertEqual(compare.one('vds','positive')['outcome'],'inconclusive')
  class P:
   pid=123;returncode=7
   def communicate(self,timeout=None):return ('PASS: fake','failed upstream')
  with patch.object(compare,'pins',return_value='/tmp/fixture'),patch.object(compare.subprocess,'Popen',return_value=P()):
   result=compare.one('vds','positive');self.assertEqual(result['outcome'],'failed');self.assertEqual(result['exit_code'],7)
 def test_deeply_nested_summary_is_inconclusive(self):
  class P:
   pid=123;returncode=0
   def communicate(self,timeout=None):return ('['*1200+']'*1200+'\nPASS: generated fake-peer decoded stream\n','')
  with patch.object(compare,'pins',return_value='/tmp/fixture'),patch.object(compare.subprocess,'Popen',return_value=P()):
   self.assertEqual(compare.one('vds','positive')['outcome'],'inconclusive')
 def test_timeout_with_held_pipe_and_exit_race(self):
  class Stream:
   def __init__(self):self.closed=False
   def close(self):self.closed=True
  class P:
   pid=123
   def __init__(self):self.stdout=Stream();self.stderr=Stream()
   def communicate(self,timeout=None):raise compare.subprocess.TimeoutExpired('fixture',timeout)
   def wait(self,timeout=None):raise compare.subprocess.TimeoutExpired('fixture',timeout)
  proc=P()
  with patch.object(compare,'pins',return_value='/tmp/fixture'),patch.object(compare.subprocess,'Popen',return_value=proc),patch.object(compare.os,'killpg',side_effect=ProcessLookupError):
   result=compare.one('vds','positive');self.assertEqual(result['outcome'],'timed_out');self.assertTrue(proc.stdout.closed);self.assertTrue(proc.stderr.closed)
 def test_timeout_remains_non_success(self):
  class P:
   pid=123;calls=0
   def communicate(self,timeout=None):
    self.calls+=1
    if self.calls==1:raise compare.subprocess.TimeoutExpired('fixture',160)
    return ('','')
  with patch.object(compare,'pins',return_value='/tmp/fixture'),patch.object(compare.subprocess,'Popen',return_value=P()),patch.object(compare.os,'killpg') as kill:
   result=compare.one('vds','positive');self.assertEqual(result['outcome'],'timed_out');kill.assert_called_once()
if __name__=='__main__':unittest.main()
