import json, struct, subprocess, sys, unittest
from pathlib import Path

SCRIPT=Path(__file__).with_name('scrub_stream.py')
EPOCH=0x00E03AB44A676000
HEADER=struct.pack('>8sII',b'btsnoop\0',1,2001)

def record(op, body, *, index=0, drops=0):
    return struct.pack('>IIIIQ',len(body),len(body),(index<<16)|op,drops,EPOCH+1000000)+body

def execute(*rows):
    return subprocess.run([sys.executable,'-I','-B',str(SCRIPT)], input=HEADER+b''.join(rows),
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3)

class ReducerTest(unittest.TestCase):
    def test_unique_and_private(self):
        acl=record(4,struct.pack('<HH',0x42,7)+b'private')
        mode=record(3,b'\x14\x06'+struct.pack('<BHBH',0,0x42,2,32))
        r=execute(acl,mode); self.assertEqual(r.returncode,0)
        value=json.loads(r.stdout);self.assertEqual(value['mode_events_for_single_handle'][0]['mode'],2)
        self.assertEqual(value['initial_mode'],'unknown')
        self.assertIn('unverified',value['target_attribution'])
        self.assertNotIn(b'private',r.stdout+r.stderr);self.assertNotIn(b'66',r.stdout+r.stderr)
    def test_multihandle_refuses_target(self):
        r=execute(record(4,struct.pack('<HH',1,0)),record(4,struct.pack('<HH',2,0)),
                  record(3,b'\x14\x06'+struct.pack('<BHBH',0,1,2,32)))
        value=json.loads(r.stdout);self.assertIsNone(value['mode_events_for_single_handle'])
        self.assertEqual(value['target_attribution'],'unknown')
    def test_no_event_is_not_known_active(self):
        value=json.loads(execute(record(4,struct.pack('<HH',1,0))).stdout)
        self.assertEqual(value['initial_mode'],'unknown');self.assertEqual(value['mode_events_for_single_handle'],[])
    def test_reported_drop_and_wrong_adapter(self):
        value=json.loads(execute(record(4,struct.pack('<HH',1,0),drops=1),
                                 record(3,b'\x14\x06'+struct.pack('<BHBH',0,1,2,32),index=1)).stdout)
        self.assertTrue(value['reported_drops_nonzero']);self.assertEqual(value['mode_events_for_single_handle'],[])
    def test_truncated_or_bad_mode_refuses(self):
        bad=record(3,b'\x14\x05'+bytes(5))
        for data in (bad,bad[:-1]):
            r=execute(data);self.assertEqual(r.returncode,2);self.assertEqual(json.loads(r.stdout)['status'],'invalid_stream')
    def test_zero_arguments(self):
        r=subprocess.run([sys.executable,'-I','-B',str(SCRIPT),'--untrusted'],input=HEADER,
                         stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3)
        self.assertNotEqual(r.returncode,0)

if __name__=='__main__': unittest.main()
