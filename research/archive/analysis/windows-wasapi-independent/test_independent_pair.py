#!/usr/bin/env python3
"""Generated signal controls for the independent paired-capture primitives."""
import unittest

import numpy as np

from independent_pair import best, zero_runs


class SignalChecks(unittest.TestCase):
    def test_delay_polarity_and_reversed_negative(self) -> None:
        rng = np.random.default_rng(6124)
        source = rng.normal(size=4096)
        delayed = np.zeros(12000)
        delayed[1733:1733 + len(source)] = -0.13 * source
        at, score = best(source, delayed, 0, len(delayed) - len(source))
        _, reversed_score = best(source[::-1], delayed, 0, len(delayed) - len(source))
        self.assertEqual(at, 1733)
        self.assertLess(score, -0.999)
        self.assertLess(abs(reversed_score), 0.12)
        self.assertGreater(abs(score), 8 * abs(reversed_score))

    def test_shared_inserted_zero_run(self) -> None:
        rng = np.random.default_rng(6125)
        source = rng.integers(-1000, 1000, 10000, dtype=np.int16)
        source[source == 0] = 1
        host = np.r_[source[:4000], np.zeros(256, dtype=np.int16), source[4000:]]
        self.assertIn((4000, 256), zero_runs(host, 1000, 9000, 64))
        self.assertTrue(np.array_equal(host[3000:4000], source[3000:4000]))
        self.assertTrue(np.array_equal(host[4256:5256], source[4000:5000]))


if __name__ == "__main__":
    unittest.main()
