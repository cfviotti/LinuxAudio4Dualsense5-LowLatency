#!/usr/bin/env python3
"""Generated offline controls for short loss versus relocated source."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

import numpy as np

MODULE = Path(__file__).with_name("piecewise_short_loss.py")
spec = importlib.util.spec_from_file_location("wasapi_piecewise_loss", MODULE)
assert spec and spec.loader
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


class PiecewiseShortLossTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sr, cr = 48000, 44100
        source = np.zeros(16 * sr)
        white = np.random.default_rng(7183).normal(size=12 * sr)
        kernel = np.hanning(31)
        kernel /= kernel.sum()
        source[2 * sr:14 * sr] = .06 * np.convolve(white, kernel, mode="same")
        mapped = review.lineage.resample_source(source, sr, cr)
        deck = np.zeros(22 * cr)
        edge = np.zeros(22 * cr)
        deck_at = round(1.3 * cr)
        edge_at = deck_at + round(.037 * cr)
        deck[deck_at:deck_at + len(mapped)] = -.8 * mapped
        edge[edge_at:edge_at + len(mapped)] = .7 * mapped
        host = np.zeros(18 * sr)
        host_at = 28160
        host[host_at:host_at + len(source)] = source
        cls.source, cls.zero = source, np.zeros_like(source)
        cls.deck, cls.edge, cls.host = deck, edge, host
        cls.edge_at = edge_at

    def test_clean_generated_control_has_no_candidate(self):
        result = review.analyze_arrays(self.source, self.zero, 48000,
                                       self.deck, self.edge, 44100,
                                       self.host, self.host)
        self.assertEqual(result["original_candidate_slices"], 0)
        self.assertTrue(result["original_intervals_replayed"])
        self.assertEqual(result["reversed_source_matches"], 0)

    def test_inserted_edge_mute_survives_timing_bracket(self):
        edge = self.edge.copy()
        start = self.edge_at + round(6.3 * 44100)
        edge[start:start + round(.012 * 44100)] = 0
        result = review.analyze_arrays(self.source, self.zero, 48000,
                                       self.deck, edge, 44100,
                                       self.host, self.host)
        self.assertGreater(result["original_candidate_slices"], 0)
        self.assertGreater(result["class_counts"]["persistent_low_energy"], 0)
        self.assertTrue(result["original_intervals_replayed"])
        self.assertEqual(result["five_ms_source_searches"], result["original_candidate_slices"])
        self.assertEqual(result["reversed_five_ms_source_matches"], 0)

    def test_exact_relocated_short_slice_beats_reversed_control(self):
        rate = 44100
        piece = self.edge[round(self.edge_at + 5 * rate):round(self.edge_at + 5 * rate) +
                          round(rate * .005)]
        source_start, center, shift = 10000, 5000, 300
        target = np.zeros(30000)
        target[source_start + center + shift:source_start + center + shift + len(piece)] = piece
        found = review._short_source_match(piece, target, source_start, center, rate)
        self.assertIsNotNone(found)
        self.assertEqual(found[0], center + shift)
        self.assertGreater(found[1], .99)
        self.assertIsNone(review._short_source_match(piece[::-1], target,
                                                     source_start, center, rate))


if __name__ == "__main__":
    unittest.main()
