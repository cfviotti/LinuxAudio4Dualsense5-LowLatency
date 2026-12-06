import importlib.util, io, json, unittest
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('rhythm',Path(__file__).with_name('serve.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Summary(unittest.TestCase):
    def test_phase_anchored_to_metronome_not_first_press(self):
        t=4_000_000_000;p=m.PERIOD_NS
        r=m.summarize([t+i*p+80_000_000 for i in range(9,69)],t)
        self.assertEqual((r['tap_count'],r['median_phase_ms'],r['iqr_ms']),(60,80.0,0.0))
        self.assertEqual(m.summarize([t+8*p-60_000_000],t)['median_phase_ms'],-60.0)
    def test_duplicate(self):
        t=4_000_000_000;p=m.PERIOD_NS
        r=m.summarize([t+4*p,t+4*p+20_000_000,t+5*p],t)
        self.assertEqual((r['tap_count'],r['duplicate_taps']),(2,1))
    def test_wrap_boundary(self):
        t=4_000_000_000;p=m.PERIOD_NS
        self.assertTrue(m.summarize([t+4*p-190_000_000,t+5*p+190_000_000],t)['boundary_warning'])
    def test_empty(self):
        self.assertIsNone(m.summarize([],0)['median_phase_ms'])
    def test_fake_collection(self):
        class Device:
            fd=17;closed=False
            def read_batch(self): return [(2,80000,m.observer.EV_KEY,m.observer.BTN_SOUTH,1),(2,496667,m.observer.EV_KEY,m.observer.BTN_SOUTH,1),(2,913334,m.observer.EV_KEY,m.observer.BTN_SOUTH,1),(3,330001,m.observer.EV_KEY,m.observer.BTN_SOUTH,1),(3,746668,m.observer.EV_KEY,m.observer.BTN_SOUTH,1),(4,163335,m.observer.EV_KEY,m.observer.BTN_SOUTH,1)]
            def stable(self): return True
            def close(self): self.closed=True
        out=io.StringIO();s=m.Session('event99',out);s.running=True;s.status={'state':'waiting','taps':0,'warmup':0};d=Device()
        with patch.object(m.time,'monotonic_ns',side_effect=[1,100_000_000_000]),patch.object(m.select,'select',return_value=([17],[],[])):
            s.collect(d,1_000_000_000,'edge',3.0)
        row=json.loads(out.getvalue());self.assertTrue(d.closed);self.assertEqual(row['state'],'complete');self.assertEqual(row['tap_count'],2);self.assertAlmostEqual(row['median_phase_ms'], -170.0, places=1);self.assertNotIn('stamps',row)
if __name__=='__main__':unittest.main()
