#!/usr/bin/env python3
"""Offline, descriptive comparison of two Deck-only B capture spectra.

This cannot infer the inline device's gain, phase or delay in isolation: runs
were not a simultaneous common-source split or a controlled isolator swap.
No audio endpoint, SSH connection, or capture process is opened.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "loopback-audio"))
from loopback_audio import read_stereo  # noqa: E402

SOURCE_SHA256 = "9e8a2b0d3af75c99e8f75768ff00f67b27f0308dfc754bf23b3635963ae17ad9"
PRE_SHA256 = "6827097420e1b410de3b1412aa4d3127a522cab8369038cdcd4d2b09cfa727b3"
POST_SHA256 = "eff88c5c12f20d3f935c029923c550264269e5bc8ab210618e5adaee23ac0fb9"
BANDS_HZ = ((125, 250), (250, 500), (500, 1000), (1000, 2000),
            (2000, 4000), (4000, 8000), (8000, 12000), (12000, 18000))


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def match_excerpt(source: np.ndarray, capture: np.ndarray, rate: int) -> tuple[int, float, float]:
    """Locate source seconds 5-6 in a Deck-only capture, with reverse negative."""
    ref = source[5 * rate:6 * rate]
    if len(ref) != rate or len(capture) < 16 * rate:
        raise ValueError("short source or capture")
    def score(pattern):
        pattern = pattern - np.mean(pattern)
        n = len(capture) + len(pattern) - 1
        fft_len = 1 << (n - 1).bit_length()
        dot = np.fft.irfft(np.fft.rfft(capture, fft_len) *
                           np.fft.rfft(pattern[::-1], fft_len), fft_len)
        dot = dot[len(pattern) - 1:len(capture)]
        sums = np.r_[0., np.cumsum(capture)]
        square = np.r_[0., np.cumsum(capture * capture)]
        energy = square[len(pattern):] - square[:-len(pattern)]
        energy -= (sums[len(pattern):] - sums[:-len(pattern)]) ** 2 / len(pattern)
        denom = np.sqrt(np.maximum(energy, 0) * np.dot(pattern, pattern))
        return np.divide(dot, denom, out=np.zeros_like(dot), where=denom > 1e-12)
    forward = score(ref)
    reverse = score(ref[::-1])
    pos = int(np.argmax(np.abs(forward)))
    best = float(abs(forward[pos]))
    negative = float(np.max(np.abs(reverse)))
    # Source seconds 2.5-13.5 must fit in the capture after this anchor.
    start = pos - int(2.5 * rate)
    if start < 0 or start + 11 * rate > len(capture):
        raise ValueError("matched source interval does not fit capture")
    if best < .45 or best < 3 * negative:
        raise ValueError("source lineage is weak or reversed control is ambiguous")
    return start, best, negative


def band_power(signal: np.ndarray, rate: int) -> np.ndarray:
    """Average Hann-window power over 1-second, 50%-overlapping slices."""
    width = rate
    hann = np.hanning(width)
    freq = np.fft.rfftfreq(width, 1 / rate)
    powers = np.zeros(len(BANDS_HZ))
    count = 0
    for start in range(0, len(signal) - width + 1, width // 2):
        spectrum = np.abs(np.fft.rfft(signal[start:start + width] * hann)) ** 2
        for i, (low, high) in enumerate(BANDS_HZ):
            bins = (freq >= low) & (freq < high)
            powers[i] += float(np.mean(spectrum[bins]))
        count += 1
    if count < 5:
        raise ValueError("too few spectral windows")
    return powers / count


def compare_arrays(source: np.ndarray, pre_l: np.ndarray, pre_r: np.ndarray,
                   post_l: np.ndarray, post_r: np.ndarray, rate: int = 48000) -> dict:
    if rate != 48000 or any(len(x) < 16 * rate or not np.all(np.isfinite(x))
                            for x in (source, pre_l, pre_r, post_l, post_r)):
        raise ValueError("expected finite 48 kHz source and captures")
    if np.sqrt(np.mean(source[2 * rate:14 * rate] ** 2)) < .005:
        raise ValueError("source active section too quiet")
    if np.sqrt(np.mean(source[:rate] ** 2)) > .001:
        raise ValueError("source lacks leading silence")
    positions = []
    active = []
    quiet_active = []
    for quiet, deck in ((pre_l, pre_r), (post_l, post_r)):
        start, confidence, negative = match_excerpt(source, deck, rate)
        segment = deck[start:start + 11 * rate]
        if len(segment) != 11 * rate:
            raise ValueError("short aligned segment")
        deck_rms = np.sqrt(np.mean(segment * segment))
        quiet_rms = np.sqrt(np.mean(quiet[start:start + 11 * rate] ** 2))
        if deck_rms < 4 * quiet_rms or np.max(np.abs(segment)) >= .999:
            raise ValueError("channel map, SNR or clipping gate failed")
        positions.append((confidence, negative, round(float(20 * np.log10(deck_rms / quiet_rms)), 2)))
        active.append(segment)
        quiet_active.append(quiet[start:start + 11 * rate])
    pre_power, post_power = (band_power(x, rate) for x in active)
    quiet_power = [band_power(x, rate) for x in quiet_active]
    delta = 10 * np.log10(np.maximum(post_power, 1e-30) / np.maximum(pre_power, 1e-30))
    dominance = np.minimum(10 * np.log10(np.maximum(pre_power, 1e-30) / np.maximum(quiet_power[0], 1e-30)),
                           10 * np.log10(np.maximum(post_power, 1e-30) / np.maximum(quiet_power[1], 1e-30)))
    broadband = 20 * np.log10(np.sqrt(np.mean(active[1] ** 2) / np.mean(active[0] ** 2)))
    return {
        "quantity": "post minus pre Deck-only Windows-R composite; not isolator-only",
        "source_match_abs_correlation": [round(x[0], 4) for x in positions],
        "reversed_source_max_abs_correlation": [round(x[1], 4) for x in positions],
        "deck_over_quiet_channel_db": [x[2] for x in positions],
        "broadband_rms_delta_db": round(float(broadband), 3),
        "band_power_delta_db": {f"{lo}-{hi}": round(float(value), 3) if dominance[i] >= 12 else None
                                for i, ((lo, hi), value) in enumerate(zip(BANDS_HZ, delta))},
        "minimum_deck_over_quiet_band_db": {f"{lo}-{hi}": round(float(value), 2)
                                             for (lo, hi), value in zip(BANDS_HZ, dominance)},
        "isolator_only_delay_ms": None,
        "isolator_only_frequency_response": None,
        "limits": "Separate recording starts and changed intervening state prevent a device-only delay or frequency-response estimate. Spectral differences are composite source-to-Windows observations."
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("pre", type=Path)
    parser.add_argument("post", type=Path)
    args = parser.parse_args()
    for name, path, expected in (("source", args.source, SOURCE_SHA256),
                                 ("pre", args.pre, PRE_SHA256),
                                 ("post", args.post, POST_SHA256)):
        if file_sha256(path) != expected:
            raise ValueError(f"{name} hash mismatch")
    source_rate, source_l, source_r = read_stereo(args.source)
    pre_rate, pre_l, pre_r = read_stereo(args.pre)
    post_rate, post_l, post_r = read_stereo(args.post)
    if source_rate != pre_rate or source_rate != post_rate or np.max(np.abs(source_r)) != 0:
        raise ValueError("wrong rate or source channel")
    print(json.dumps(compare_arrays(source_l, pre_l, pre_r, post_l, post_r, source_rate), indent=2))


if __name__ == "__main__":
    main()
