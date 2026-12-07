"""In-memory WAV/pipe controls for the held-start feeder."""
import io,sys,tempfile,threading,unittest,wave
from pathlib import Path
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE))
import held_feed
class Pipe:
 def __init__(self,short=False):self.parts=[];self.closed=False;self.short=short
 def write(self,data):self.parts.append(bytes(data));return len(data)-1 if self.short else len(data)
 def close(self):self.closed=True
class Player:
 def __init__(self,short=False):self.stdin=Pipe(short)
class Tests(unittest.TestCase):
 def wav(self,path):
  with wave.open(str(path),'wb') as f:f.setnchannels(2);f.setsampwidth(2);f.setframerate(48000);f.writeframes(b'\x01\x00\x02\x00'*10000)
 def test_feed_and_idempotent_sanitization(self):
  with tempfile.TemporaryDirectory() as td:
   path=Path(td)/'input.wav';self.wav(path);p=Player();state={'verified_before_feed':True,'feed_started_seconds':1.0,'feeder_finished':False,'feeder_failed':False}
   held_feed.pump(p,path,threading.Event(),threading.Event(),state)
   self.assertEqual(len(b''.join(p.stdin.parts)),40000);self.assertTrue(p.stdin.closed)
   cleaned=held_feed.clean(state);self.assertEqual(cleaned['status'],'verified_before_feed');self.assertEqual(held_feed.clean(cleaned),cleaned)
 def test_cancel_and_short_write_never_pass(self):
  with tempfile.TemporaryDirectory() as td:
   path=Path(td)/'input.wav';self.wav(path)
   for cancel,short in ((True,False),(False,True)):
    e=threading.Event()
    if cancel:e.set()
    p=Player(short);state={'verified_before_feed':True,'feed_started_seconds':1,'feeder_finished':False,'feeder_failed':False}
    held_feed.pump(p,path,e,threading.Event(),state)
    self.assertEqual(held_feed.clean(state)['status'],'unknown');self.assertTrue(state['feeder_failed'])
    if cancel:self.assertFalse(p.stdin.parts)
if __name__=='__main__':unittest.main(verbosity=2)
