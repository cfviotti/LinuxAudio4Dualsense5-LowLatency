#!/usr/bin/env python3
"""Fabricated traces only: no PipeWire, hardware, or audio."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('trace', Path(__file__).with_name('trace.py'))
trace = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trace)


def sample():
    header = '# direct-callback-v1,request_frames=128,rows=20,overflow=0,failed=0,format_ok=1,signalled=1,expired=0,run_result=0\n'
    columns = ','.join(trace.HEADER) + '\n'
    return header + columns + ''.join(f'{1000+i},0,512,0,512,R,0,512\n' for i in range(20))


class Validation(unittest.TestCase):
    def test_rows_are_validated_before_return(self):
        report = trace.parse(sample(), request=128, include_rows=True)
        self.assertEqual(report['queued_frames'], {'512': 20})
        self.assertEqual(report['successful_rows'][0]['mono_ns'], 1000)
        self.assertEqual(len(report['successful_rows']), 20)
        with self.assertRaises(ValueError):
            trace.parse(sample().replace('1019,0,512,0,512,R,0,512', '1019,0,512,0,512,R,0,128'), include_rows=True)
    def test_fallback_and_unknown(self):
        t = sample().replace('1000,0,512,0,512,R,0,512', '1000,0,512,0,0,T,0,512').replace('1001,0,512,0,512,R,0,512','1001,-5,,0,512,R,0,512')
        r = trace.parse(t, include_rows=True)
        self.assertEqual(r['successful_rows'][0]['selection'], 'T')
        self.assertIsNone(r['successful_rows'][1]['pw_time_size'])
    def test_incomplete_and_false_success_rejected(self):
        for x in [sample().replace('overflow=0','overflow=1'), sample().replace('signalled=1','signalled=0'), sample().replace('format_ok=1','format_ok=0'), sample().replace('rows=20','rows=21'), sample().replace('1001,0,512','999,0,512')]:
            with self.subTest(x=x[:80]), self.assertRaises(ValueError): trace.parse(x)
    def test_empty_is_not_fabricated(self):
        s = sample().replace('rows=20','rows=21') + '1020,-5,,-105,,,,\n'
        self.assertEqual(trace.parse(s)['empty_callbacks'],1)
        with self.assertRaises(ValueError): trace.parse(s.replace('1020,-5,,-105,,,,','1020,-5,,-105,512,,,'))

if __name__ == '__main__': unittest.main()
