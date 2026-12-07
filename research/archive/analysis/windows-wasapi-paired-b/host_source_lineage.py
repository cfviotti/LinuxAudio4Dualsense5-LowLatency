#!/usr/bin/env python3
"""Offline exact 48-kHz source-to-48-kHz paired host-monitor check."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "loopback-audio"))
import loopback_audio as audio  # noqa: E402
import numpy as np  # noqa: E402


def one_channel(source: np.ndarray, host: np.ndarray, rate: int) -> dict:
    count, start, center, limit = rate // 2, 5 * rate, 2 * rate, 2 * rate
    coarse = audio.best_lag(source[start:start + count],
                            host[start + center - limit:start + center + limit + count], limit)
    if coarse is None:
        raise ValueError("host did not uniquely match source")
    center += coarse[0]
    offsets = []
    correlations = []
    for half_seconds in range(5, 28):
        start = half_seconds * count
        limit = rate // 8
        matched = audio.best_lag(source[start:start + count],
                                 host[start + center - limit:start + center + limit + count], limit)
        if matched is None:
            raise ValueError("host source match lost in active window")
        offsets.append(center + matched[0])
        correlations.append(abs(float(matched[1])))
    early = int(np.median(offsets[:10]))
    late = int(np.median(offsets[-5:]))
    gap = late - early
    result = {"early_offset_samples": early, "late_offset_samples": late,
              "offset_change_samples": gap,
              "offset_change_ms": round(gap * 1000 / rate, 3),
              "matched_half_second_windows": len(offsets),
              "minimum_abs_correlation": round(min(correlations), 4)}
    if gap > 0:
        lo, hi = 2 * rate, 14 * rate
        old = source[lo:hi] == host[lo + early:hi + early]
        failures = np.flatnonzero(~old)
        if len(failures):
            first = int(lo + failures[0])
            exact_before = bool(np.array_equal(source[lo:first], host[lo + early:first + early]))
            exact_after = bool(np.array_equal(source[first:hi], host[first + late:hi + late]))
            zero_gap = bool(np.all(host[first + early:first + late] == 0))
            result["candidate_zero_gap"] = {
                "source_sample": first,
                "source_time_s": round(first / rate, 6),
                "samples": gap,
                "exact_source_before": exact_before,
                "exact_source_after": exact_after,
                "all_inserted_samples_zero": zero_gap,
            }
    return result


def trace(source_path: Path, host_path: Path) -> dict:
    rate, source, source_right = audio.read_stereo(source_path)
    host_rate, deck, edge = audio.read_stereo(host_path)
    if rate != 48000 or host_rate != rate or not 17.9 <= len(deck) / rate <= 18.1:
        raise ValueError("expected 48-kHz source and 18-second host monitor")
    if np.max(np.abs(source_right)) > .001:
        raise ValueError("expected left-only source")
    return {"status": "host_source_checked", "rate_hz": rate,
            "deck_host": one_channel(source, deck, rate),
            "edge_host": one_channel(source, edge, rate),
            "limits": "This checks the captured host monitor, not what the physical DACs or Bluetooth radio necessarily received. A shared monitor gap does not by itself identify the process that inserted it."}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("host", type=Path)
    a = p.parse_args()
    print(json.dumps(trace(a.source, a.host), indent=2))


if __name__ == "__main__":
    main()
