#!/usr/bin/env python3
"""Read-only source-to-each-output timing lineage for one Windows B WAV.

Use only with the exact, nonrepeating stimulus actually played in that capture.
This does not infer Bluetooth-only or game input-to-ear latency. Source-to-WAV
offset includes unrelated recording start time, so only *within-file changes*
and simultaneous Edge-minus-Deck differences are meaningful.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "loopback-audio"))
import loopback_audio as audio  # noqa: E402
import numpy as np  # noqa: E402


def _lag(source: np.ndarray, target: np.ndarray, rate: int, start: int,
         count: int, center: int, limit: int, *, score: float = .35):
    begin = start + center - limit
    end = begin + count + 2 * limit
    if begin < 0 or end > len(target):
        return None
    result = audio.best_lag(source[start:start + count], target[begin:end], limit,
                            min_score=score, ambiguity_ratio=1.2)
    if result is None:
        return None
    return (center + result[0]) * 1000 / rate, abs(float(result[1]))


def trace(source_path: Path, analog_path: Path, *, deck_channel: str = "right") -> dict:
    rate, source_left, source_right = audio.read_stereo(source_path)
    analog_rate, left, right = audio.read_stereo(analog_path)
    if rate != 48000 or analog_rate != rate or deck_channel not in ("left", "right"):
        raise ValueError("expected 48 kHz stereo source and analog WAV with verified B mapping")
    if not (15.5 <= len(source_left) / rate <= 16.5 and
            20 <= len(left) / rate <= 31):
        raise ValueError("unexpected source or analog duration")
    if np.max(np.abs(source_right)) > .001 or np.sqrt(np.mean(source_left[2*rate:3*rate]**2)) < .005:
        raise ValueError("expected active left-only nonrepeating source")
    deck, edge = (right, left) if deck_channel == "right" else (left, right)
    count = rate // 2
    # Coarse search only selects a capture-start offset; it is not a latency.
    coarse_start = 5 * rate
    coarse_center = round(3.5 * rate)
    coarse_limit = round(2.5 * rate)
    coarse_deck = _lag(source_left, deck, rate, coarse_start, count,
                       coarse_center, coarse_limit)
    coarse_edge = _lag(source_left, edge, rate, coarse_start, count,
                       coarse_center, coarse_limit)
    if (coarse_deck is None or coarse_edge is None or
            not -100 <= coarse_edge[0] - coarse_deck[0] <= 250):
        raise ValueError("source could not be uniquely located in both analog branches")
    center = round(coarse_deck[0] * rate / 1000)
    limit = rate // 4
    rows = []
    for half_seconds in range(5, 28):  # source t=2.5..13.5 s
        start = half_seconds * count
        if np.sqrt(np.mean(source_left[start:start + count]**2)) < .005:
            continue
        found_deck = _lag(source_left, deck, rate, start, count, center, limit)
        found_edge = _lag(source_left, edge, rate, start, count, center, limit)
        if found_deck is None or found_edge is None:
            continue
        rows.append({"source_time_s": half_seconds / 2,
                     "deck_offset_ms": round(found_deck[0], 3),
                     "edge_offset_ms": round(found_edge[0], 3),
                     "deck_abs_correlation": round(found_deck[1], 4),
                     "edge_abs_correlation": round(found_edge[1], 4),
                     "edge_minus_deck_ms": round(found_edge[0] - found_deck[0], 3)})
    if len(rows) < 20:
        raise ValueError("fewer than 20 source-matched half-second windows")
    deck_values = np.array([r["deck_offset_ms"] for r in rows])
    edge_values = np.array([r["edge_offset_ms"] for r in rows])
    delta = np.array([r["edge_minus_deck_ms"] for r in rows])
    jumps = []
    for earlier, later in zip(rows, rows[1:]):
        deck_change = later["deck_offset_ms"] - earlier["deck_offset_ms"]
        edge_change = later["edge_offset_ms"] - earlier["edge_offset_ms"]
        if abs(edge_change - deck_change) > 2:
            jumps.append({"source_time_from_s": earlier["source_time_s"],
                          "source_time_to_s": later["source_time_s"],
                          "deck_change_ms": round(deck_change, 3),
                          "edge_change_ms": round(edge_change, 3),
                          "relative_change_ms": round(edge_change - deck_change, 3),
                          "edge_abs_correlation_before": earlier["edge_abs_correlation"],
                          "edge_abs_correlation_after": later["edge_abs_correlation"]})
    return {
        "status": "source_matched",
        "sample_rate_hz": rate,
        "source_file_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
        "verified_deck_windows_channel": deck_channel,
        "accepted_windows": len(rows),
        "deck_offset_span_ms": round(float(np.ptp(deck_values)), 3),
        "edge_offset_span_ms": round(float(np.ptp(edge_values)), 3),
        "minimum_deck_abs_correlation": round(float(min(r["deck_abs_correlation"] for r in rows)), 4),
        "minimum_edge_abs_correlation": round(float(min(r["edge_abs_correlation"] for r in rows)), 4),
        "edge_minus_deck_median_ms": round(float(np.median(delta)), 3),
        "relative_jumps_over_2ms": jumps,
        "limits": "Offsets include recorder start and analog paths. The test can distinguish a changing Deck reference from a changing Edge/Windows-left branch within the same WAV; it cannot separate Neo, radio, controller DAC, cable, or Windows left input. Half-second windows can miss shorter faults or bias transitions.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("analog", type=Path)
    parser.add_argument("--deck-channel", choices=("left", "right"), required=True)
    args = parser.parse_args()
    print(json.dumps(trace(args.source, args.analog, deck_channel=args.deck_channel), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
