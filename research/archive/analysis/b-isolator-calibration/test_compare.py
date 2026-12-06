"""Generated-only guards for the descriptive isolator audit."""
import unittest

import numpy as np

from compare import compare_arrays


RATE = 48000


def fixture():
    rng = np.random.default_rng(17)
    source = np.zeros(16 * RATE)
    white = rng.normal(size=12 * RATE)
    source[2 * RATE:14 * RATE] = np.convolve(white, [0.2, 0.5, 0.3], mode="same") * .04
    pre_l = rng.normal(scale=1e-5, size=22 * RATE)
    post_l = rng.normal(scale=1e-5, size=22 * RATE)
    pre_r = rng.normal(scale=1e-5, size=22 * RATE)
    post_r = rng.normal(scale=1e-5, size=22 * RATE)
    pre_r[2 * RATE:18 * RATE] += .05 * source
    # Extra delay and independent recording start deliberately coexist.
    post_r[3 * RATE + 127:19 * RATE + 127] += .1 * source
    return source, pre_l, pre_r, post_l, post_r


class CompareTests(unittest.TestCase):
    def test_gain_and_unknown_delay(self):
        out = compare_arrays(*fixture())
        self.assertAlmostEqual(out["broadband_rms_delta_db"], 6.02, delta=.04)
        self.assertIsNone(out["isolator_only_delay_ms"])
        self.assertIsNone(out["isolator_only_frequency_response"])
        self.assertTrue(all(x > .9 for x in out["source_match_abs_correlation"]))
        self.assertTrue(all(x < .05 for x in out["reversed_source_max_abs_correlation"]))
        self.assertTrue(all(abs(x - 6.02) < .1 for x in out["band_power_delta_db"].values()))

    def test_wrong_deck_channel_rejected(self):
        source, pre_l, pre_r, post_l, post_r = fixture()
        with self.assertRaises(ValueError):
            compare_arrays(source, pre_r, pre_l, post_r, post_l)

    def test_reversed_source_rejected(self):
        source, pre_l, pre_r, post_l, post_r = fixture()
        with self.assertRaises(ValueError):
            compare_arrays(source[::-1], pre_l, pre_r, post_l, post_r)


if __name__ == "__main__":
    unittest.main()
