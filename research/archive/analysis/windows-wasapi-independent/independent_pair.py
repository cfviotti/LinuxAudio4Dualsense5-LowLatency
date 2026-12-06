#!/usr/bin/env python3
"""Independent, read-only source/capture timing check for one paired B run.

Requires NumPy. Takes paths explicitly; never writes or prints raw audio.
The Windows recording is native 44.1 kHz float, not the derived PCM16 file.
"""
from __future__ import annotations

import argparse
import json
import struct
import wave
from pathlib import Path

import numpy as np


def pcm16(path: Path, rate: int) -> np.ndarray:
    with wave.open(str(path), "rb") as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (2, 2, rate)
        return np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").reshape(-1, 2).copy()


def native_float(path: Path) -> np.ndarray:
    data = path.read_bytes()
    assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    pos = 12
    fmt = None
    samples = None
    while pos + 8 <= len(data):
        tag, size = struct.unpack_from("<4sI", data, pos)
        payload = data[pos + 8:pos + 8 + size]
        if tag == b"fmt ":
            fmt = struct.unpack_from("<HHIIHH", payload)
        elif tag == b"data":
            samples = np.frombuffer(payload, dtype="<f4").reshape(-1, 2).copy()
        pos += 8 + size + size % 2
    assert fmt is not None and samples is not None
    assert fmt[1] == 2 and fmt[2] == 44100 and fmt[5] == 32
    assert fmt[0] in (3, 0xFFFE)  # IEEE float or extensible IEEE float
    return samples


def best(needle: np.ndarray, haystack: np.ndarray, lo: int, hi: int) -> tuple[int, float]:
    """Signed normalized sliding correlation, with FFT convolution."""
    x = needle.astype(np.float64)
    y = haystack.astype(np.float64)
    assert 0 <= lo <= hi <= len(y) - len(x)
    nfft = 1 << (len(y) + len(x) - 2).bit_length()
    conv = np.fft.irfft(np.fft.rfft(y, nfft) * np.fft.rfft(x[::-1], nfft), nfft)
    shifts = np.arange(lo, hi + 1)
    dots = conv[shifts + len(x) - 1]
    energies = np.cumsum(np.r_[0., y * y])
    den = np.sqrt(np.sum(x * x) * (energies[shifts + len(x)] - energies[shifts]))
    scores = np.divide(dots, den, out=np.zeros_like(dots), where=den > 1e-12)
    j = int(np.argmax(np.abs(scores)))
    return int(shifts[j]), float(scores[j])


def zero_runs(values: np.ndarray, start: int, end: int, minimum: int) -> list[tuple[int, int]]:
    mask = values[start:end] == 0
    boundaries = np.diff(np.r_[False, mask, False].astype(np.int8))
    begins = np.flatnonzero(boundaries == 1)
    ends = np.flatnonzero(boundaries == -1)
    return [(int(start + a), int(b - a)) for a, b in zip(begins, ends) if b - a >= minimum]


def analyze(source_path: Path, host_path: Path, capture_path: Path) -> dict:
    source = pcm16(source_path, 48000)
    host = pcm16(host_path, 48000)
    analog = native_float(capture_path)
    assert len(source) == 768000 and len(host) == 864000 and len(analog) == 968877
    src = source[:, 0]
    h_l, h_r = host[:, 0], host[:, 1]
    # A short nonperiodic segment fixes the host's source offset independently.
    s0, width = 5 * 48000, 12000
    host_pos, host_score = best(src[s0:s0 + width], h_l, 0, len(h_l) - width)
    host_offset = host_pos - s0
    host_reverse_pos, host_reverse_score = best(src[s0:s0 + width][::-1], h_l, 0, len(h_l) - width)
    # Search digital-zero spans only during the active source interval. A long
    # zero run here is a host-monitor fact, not a Bluetooth packet diagnosis.
    active_start, active_end = host_offset + 2 * 48000, host_offset + 14 * 48000
    shared_zeros = [
        (at, length) for at, length in zero_runs(h_l, active_start, active_end, 64)
        if np.all(h_r[at:at + length] == 0)
    ]
    gap = max(shared_zeros, key=lambda pair: pair[1]) if shared_zeros else None
    host_checks = {}
    if gap:
        at, length = gap
        src_at = at - host_offset
        pre = src[:src_at]
        post = src[src_at:]
        host_checks = {
            "pre_gap_exact_both": bool(np.array_equal(h_l[host_offset:at], pre) and np.array_equal(h_r[host_offset:at], pre)),
            "post_gap_exact_with_shift_both": bool(np.array_equal(h_l[at+length:host_offset+len(src)+length], post) and np.array_equal(h_r[at+length:host_offset+len(src)+length], post)),
            "both_host_channels_identical": bool(np.array_equal(h_l, h_r)),
            "source_nonzero_samples_in_gap_span": int(np.count_nonzero(src[src_at:src_at+length])),
        }
    # Resample the actual nonperiodic source to the native capture clock by
    # explicit time interpolation. This check does not use derived PCM16.
    times = np.arange(round(len(src) * 44100 / 48000)) * (48000 / 44100)
    src44 = np.interp(times, np.arange(len(src)), src.astype(np.float64) / 32768)
    source_s0 = 5 * 44100
    src_segment = src44[source_s0:source_s0 + 11025]
    analog_global = []
    reverse_global = []
    for channel in (0, 1):
        a = analog[:, channel]
        pos, score = best(src_segment, a, 0, len(a) - len(src_segment))
        revpos, revscore = best(src_segment[::-1], a, 0, len(a) - len(src_segment))
        analog_global.append((pos - source_s0, score))
        reverse_global.append((revpos - source_s0, revscore))
    local = []
    for sec in np.arange(3., 13.01, .5):
        src_at = round(sec * 44100)
        x = src44[src_at:src_at + 8820]
        row = {"source_s": float(sec)}
        for channel, name in ((0, "edge_L"), (1, "deck_R")):
            base = src_at + analog_global[channel][0]
            lo, hi = max(0, base - 1200), min(len(analog) - len(x), base + 1200)
            pos, score = best(x, analog[:, channel], lo, hi)
            row[name + "_offset_samples"] = pos - src_at
            row[name + "_score"] = round(score, 4)
        local.append(row)
    # Direct native-clock cross-correlation; do not subtract source-to-branch
    # delays or assume the USB/analog arms have equal fixed latency.
    lags = []
    for row in local:
        deck_at = round(row["source_s"] * 44100) + row["deck_R_offset_samples"]
        x = analog[deck_at:deck_at + 8820, 1]
        if len(x) != 8820:
            continue
        search = analog[deck_at:deck_at + 8820 + 4410, 0]
        lag, score = best(x, search, 0, 4410)
        lags.append((row["source_s"], lag, score))
    vals = np.array([x[1] for x in lags], dtype=float) * 1000 / 44100
    return {
        "host_source_offset_frames": host_offset,
        "host_source_score": round(host_score, 6),
        "host_reversed_source_abs_score": round(abs(host_reverse_score), 6),
        "host_shared_zero_run": None if gap is None else {"host_start_frame": gap[0], "duration_frames": gap[1], "source_frame_at_start": gap[0] - host_offset},
        "host_checks": host_checks,
        "native_source_offset_global_frames_and_score": analog_global,
        "native_reversed_source_abs_scores": [round(abs(v[1]), 6) for v in reverse_global],
        "native_local_source_windows": len(local),
        "native_local_source_matches_over_0_8": sum(abs(row[name + "_score"]) >= .8 for row in local for name in ("edge_L", "deck_R")),
        "native_local_min_abs_score": round(min(abs(row[name + "_score"]) for row in local for name in ("edge_L", "deck_R")), 4),
        "native_relative_windows": len(lags),
        "edge_minus_deck_ms": {"median": round(float(np.median(vals)), 3), "p05": round(float(np.percentile(vals, 5)), 3), "p95": round(float(np.percentile(vals, 95)), 3), "min_abs_score": round(min(abs(x[2]) for x in lags), 4)},
        "native_offset_rows": local,
        "native_relative_rows": [{"source_s": float(t), "lag_frames": int(n), "score": round(float(c), 4)} for t, n, c in lags],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("host", type=Path)
    parser.add_argument("native", type=Path)
    args = parser.parse_args()
    print(json.dumps(analyze(args.source, args.host, args.native), indent=2))


if __name__ == "__main__":
    main()
