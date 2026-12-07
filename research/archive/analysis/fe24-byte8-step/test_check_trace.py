#!/usr/bin/env python3
"""Closed scalar trace parser checks; no device or audio access."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

MODULE = Path(__file__).with_name('check_trace.py')
spec = importlib.util.spec_from_file_location('byte8_trace', MODULE)
trace = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trace)


class ScalarTraceTest(unittest.TestCase):
    def test_step_sham_and_wrong_byte(self):
        old = trace.FIRST, trace.SECOND
        trace.FIRST, trace.SECOND = 5, 11
        try:
            with tempfile.TemporaryDirectory() as scratch:
                for mode in ('step', 'sham'):
                    path = Path(scratch) / f'{mode}.csv'
                    rows = []
                    for i in range(17):
                        start = 1_000_000_000 + i * 10_000_000
                        byte8 = 33 if mode == 'step' and 5 <= i < 11 else 32
                        rows.append(f'{i},{start},{start+100},270,{start//1000},1,{i%256},{byte8},{i}')
                    path.write_text(','.join(trace.EXPECTED_COLUMNS) + '\n' +
                                    '\n'.join(rows) + '\n# end,rows=17,truncated=0,clock_error=0\n')
                    result = trace.check(path, mode, min_post=5)
                    self.assertEqual(result['reports'], 17)
                    self.assertEqual(result['switch_start_mono_ns']['11'], 1_110_000_000)
                    self.assertEqual(result['switch_end_mono_ns']['11'], 1_110_000_100)
                    if mode == 'step':
                        path.write_text(path.read_text().replace(',33,5\n', ',32,5\n'))
                        with self.assertRaisesRegex(ValueError, 'Wrong byte8'):
                            trace.check(path, mode, min_post=5)
        finally:
            trace.FIRST, trace.SECOND = old


if __name__ == '__main__':
    unittest.main()
