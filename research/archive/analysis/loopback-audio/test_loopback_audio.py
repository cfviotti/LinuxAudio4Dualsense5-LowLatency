import tempfile
import ctypes
import json
import subprocess
import sys
from pathlib import Path
import unittest
import numpy as np
import loopback_audio as a


def opus_roundtrip(signal):
    decoded, lookahead = opus_stereo_roundtrip(signal, signal)
    return decoded[:, 0], lookahead


def opus_stereo_roundtrip(left, right, *, lost_frames=()):
    """Actual libopus stereo 48 kHz/160 kbps CBR; synthetic PCM only."""
    if len(left) != len(right):
        raise ValueError('stereo channel lengths differ')
    lib = ctypes.CDLL("libopus.so.0")
    lib.opus_encoder_create.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
    lib.opus_encoder_create.restype = ctypes.c_void_p
    lib.opus_decoder_create.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
    lib.opus_decoder_create.restype = ctypes.c_void_p
    lib.opus_encoder_ctl.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.opus_encode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int16), ctypes.c_int,
                                ctypes.POINTER(ctypes.c_ubyte), ctypes.c_int]
    lib.opus_decode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_int,
                                ctypes.POINTER(ctypes.c_int16), ctypes.c_int, ctypes.c_int]
    lib.opus_encoder_destroy.argtypes = [ctypes.c_void_p]
    lib.opus_decoder_destroy.argtypes = [ctypes.c_void_p]
    error = ctypes.c_int()
    enc = lib.opus_encoder_create(48000, 2, 2049, ctypes.byref(error))
    if not enc or error.value:
        raise RuntimeError("Opus encoder failed")
    dec = lib.opus_decoder_create(48000, 2, ctypes.byref(error))
    if not dec or error.value:
        lib.opus_encoder_destroy(enc)
        raise RuntimeError("Opus decoder failed")
    try:
        # Request values from opus_defines.h: bitrate, VBR, lookahead.
        assert lib.opus_encoder_ctl(enc, 4002, ctypes.c_int(160000)) == 0
        assert lib.opus_encoder_ctl(enc, 4006, ctypes.c_int(0)) == 0
        lookahead = ctypes.c_int()
        assert lib.opus_encoder_ctl(enc, 4027, ctypes.byref(lookahead)) == 0
        output = []
        for frame, offset in enumerate(range(0, len(left) - 479, 480)):
            block = np.rint(np.column_stack((left[offset:offset+480], right[offset:offset+480]))
                            .reshape(-1) * 32767).astype(np.int16)
            packet = (ctypes.c_ubyte * 1000)()
            n = lib.opus_encode(enc, block.ctypes.data_as(ctypes.POINTER(ctypes.c_int16)), 480, packet, 1000)
            if n != 200:
                raise RuntimeError(f"unexpected Opus packet size {n}")
            decoded = (ctypes.c_int16 * 960)()
            if lib.opus_decode(dec, None if frame in lost_frames else packet,
                               0 if frame in lost_frames else n, decoded, 480, 0) != 480:
                raise RuntimeError("Opus decode failed")
            output.extend(decoded)
        return np.asarray(output, dtype=np.float64).reshape(-1, 2) / 32768, lookahead.value
    finally:
        lib.opus_encoder_destroy(enc)
        lib.opus_decoder_destroy(dec)


class CorrelationTests(unittest.TestCase):
    def test_fft_lag_polarity_and_dc(self):
        rng = np.random.default_rng(4)
        x = rng.normal(size=1000)
        for lag in (-137, 0, 233):
            with self.subTest(lag=lag):
                search = rng.normal(size=2000) * .01
                search[500+lag:500+lag+len(x)] = -.42*x + .2
                found = a.best_lag(x, search, 500)
                self.assertEqual(found[0], lag)
                self.assertLess(found[1], -.99)

    def test_periodic_tone_is_ambiguous(self):
        n = np.arange(1600)
        ref = np.sin(2*np.pi*n[:800]/40)
        self.assertIsNone(a.best_lag(ref, np.sin(2*np.pi*n/40), 400))

    def test_known_delay_gain_polarity_and_quiet_interval(self):
        rate = 48000
        ref = a.stimulus(rate, 7)
        delay = round(.137 * rate)
        dut = np.r_[np.zeros(delay), -.48 * ref[:-delay]]
        dut[round(3.2*rate):round(3.4*rate)] = 0
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.wav"
            a.write_stereo(path, ref, dut, rate)
            loaded_rate, x, y = a.read_stereo(path)
            result = a.analyze(x, y, loaded_rate, calibration_ms=2)
        self.assertAlmostEqual(result["relative_lag_ms"]["median"], 135, delta=.08)
        self.assertGreater(result["median_abs_correlation"], .9)
        self.assertEqual(result["inverted_polarity_fraction"], 1)
        self.assertAlmostEqual(result["median_rms_gain_ratio"], .48, delta=.03)
        intervals = result["near_silent_test_intervals_s"]
        self.assertTrue(any(lo < 3.10 and hi > 3.22 for lo, hi in intervals), intervals)
        self.assertFalse(result["low_similarity_intervals_s"])
        self.assertGreater(result["correlated_windows"], 10)
        self.assertGreater(result["correlation_coverage_fraction"], .5)

    def test_small_continuous_delay_trend(self):
        rate, drift_ppm = 48000, 150
        ref = a.stimulus(rate, 8, seed=99)
        n = np.arange(len(ref))
        src_position = n * (1 - drift_ppm / 1e6) - .08 * rate
        dut = .65 * np.interp(src_position, n, ref, left=0, right=0)
        result = a.analyze(ref, dut, rate)
        self.assertAlmostEqual(result["relative_lag_ms"]["median"], 80.6, delta=.25)
        self.assertAlmostEqual(result["observed_lag_trend_ppm"], drift_ppm, delta=12)

    def test_actual_opus_roundtrip_and_forced_gap(self):
        rate = 48000
        ref = a.stimulus(rate, 7, seed=199)
        decoded, lookahead = opus_roundtrip(ref)
        delay = round(.090 * rate)
        dut = np.r_[np.zeros(delay), decoded[:-delay]] * .6
        dut[round(3.2*rate):round(3.4*rate)] = 0
        result = a.analyze(ref, dut, rate)
        self.assertAlmostEqual(result["relative_lag_ms"]["median"],
                               90 + lookahead / rate * 1000, delta=.1)
        self.assertGreater(result["median_abs_correlation"], .35)
        self.assertTrue(result["near_silent_test_intervals_s"])

    def test_source_skip_changes_lag_and_has_low_similarity(self):
        rate = 48000
        ref = a.stimulus(rate, 7, seed=299)
        delay, skip, at = round(.120*rate), round(.030*rate), round(3.5*rate)
        dut = np.r_[np.zeros(delay), ref[:-delay]] * .6
        dut[at:len(dut)-skip] = dut[at+skip:]
        dut[-skip:] = 0
        result = a.analyze(ref, dut, rate)
        self.assertAlmostEqual(result["relative_lag_ms"]["max"], 120, delta=.1)
        self.assertAlmostEqual(result["relative_lag_ms"]["min"], 90, delta=.1)
        self.assertTrue(result["low_similarity_intervals_s"])

    def test_rejects_uncorrelated_and_silent_inputs(self):
        ref = a.stimulus(48000, 4)
        with self.assertRaisesRegex(ValueError, "insufficient"):
            a.analyze(ref, np.zeros_like(ref), 48000)
        with self.assertRaisesRegex(ValueError, "insufficient"):
            a.analyze(ref, a.stimulus(48000, 4, seed=875), 48000)
        with self.assertRaises(ValueError):
            a.analyze(ref, ref[:-1], 48000)
        with self.assertRaises(ValueError):
            a.stimulus(48000, 1)

    def test_command_line_roundtrip_is_offline(self):
        script = Path(a.__file__)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.wav"
            capture = Path(tmp) / "synthetic-capture.wav"
            subprocess.run([sys.executable, str(script), "generate", str(source), "--seconds", "4"],
                           check=True, capture_output=True, text=True)
            rate, ref, other = a.read_stereo(source)
            np.testing.assert_array_equal(ref, other)
            delay = int(.08 * rate)
            test = np.r_[np.zeros(delay), .75 * ref[:-delay]]
            a.write_stereo(capture, ref, test, rate)
            output = subprocess.run([sys.executable, str(script), "analyze", str(capture)],
                                    check=True, capture_output=True, text=True)
            result = json.loads(output.stdout)
        self.assertAlmostEqual(result["relative_lag_ms"]["median"], 80, delta=.05)
        self.assertIsNone(result["calibration_ms_subtracted"])
        self.assertEqual(result["near_silent_test_intervals_s"], [])


if __name__ == "__main__":
    unittest.main()
