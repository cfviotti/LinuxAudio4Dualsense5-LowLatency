#!/usr/bin/env python3
"""Offline 48-kHz source to 44.1-kHz paired-WASAPI timing lineage.

The source must be the exact left-only nonperiodic file sent to both paths.
Both Windows input channels share a capture clock. Individual source-to-input
offsets include capture startup and hardware delays; only their difference and
within-file changes can be interpreted. This never opens an audio device.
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


def resample_source(source: np.ndarray, source_rate: int, capture_rate: int) -> np.ndarray:
    """Map source sample timestamps to capture timestamps without added delay.

    The source is already band-limited to 7 kHz, well below 22.05 kHz Nyquist.
    Linear interpolation is adequate for locating broadband correlation peaks;
    it is not a reproduction-quality resampler or a model of either DAC.
    """
    if source_rate != 48000 or capture_rate != 44100:
        raise ValueError("this method is reviewed only for 48 to 44.1 kHz")
    if source.ndim != 1 or len(source) != 16 * source_rate:
        raise ValueError("expected a 16-second mono source")
    positions = np.arange(16 * capture_rate, dtype=np.float64) * source_rate / capture_rate
    return np.interp(positions, np.arange(len(source)), source)


def _lag(source: np.ndarray, target: np.ndarray, rate: int, start: int,
         count: int, center: int, limit: int):
    begin = start + center - limit
    end = begin + count + 2 * limit
    if begin < 0 or end > len(target):
        return None
    result = audio.best_lag(source[start:start + count], target[begin:end], limit,
                            min_score=.35, ambiguity_ratio=1.2)
    if result is None:
        return None
    return center + result[0], float(result[1])


def trace_arrays(source_left: np.ndarray, source_right: np.ndarray, source_rate: int,
                 deck: np.ndarray, edge: np.ndarray, capture_rate: int) -> dict:
    if (source_rate != 48000 or capture_rate != 44100 or len(deck) != len(edge)
            or not 20 <= len(deck) / capture_rate <= 23
            or not np.all(np.isfinite(deck)) or not np.all(np.isfinite(edge))):
        raise ValueError("expected finite paired 44.1-kHz channels of 20 to 23 seconds")
    if (len(source_left) != len(source_right) or
            np.max(np.abs(source_right)) > .001 or
            np.sqrt(np.mean(source_left[2 * source_rate:3 * source_rate] ** 2)) < .005):
        raise ValueError("expected active left-only 48-kHz source")
    source = resample_source(source_left, source_rate, capture_rate)
    rate = capture_rate
    count = rate // 2
    coarse_start, coarse_center, coarse_limit = 5 * rate, round(3.5 * rate), round(2.5 * rate)
    coarse_deck = _lag(source, deck, rate, coarse_start, count, coarse_center, coarse_limit)
    coarse_edge = _lag(source, edge, rate, coarse_start, count, coarse_center, coarse_limit)
    if (coarse_deck is None or coarse_edge is None or
            not -100 <= (coarse_edge[0] - coarse_deck[0]) * 1000 / rate <= 250):
        raise ValueError("source could not be uniquely located in both channels")
    center, limit = coarse_deck[0], rate // 4
    rows = []
    for half_seconds in range(5, 28):  # source t=2.5..13.5 s
        start = half_seconds * count
        if np.sqrt(np.mean(source[start:start + count] ** 2)) < .005:
            continue
        d = _lag(source, deck, rate, start, count, center, limit)
        e = _lag(source, edge, rate, start, count, center, limit)
        if d is None or e is None:
            continue
        rows.append({"source_time_s": half_seconds / 2,
                     "deck_offset_ms": round(d[0] * 1000 / rate, 3),
                     "edge_offset_ms": round(e[0] * 1000 / rate, 3),
                     "deck_correlation": round(d[1], 4),
                     "edge_correlation": round(e[1], 4),
                     "edge_minus_deck_ms": round((e[0] - d[0]) * 1000 / rate, 3)})
    if len(rows) < 20:
        raise ValueError("fewer than 20 source-matched half-second windows")
    # A time-reversed broadband source must fail even when searched around the
    # accepted source location. This checks for a spurious common signal/tone.
    reversed_source = source[::-1]
    reversed_matches = []
    for half_seconds in (8, 16, 24):
        start = half_seconds * count
        for branch in (deck, edge):
            reversed_matches.append(_lag(reversed_source, branch, rate, start,
                                         count, center, limit) is not None)
    if any(reversed_matches):
        raise ValueError("reversed-source negative control unexpectedly matched")
    d_offsets = np.array([r["deck_offset_ms"] for r in rows])
    e_offsets = np.array([r["edge_offset_ms"] for r in rows])
    difference = np.array([r["edge_minus_deck_ms"] for r in rows])
    jumps = []
    for before, after in zip(rows, rows[1:]):
        deck_change = after["deck_offset_ms"] - before["deck_offset_ms"]
        edge_change = after["edge_offset_ms"] - before["edge_offset_ms"]
        if abs(edge_change - deck_change) > 2:
            jumps.append({"source_time_from_s": before["source_time_s"],
                          "source_time_to_s": after["source_time_s"],
                          "deck_change_ms": round(deck_change, 3),
                          "edge_change_ms": round(edge_change, 3)})
    return {
        "status": "source_matched_negative_control_passed",
        "source_rate_hz": source_rate,
        "capture_rate_hz": capture_rate,
        "accepted_windows": len(rows),
        "negative_reversed_source_accepted_windows": sum(reversed_matches),
        "deck_offset_span_ms": round(float(np.ptp(d_offsets)), 3),
        "edge_offset_span_ms": round(float(np.ptp(e_offsets)), 3),
        "deck_offset_start_end_ms": [float(d_offsets[0]), float(d_offsets[-1])],
        "edge_offset_start_end_ms": [float(e_offsets[0]), float(e_offsets[-1])],
        "deck_correlation_median": round(float(np.median([r["deck_correlation"] for r in rows])), 4),
        "edge_correlation_median": round(float(np.median([r["edge_correlation"] for r in rows])), 4),
        "minimum_abs_correlation": round(float(min(min(abs(r["deck_correlation"]),
                                                      abs(r["edge_correlation"])) for r in rows)), 4),
        "edge_minus_deck_ms": {"median": round(float(np.median(difference)), 3),
                               "p05": round(float(np.percentile(difference, 5)), 3),
                               "p95": round(float(np.percentile(difference, 95)), 3)},
        "relative_jumps_over_2ms": jumps,
        "rows": rows,
        "limits": "Linear interpolation locates a band-limited 48-kHz source in a 44.1-kHz capture, not either DAC's reconstruction. Source-to-capture offsets include recorder startup and hardware paths. The Edge-minus-Deck difference shares a Windows clock but includes both DACs, cables, Windows input-channel skew and host routing; it is not Bluetooth-only, button-to-ear or game latency. Half-second windows can miss shorter interruptions.",
    }


def trace(source_path: Path, analog_path: Path, *, deck_channel: str) -> dict:
    if deck_channel not in ("left", "right"):
        raise ValueError("deck channel must come from physical solo maps")
    source_rate, source_left, source_right = audio.read_stereo(source_path)
    rate, left, right = audio.read_stereo(analog_path)
    deck, edge = (right, left) if deck_channel == "right" else (left, right)
    result = trace_arrays(source_left, source_right, source_rate, deck, edge, rate)
    result["source_file_sha256"] = hashlib.sha256(source_path.read_bytes()).hexdigest()
    result["deck_windows_channel"] = deck_channel
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("analog", type=Path)
    parser.add_argument("--deck-channel", choices=("left", "right"), required=True)
    args = parser.parse_args()
    print(json.dumps(trace(args.source, args.analog, deck_channel=args.deck_channel), indent=2))


if __name__ == "__main__":
    main()
