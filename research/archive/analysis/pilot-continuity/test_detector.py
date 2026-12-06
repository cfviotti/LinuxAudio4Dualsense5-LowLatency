import unittest
import numpy as np
from detector import scan,event_summary,background_summary

R=8000;N=3*R;EVENT=(2*R,2*R+160)
class PilotDetector(unittest.TestCase):
    def setUp(self):
        rng=np.random.default_rng(91)
        self.a=rng.normal(0,.02,N);self.b=rng.normal(0,.02,N)
        self.clean=.5*self.a-.5*self.b
    def runscan(self,mic,noise=0):
        return scan(self.a,self.b,mic,noise,rate=R)
    def test_full_mute_is_flagged_in_clean_synthetic_case(self):
        m=self.clean.copy();m[EVENT[0]:EVENT[1]]=0
        self.assertEqual(event_summary(self.runscan(m),EVENT,R)['state'],'flagged')
    def test_clean_is_not_flagged_without_noise(self):
        result=self.runscan(self.clean)
        self.assertEqual(event_summary(result,EVENT,R)['state'],'not_flagged')
        self.assertEqual(background_summary(result,R)['clusters'],0)
    def test_sign_inverted_event_is_an_energy_detector_blind_spot(self):
        m=self.clean.copy();m[EVENT[0]:EVENT[1]] *= -1
        # Squared energy is unchanged even though every event sample changed.
        self.assertEqual(event_summary(self.runscan(m),EVENT,R)['state'],'not_flagged')
    def test_high_off_noise_produces_unknown_not_clean(self):
        result=self.runscan(self.clean,noise=1)
        self.assertEqual(event_summary(result,EVENT,R)['state'],'unknown')
        self.assertEqual(background_summary(result,R)['known_seconds'],0)
    def test_missing_pilot_is_unknown(self):
        result=self.runscan(np.zeros(N))
        self.assertEqual(result['reason'],'weak_fit')
        self.assertEqual(event_summary(result,EVENT,R)['state'],'unknown')
    def test_identical_references_are_unknown(self):
        result=scan(self.a,self.a,self.clean,0,rate=R)
        self.assertEqual(result['reason'],'singular_fit')
    def test_rejects_nonfinite_data(self):
        m=self.clean.copy();m[10]=float('nan')
        with self.assertRaises(ValueError):self.runscan(m)
    def test_event_with_insufficient_windows_is_unknown(self):
        result=self.runscan(self.clean)
        result['known'][:]=False
        self.assertEqual(event_summary(result,EVENT,R)['state'],'unknown')
if __name__=='__main__':unittest.main()
