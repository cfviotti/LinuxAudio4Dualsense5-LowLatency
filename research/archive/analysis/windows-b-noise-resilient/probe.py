#!/usr/bin/env python3
"""Offline exploratory high-pass B correlation. Never opens a sound device.

This deliberately does not override the original quiet-floor validity gate.
It tests whether correlated timing survives a charger-noise recording and prints
enough diagnostics for an independent decision about whether to trust it.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "loopback-audio"))
import loopback_audio as audio
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows-b-fanout"))
import b_diagnostics as diag


def source_match(template: np.ndarray, recorded: np.ndarray) -> dict:
    """Search a nonrepeating source window in a whole analog recording."""
    x = template - np.mean(template)
    n = len(x)
    fftlen = 1 << (len(recorded) + n - 2).bit_length()
    dots = np.fft.irfft(np.fft.rfft(recorded, fftlen) * np.fft.rfft(x[::-1], fftlen), fftlen)[n-1:len(recorded)]
    prefix = np.r_[0., np.cumsum(recorded)]
    squares = np.r_[0., np.cumsum(recorded*recorded)]
    sums = prefix[n:] - prefix[:-n]
    var = np.maximum(squares[n:] - squares[:-n] - sums*sums/n, 0)
    denom = np.sqrt(float(np.dot(x,x)) * var)
    score = np.divide(dots, denom, out=np.zeros_like(dots), where=denom>1e-12)
    best = int(np.argmax(np.abs(score)))
    peak = float(score[best])
    runner = np.abs(score).copy()
    runner[max(0,best-n//50):min(len(runner),best+n//50+1)] = 0
    second = float(np.max(runner))
    return {"sample": best, "peak_abs_correlation": round(abs(peak),4),
            "second_abs_correlation": round(second,4),
            "peak_to_second": round(abs(peak)/max(second,1e-12),3)}


def highpass(x: np.ndarray, rate: int, low: float, high: float) -> np.ndarray:
    if not 0 < low < high < rate / 2:
        raise ValueError("invalid passband")
    spectrum = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1 / rate)
    shape = np.clip((freqs - low) / (high - low), 0, 1)
    shape = .5 - .5 * np.cos(np.pi * shape)
    return np.fft.irfft(spectrum * shape, len(x))


def summarize(path: Path, source: np.ndarray) -> dict:
    rate, edge, deck = audio.read_stereo(path)
    if rate != 48000:
        raise ValueError("48 kHz only")
    outcome = {"file": path.name, "seconds": round(len(deck) / rate, 3)}
    for tag, low, high in [("raw", 0, 0), ("hp_300_800", 300, 800),
                           ("hp_800_1500", 800, 1500), ("hp_1500_2500", 1500, 2500)]:
        a, b = (deck, edge) if tag == "raw" else (highpass(deck, rate, low, high), highpass(edge, rate, low, high))
        def level(x: np.ndarray) -> float:
            return round(20 * np.log10(max(float(np.sqrt(np.mean(x * x))), 1e-12)), 2)
        levels = {"quiet_edge_dbfs": level(b[:rate]), "quiet_deck_dbfs": level(a[:rate]),
                  "active_edge_dbfs": level(b[5*rate:16*rate]),
                  "active_deck_dbfs": level(a[5*rate:16*rate])}
        # Exploratory reversed direction: choose windows from the cleaner Edge
        # output, and never infer that a low-SNR Deck channel was active merely
        # because its total RMS exceeds its noise floor.
        edge_floor = float(np.sqrt(np.mean(b[:rate] ** 2)))
        reverse = []
        reverse_rejected = 0
        half, step, limit = rate // 2, rate // 4, rate // 2
        for start in range(limit, len(b) - limit - half + 1, step):
            x = b[start:start+half]
            if float(np.sqrt(np.mean(x*x))) < max(1e-5, 4 * edge_floor):
                continue
            result = audio.best_lag(x, a[start-limit:start+half+limit], limit,
                                    min_score=.25, ambiguity_ratio=1.2)
            if result is None:
                reverse_rejected += 1
            else:
                lag, score = result
                reverse.append((start/rate, -1000*lag/rate, abs(score)))
        reverse_summary = {"accepted": len(reverse), "rejected": reverse_rejected}
        if reverse:
            reverse_summary |= {"median_edge_after_deck_ms": round(float(np.median([row[1] for row in reverse])), 3),
                                "p05_p95_ms": [round(float(np.percentile([row[1] for row in reverse], q)), 3) for q in (5,95)],
                                "median_abs_correlation": round(float(np.median([row[2] for row in reverse])), 4),
                                "first_five": [[round(z,3) for z in row] for row in reverse[:5]]}
        src = source if tag == "raw" else highpass(source, rate, low, high)
        # The source is 16 s with guard silence and a unique active sequence.
        # Search one selected 0.5 s window. It is not a full capture calibration.
        template = src[4*rate:4*rate+half]
        edge_match = source_match(template, b)
        deck_match = source_match(template, a)
        source_summary = {"edge": edge_match, "deck": deck_match,
                          "edge_after_deck_ms": round(1000*(edge_match["sample"]-deck_match["sample"])/rate,3),
                          "reversed_template_negative_peak": {
                              "edge": source_match(template[::-1],b)["peak_abs_correlation"],
                              "deck": source_match(template[::-1],a)["peak_abs_correlation"]}}
        timeline = []
        for sec in (3, 6, 9, 12):
            x = src[sec*rate:sec*rate+half]
            findings = {}
            for channel_name, signal, anchor in (("edge", b, edge_match["sample"]),
                                                 ("deck", a, deck_match["sample"])):
                predicted = anchor + (sec-4)*rate
                search_limit = rate // 10
                segment = signal[predicted-search_limit:predicted+half+search_limit]
                if len(segment) != half + 2*search_limit:
                    findings[channel_name] = None
                    continue
                result = audio.best_lag(x, segment, search_limit,
                                        min_score=.25, ambiguity_ratio=1.2)
                findings[channel_name] = None if result is None else {
                    "sample": predicted + result[0], "correlation": round(abs(result[1]),4)}
            row = {"source_second": sec, **findings}
            if findings.get("edge") and findings.get("deck"):
                row["edge_after_deck_ms"] = round(1000*(findings["edge"]["sample"]-
                                                     findings["deck"]["sample"])/rate,3)
            timeline.append(row)
        source_summary["timeline"] = timeline
        try:
            d = diag.scan(a, b, rate)
            outcome[tag] = {"status": "accepted_by_existing_scan", "levels": levels, "reverse": reverse_summary,
                            "source_match": source_summary,
                            "quiet": d["quiet_floor_dbfs"],
                            "accepted_windows": d["accepted_half_second_windows"],
                            "rejected_windows": d["rejected_active_half_second_windows"],
                            "median_abs_correlation": d["median_abs_correlation"],
                            "relative_lag_ms": d["relative_lag_ms"],
                            "gain_db": d["median_edge_to_deck_rms_gain_db"],
                            "loss_20ms": d["severe_energy_loss_20ms"]["candidate_intervals_after_startup_guard_s"]}
        except ValueError as exc:
            outcome[tag] = {"status": "rejected", "levels": levels,
                            "reverse": reverse_summary, "source_match": source_summary,
                            "reason": str(exc)}
    return outcome


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("wavs", nargs="+", type=Path)
    args = parser.parse_args()
    rate, src_left, src_right = audio.read_stereo(args.source)
    if (rate != 48000 or len(src_left) != 16*rate
            or np.max(np.abs(src_right)) != 0
            or np.max(np.abs(src_left[:2*rate])) != 0
            or np.max(np.abs(src_left[14*rate:])) != 0
            or np.std(src_left[4*rate:13*rate]) < .01):
        raise ValueError("unexpected source fixture")
    print(json.dumps([summarize(path,src_left) for path in args.wavs], indent=2))


if __name__ == "__main__":
    main()
