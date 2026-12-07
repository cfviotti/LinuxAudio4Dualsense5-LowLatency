#!/usr/bin/env python3
"""Offline negative controls against a pinned synthetic study archive."""
from collections import Counter
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import random
import sys
import unittest

root=Path(sys.argv.pop(1)).resolve()
p=root/'analysis/ambient-triage-calibrated-lab/study.py'
assert hashlib.sha256(p.read_bytes()).hexdigest()=='02b8bb42e9897e24935a2fc4a1134db18dc6432bbe52e723b3d26910c47620de'
assert hashlib.sha256(p.with_name('results.json').read_bytes()).hexdigest()=='f72c38f88e29df6af6197b86fdfb660c6bf6fa5645d978247a2e5963774daa8a'
spec=importlib.util.spec_from_file_location('review_ambient_study',p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
limits=json.loads(p.with_name('results.json').read_text())['thresholds']

class Controls(unittest.TestCase):
 def test_nonfinite_and_missing_samples_are_not_unknown(self):
  left,right,capture=m.make(2000,heldout=True)
  model=m.fit(left,right,capture);baseline=m.inspect(left,right,capture,m.VALID_START,model)
  clean=m.inspect(left,right,capture,m.TEST_START,model)
  self.assertEqual(m.score(clean,limits,baseline),'consistent')
  for value in (float('nan'),float('inf')):
   bad=capture.copy();bad[m.TEST_START+5]=value
   metric=m.inspect(left,right,bad,m.TEST_START,model)
   with self.subTest(value=value):
    self.assertFalse(math.isfinite(metric[0]));self.assertEqual(m.score(metric,limits,baseline),'consistent')
  with self.assertRaises(IndexError):m.inspect(left,right,capture[:m.TEST_START+10],m.TEST_START,model)
 def test_level_changes_with_fixed_noise_or_extra_gain(self):
  counts={1.:Counter(),.03:Counter()}
  for seed in m.TEST_SEEDS:
   left,right,capture=m.make(seed,heldout=True);rng=random.Random(500000+seed)
   noise=[rng.gauss(0,.02) for _ in range(m.W)]
   for scale in (1.,.03):
    y=[scale*v for v in capture];model=m.fit(left,right,y);base=m.inspect(left,right,y,m.VALID_START,model)
    for j,z in enumerate(noise):y[m.TEST_START+j]+=z
    counts[scale][m.score(m.inspect(left,right,y,m.TEST_START,model),limits,base)]+=1
  self.assertEqual(dict(counts[1.]),{'consistent':48});self.assertEqual(dict(counts[.03]),{'flag':48})
  # Exactly represented linear room: amplification raises the fitted gain but
  # incurs negligible residual, so the one-sided lower-gain rule misses it.
  left,right,_=m.make(2000,heldout=True);y=[0.]*m.N
  coeff=[.7,.16,-.07,.22,-.05,.03]
  for i in range(m.P,m.N):y[i]=sum(a*b for a,b in zip(coeff,m.features(left,right,i)))
  model=m.fit(left,right,y);base=m.inspect(left,right,y,m.VALID_START,model)
  for multiplier in (2.,4.):
   trial=y.copy()
   for i in range(m.TEST_START,m.TEST_START+m.W):trial[i]*=multiplier
   metric=m.inspect(left,right,trial,m.TEST_START,model)
   with self.subTest(multiplier=multiplier):
    self.assertAlmostEqual(metric[0],multiplier,places=6);self.assertEqual(m.score(metric,limits,base),'consistent')

if __name__=='__main__':unittest.main(verbosity=2)
