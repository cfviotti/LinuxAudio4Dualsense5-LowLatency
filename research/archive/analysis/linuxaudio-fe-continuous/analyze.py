#!/usr/bin/env python3
"""Offline source lineage and paired controls for one continuous FE B trial.

Run in the existing networkless NumPy container with read-only mounts. This
never contacts Windows, plays sound, or opens a controller device.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "analysis/neo-analog-lineage"))
sys.path.insert(0, str(ROOT / "analysis/windows-b-fanout"))
sys.path.insert(0, str(ROOT / "analysis/windows-b-host-monitor"))
sys.path.insert(0, str(HERE))
import trace  # noqa: E402
import b_diagnostics  # noqa: E402
import host_analyze  # noqa: E402
import source  # noqa: E402
import numpy as np  # noqa: E402


def analyze(original: Path, analog: Path, host: Path) -> dict:
    if hashlib.sha256(original.read_bytes()).hexdigest() != source.PINNED_WAV_SHA256:
        raise ValueError("original source WAV differs from pinned offline fixture")
    pcm_digest = source.PINNED_PCM_SHA256
    rate, src, src_right = trace.audio.read_stereo(original)
    analog_rate, edge, deck = trace.audio.read_stereo(analog)
    if rate != 48000 or analog_rate != rate or not 29.5 <= len(deck) / rate <= 30:
        raise ValueError("continuous source or B analog has unexpected rate/duration")
    if np.max(np.abs(src_right)) > .001 or np.sqrt(np.mean(src[3*rate:4*rate]**2)) < .005:
        raise ValueError("expected left-only active nonperiodic fixture")
    count = rate // 2
    coarse_deck = trace._lag(src, deck, rate, 5*rate, count,
                             round(2.5*rate), round(2.5*rate))
    coarse_edge = trace._lag(src, edge, rate, 5*rate, count,
                             round(2.5*rate), round(2.5*rate))
    reversed_control = {"deck_unique_match": trace._lag(src[::-1], deck, rate,
        5*rate, count, round(2.5*rate), round(2.5*rate)) is not None,
        "edge_unique_match": trace._lag(src[::-1], edge, rate,
        5*rate, count, round(2.5*rate), round(2.5*rate)) is not None}
    if coarse_deck is None or coarse_edge is None or not -100 <= coarse_edge[0]-coarse_deck[0] <= 250:
        raise ValueError("source not uniquely located in both B channels")
    center = round(coarse_deck[0] * rate / 1000)
    rows = []
    for half in range(5, 44):  # source t=2.5..21.5 s, inside 20 s active segment
        start = half * count
        found_deck = trace._lag(src, deck, rate, start, count, center, rate // 4)
        found_edge = trace._lag(src, edge, rate, start, count, center, rate // 4)
        if found_deck is None or found_edge is None:
            continue
        rows.append({"source_time_s": half / 2,
                     "deck_offset_ms": round(found_deck[0], 3),
                     "edge_offset_ms": round(found_edge[0], 3),
                     "deck_abs_correlation": round(found_deck[1], 4),
                     "edge_abs_correlation": round(found_edge[1], 4),
                     "relative_ms": round(found_edge[0]-found_deck[0], 3)})
    if len(rows) < 32:
        raise ValueError("too few unique active source-to-analog matches")
    jumps = []
    for before, after in zip(rows, rows[1:]):
        deck_change = after["deck_offset_ms"] - before["deck_offset_ms"]
        edge_change = after["edge_offset_ms"] - before["edge_offset_ms"]
        if abs(edge_change - deck_change) > 2:
            jumps.append({"source_time_from_s": before["source_time_s"],
                          "source_time_to_s": after["source_time_s"],
                          "deck_change_ms": round(deck_change, 3),
                          "edge_change_ms": round(edge_change, 3),
                          "relative_change_ms": round(edge_change-deck_change, 3),
                          "edge_correlation_before": before["edge_abs_correlation"],
                          "edge_correlation_after": after["edge_abs_correlation"]})
    diagnostics = b_diagnostics.scan(deck, edge, rate)
    host_control = host_analyze.analyze(host)
    deck_values = np.array([row["deck_offset_ms"] for row in rows])
    edge_values = np.array([row["edge_offset_ms"] for row in rows])
    return {"status": "source_matched_offline", "source_pcm_sha256": pcm_digest,
            "analog_wav_sha256": hashlib.sha256(analog.read_bytes()).hexdigest(),
            "host_wav_sha256": hashlib.sha256(host.read_bytes()).hexdigest(),
            "mapping": "Windows R = Deck left, Windows L = Edge left; prior solo checks required",
            "accepted_half_second_source_windows": len(rows),
            "source_to_deck_offset_span_ms": round(float(np.ptp(deck_values)), 3),
            "source_to_edge_offset_span_ms": round(float(np.ptp(edge_values)), 3),
            "minimum_deck_abs_correlation": min(r["deck_abs_correlation"] for r in rows),
            "minimum_edge_abs_correlation": min(r["edge_abs_correlation"] for r in rows),
            "source_lineage_jumps_over_2ms": jumps,
            "reversed_source_negative_control": reversed_control,
            "analog_relative": diagnostics,
            "paired_host_monitor": host_control,
            "limits": "Source offsets include recorder start, DAC/ADC paths and cable group delay; interpret within-file changes only. Source lineage localizes a changing capture branch, not a sender, radio or controller cause. Five-millisecond energy screens are candidates, not ear-confirmed crackles. This trial alone does not establish gamepad input or reconnect reliability."}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("analog", type=Path)
    parser.add_argument("host", type=Path)
    args = parser.parse_args()
    print(json.dumps(analyze(args.source, args.analog, args.host), indent=2))


if __name__ == "__main__":
    main()
