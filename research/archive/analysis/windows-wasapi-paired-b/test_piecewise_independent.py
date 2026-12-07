#!/usr/bin/env python3
"""Independent source-only counterexamples for the 5-ms B classification.

These tests do not read real B recordings or operate audio hardware. A source
recovered outside the reviewed search range proves that a narrow low-energy
label must never be interpreted as proven source loss.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

import numpy as np

SOURCE = Path(__file__).with_name("piecewise_short_loss.py")
spec = importlib.util.spec_from_file_location("piecewise_independent_source", SOURCE)
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


class IndependentPiecewiseLimits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sr, rate = 48000, 44100
        source = np.zeros(16 * sr)
        white = np.random.default_rng(92031).normal(size=12 * sr)
        kernel = np.hanning(31)
        kernel /= kernel.sum()
        source[2 * sr:14 * sr] = .06 * np.convolve(white, kernel, mode="same")
        mapped = review.lineage.resample_source(source, sr, rate)
        deck = np.zeros(22 * rate)
        edge = np.zeros(22 * rate)
        deck_at = round(1.3 * rate)
        edge_at = deck_at + round(.037 * rate)
        deck[deck_at:deck_at + len(mapped)] = -.8 * mapped
        edge[edge_at:edge_at + len(mapped)] = .7 * mapped
        host = np.zeros(18 * sr)
        host_at = 28160
        host[host_at:host_at + len(source)] = source
        cls.source, cls.zero = source, np.zeros_like(source)
        cls.deck, cls.edge, cls.host = deck, edge, host
        cls.mapped, cls.rate, cls.edge_at = mapped, rate, edge_at

    def test_exact_source_relocated_35ms_can_receive_low_energy_label(self):
        rate = self.rate
        edge = self.edge.copy()
        start = self.edge_at + round(6.3 * rate)
        length, shift = round(.012 * rate), round(.035 * rate)
        piece = edge[start:start + length].copy()
        edge[start:start + length] = 0
        edge[start + shift:start + shift + length] = piece

        captured = []
        original_intervals = review._intervals
        def collect(rows, *args):
            captured.extend(rows)
            return original_intervals(rows, *args)
        review._intervals = collect
        try:
            result = review.analyze_arrays(self.source, self.zero, 48000,
                self.deck, edge, rate, self.host, self.host,
                alignment_margin_ms=2.0)
        finally:
            review._intervals = original_intervals
        self.assertGreater(result["class_counts"]["persistent_low_energy"], 0)
        low = next(row for row in captured if row["class"] == "persistent_low_energy"
                   and 6.27 <= row["source_time_s"] <= 6.35)

        coarse = review.lineage.trace_arrays(self.source, self.zero, 48000,
                                              self.deck, edge, rate)
        local = review._local_offsets(self.mapped, self.deck, edge, rate, coarse)
        median_deck = round(float(np.median([row["deck"][0] for row in local.values()
                                             if row["deck"] is not None])))
        center = round(coarse["rows"][0]["edge_offset_ms"] * rate / 1000)
        source_start = low["start"] - median_deck
        width = round(rate * .005)
        source_piece = self.mapped[source_start:source_start + width]
        self.assertIsNone(review._short_source_match(source_piece, edge, source_start,
                                                      center, rate))
        limit = round(.1 * rate)
        begin = source_start + center - limit
        search = edge[begin:begin + width + 2 * limit]
        found = review.diagnostics.audio.best_lag(source_piece, search, limit,
                                                   min_score=.9, ambiguity_ratio=1.05)
        self.assertIsNotNone(found)
        self.assertGreater(abs(found[1]), .99)
        self.assertAlmostEqual(found[0] * 1000 / rate, 35, delta=1)
        self.assertIsNone(review.diagnostics.audio.best_lag(source_piece[::-1], search,
            limit, min_score=.9, ambiguity_ratio=1.05))

    def test_wider_energy_window_can_find_unrelated_audio(self):
        rate = self.rate
        start = round(6.3 * rate)
        piece = self.mapped[start:start + round(.005 * rate)]
        unrelated = self.mapped[start + round(.08 * rate):
                                start + round(.08 * rate) + len(piece)]
        edge = np.zeros(round(.03 * rate) + len(piece))
        center = round(.01 * rate)
        edge[center + round(.007 * rate):center + round(.007 * rate) + len(piece)] = unrelated
        narrow = max(review.diagnostics.rms(edge[center + offset:
                                                center + offset + len(piece)])
                     for offset in range(-round(.002 * rate), round(.002 * rate) + 1))
        wide = max(review.diagnostics.rms(edge[center + offset:
                                              center + offset + len(piece)])
                   for offset in range(-round(.005 * rate), round(.005 * rate) + 1))
        self.assertLess(narrow, .1 * wide)
        self.assertLess(review._correlation(piece, unrelated), .5)


if __name__ == "__main__":
    unittest.main()
