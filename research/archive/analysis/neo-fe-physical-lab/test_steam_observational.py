"""In-memory synthetic process and FD model; never reads host /proc."""
import os
import stat
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import steam_observational as policy

class Entry:
    def __init__(self,name,items=None,dev=None,text=None,error=None,st_dev=1,ino=77):
        self.name=name;self.items=items;self.dev=dev;self.text=text;self.error=error;self.st_dev=st_dev;self.ino=ino
    def __truediv__(self,key): return self.items[key]
    def iterdir(self):
        if self.error: raise self.error
        return iter(self.items.values())
    def stat(self):
        if self.error: raise self.error
        return SimpleNamespace(st_mode=stat.S_IFCHR,st_rdev=self.dev,st_dev=self.st_dev,st_ino=self.ino)
    def read_text(self):
        if self.error: raise self.error
        return self.text

def process(pid,fd,comm='steam',start=44,exe_dev=7,exe_ino=77,access='02'):
    # Parenthesized comm can contain spaces or parentheses; use final delimiter.
    fields=['0']*20;fields[19]=str(start)
    return Entry(str(pid),{'fd':Entry('fd',{str(fd):Entry(str(fd),dev=42)}),
         'fdinfo':Entry('fdinfo',{str(fd):Entry(str(fd),text='flags:\t'+access+'\n')}),
         'stat':Entry('stat',text=f'{pid} (test name) '+' '.join(fields)),
         'exe':Entry('exe',st_dev=exe_dev,ino=exe_ino),'comm':Entry('comm',text=comm+'\n')})

class PolicyTests(unittest.TestCase):
    def expected(self): return {'pid':12,'start':44,'exe_dev':7,'exe_ino':77,'comm':'steam','fd':4,'access':os.O_RDWR}
    def collect(self,pids):
        with patch.object(policy,'Path',return_value=Entry('target',dev=42)):
            return policy.capture('/fake',Entry('proc',{p.name:p for p in pids}))
    def test_known_steam_with_inaccessible_process_remains_explicitly_nonexclusive(self):
        steam=process(12,4); blocked=Entry('99',{'fd':Entry('fd',error=PermissionError())})
        result=policy.evaluate(self.collect([steam,blocked]),self.expected())
        self.assertTrue(result['allow_observation']);self.assertEqual(result['uninspectable_processes'],1)
        self.assertEqual(result['status'],'nonexclusive_steam_observed')
        self.assertIn('Kernel writers',result['limits']);self.assertNotIn("'pid'",str(result))
    def test_holder_loss_reuse_wrong_fd_other_and_readonly_all_fail(self):
        for devices in ([],[process(12,4,start=45)],[process(12,5)],[process(12,4,exe_ino=78)],
                        [process(12,4,access='00')],[process(12,4),process(13,8,comm='other',access='00')]):
            with self.subTest(devices=len(devices)):
                self.assertFalse(policy.evaluate(self.collect(devices),self.expected())['allow_observation'])
    def test_observable_fd_replacement_is_rejected(self):
        class Flapping(Entry):
            def __init__(self): super().__init__('4',dev=42);self.calls=0
            def stat(self):
                self.calls+=1
                return SimpleNamespace(st_mode=stat.S_IFCHR,st_rdev=42,st_dev=1,st_ino=self.calls)
        steam=process(12,4);steam.items['fd'].items['4']=Flapping()
        result=policy.evaluate(self.collect([steam]),self.expected())
        self.assertFalse(result['allow_observation'])
    def test_extra_matching_then_disappearing_is_not_downgraded_to_unseen(self):
        class Flapping(Entry):
            def __init__(self): super().__init__('8',dev=42);self.calls=0
            def stat(self):
                self.calls+=1
                if self.calls>1: raise FileNotFoundError()
                return SimpleNamespace(st_mode=stat.S_IFCHR,st_rdev=42,st_dev=1,st_ino=77)
        other=process(13,8,comm='other');other.items['fd'].items['8']=Flapping()
        snap=self.collect([process(12,4),other])
        self.assertTrue(snap['unstable_matching_fd'])
        self.assertFalse(policy.evaluate(snap,self.expected())['allow_observation'])
    def test_expected_owned_candidate_is_separate_and_exact(self):
        own={'pid':20,'start':50,'exe_dev':8,'exe_ino':80,'comm':'dualsense-neo','fd':6,'access':os.O_RDWR}
        snap=self.collect([process(12,4),process(20,6,comm='dualsense-neo',start=50,exe_dev=8,exe_ino=80)])
        self.assertFalse(policy.evaluate(snap,self.expected())['allow_observation'])
        self.assertTrue(policy.evaluate(snap,self.expected(),own)['allow_observation'])
    def test_monitor_stops_owned_work_on_visible_change(self):
        stop=threading.Event();cancel=threading.Event();stopped=[]
        rc=policy.monitor(lambda:self.collect([]),self.expected(),None,stop,cancel,lambda:(stopped.append(True) or True),interval=.001)
        self.assertEqual(rc,'observed_change_or_unknown');self.assertTrue(cancel.is_set());self.assertEqual(stopped,[True])
    def test_monitor_reports_failed_owned_stop(self):
        stop=threading.Event();cancel=threading.Event()
        def fail(): raise RuntimeError('fake stop failed')
        rc=policy.monitor(lambda:self.collect([]),self.expected(),None,stop,cancel,fail,interval=.001)
        self.assertEqual(rc,'owned_stop_unverified');self.assertTrue(cancel.is_set())
    def test_monitor_times_out_a_blocking_owned_stop(self):
        stop=threading.Event();cancel=threading.Event();release=threading.Event()
        rc=policy.monitor(lambda:self.collect([]),self.expected(),None,stop,cancel,lambda:release.wait(1),interval=.001,operation_timeout=.01)
        release.set()
        self.assertEqual(rc,'owned_stop_unverified');self.assertTrue(cancel.is_set())
    def test_monitor_rejects_false_or_missing_stop_acknowledgment(self):
        for value in (False,None):
            with self.subTest(value=value):
                stop=threading.Event();cancel=threading.Event()
                rc=policy.monitor(lambda:self.collect([]),self.expected(),None,stop,cancel,lambda:value,interval=.001)
                self.assertEqual(rc,'owned_stop_unverified');self.assertTrue(cancel.is_set())
    def test_monitor_fails_closed_if_worker_scheduling_fails(self):
        class CannotStart:
            def __init__(self,**_): pass
            def start(self): raise RuntimeError('synthetic scheduling failure')
        stop=threading.Event();cancel=threading.Event()
        with patch.object(policy.threading,'Thread',CannotStart):
            rc=policy.monitor(lambda:self.collect([]),self.expected(),None,stop,cancel,lambda:True,interval=.001)
        self.assertEqual(rc,'owned_stop_unverified');self.assertTrue(cancel.is_set())

if __name__=='__main__': unittest.main(verbosity=2)
