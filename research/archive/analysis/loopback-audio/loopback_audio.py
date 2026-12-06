#!/usr/bin/env python3
"""Offline two-channel electrical-loopback comparison; never opens audio devices.

Channel 1 is a simultaneous reference path and channel 2 is the test path.
Both must carry the same broadband stimulus and share the recording clock.
Results are relative delays including all path/interface offsets, not absolute
game-to-ear or PS5 latency. Only supplied WAV files are read; no mic is opened.
"""
import argparse
import json
from pathlib import Path
import wave
import numpy as np


def stimulus(rate=48000, seconds=12, seed=491):
    if rate < 8000 or seconds < 2 or seconds > 120:
        raise ValueError("rate must be >= 8 kHz and duration between 2 and 120 s")
    rng = np.random.default_rng(seed)
    white = rng.standard_normal(int(rate * seconds))
    # A short low-pass FIR keeps most energy in the voice/music band and the
    # nonrepeating noise allows unique cross-correlation; it is not music.
    taps = 61
    n = np.arange(taps) - (taps - 1) / 2
    cutoff = min(7000 / rate, .40)
    h = 2 * cutoff * np.sinc(2 * cutoff * n) * np.hanning(taps)
    h /= h.sum()
    signal = np.convolve(white, h, mode="same")
    signal = .075 * signal / np.std(signal)
    return np.clip(signal, -.4, .4)


def write_stereo(path, left, right, rate):
    if len(left) != len(right):
        raise ValueError("channel lengths differ")
    data = np.column_stack((left, right))
    if not np.all(np.isfinite(data)):
        raise ValueError("nonfinite audio")
    pcm = np.rint(np.clip(data, -1, 1 - 1/32768) * 32768).astype("<i2")
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm.tobytes())


def read_stereo(path):
    with wave.open(str(path), "rb") as f:
        if f.getnchannels() != 2 or f.getsampwidth() != 2 or f.getcomptype() != "NONE":
            raise ValueError("expected uncompressed 16-bit stereo PCM WAV")
        rate, n = f.getframerate(), f.getnframes()
        if rate < 8000 or n > rate * 120:
            raise ValueError("unsupported rate or duration over 2 minutes")
        data = f.readframes(n)
        if len(data) != n * 4:
            raise ValueError("truncated WAV")
    pcm = np.frombuffer(data, dtype="<i2").reshape(-1, 2).astype(np.float64) / 32768
    return rate, pcm[:, 0], pcm[:, 1]


def best_lag(ref, search, max_lag, *, min_score=.35, ambiguity_ratio=1.2):
    """Normalized FFT correlation; lag > 0 means test channel arrives later."""
    count = len(ref)
    if len(search) != count + 2 * max_lag or max_lag < 1:
        raise ValueError("invalid search window")
    x = ref - np.mean(ref)
    energy = float(np.dot(x, x))
    if energy < 1e-9:
        return None
    length = len(search) + count - 1
    fftlen = 1 << (length - 1).bit_length()
    conv = np.fft.irfft(np.fft.rfft(search, fftlen) * np.fft.rfft(x[::-1], fftlen), fftlen)
    dots = conv[count-1:count-1 + 2*max_lag + 1]
    prefix = np.r_[0., np.cumsum(search)]
    squares = np.r_[0., np.cumsum(search * search)]
    sums = prefix[count:] - prefix[:-count]
    var = np.maximum(squares[count:] - squares[:-count] - sums*sums/count, 0)
    denom = np.sqrt(energy * var)
    score = np.divide(dots, denom, out=np.zeros_like(dots), where=denom > 1e-12)
    best = int(np.argmax(np.abs(score)))
    peak = abs(float(score[best]))
    # A periodic tone can create many equally plausible lags. Suppress a narrow
    # neighbourhood around the best peak and refuse an ambiguous alternative.
    candidates = np.abs(score).copy()
    exclusion = max(2, int(round(count * .01)))
    candidates[max(0, best-exclusion):min(len(candidates), best+exclusion+1)] = 0
    second = float(np.max(candidates))
    if best in (0, 2 * max_lag) or peak < min_score or (second > 0 and peak / second < ambiguity_ratio):
        return None
    return best - max_lag, float(score[best])


def analyze(ref, dut, rate, *, max_lag_ms=500, window_ms=250, calibration_ms=None, slice_ms=20, short_slice_ms=None):
    if len(ref) != len(dut) or not np.all(np.isfinite(ref)) or not np.all(np.isfinite(dut)):
        raise ValueError("channels must have equal lengths and finite values")
    if (rate < 8000 or not 20 <= window_ms <= 2000 or not 1 <= max_lag_ms <= 3000
            or not 5 <= slice_ms <= 100 or (short_slice_ms is not None and not 5 <= short_slice_ms <= 20)):
        raise ValueError("invalid rate, window or lag limit")
    w = round(rate * window_ms / 1000)
    limit = round(rate * max_lag_ms / 1000)
    if len(ref) < 2*limit + 3*w:
        raise ValueError("recording too short for search range")
    windows = []
    for start in range(limit, len(ref) - limit - w + 1, w):
        result = best_lag(ref[start:start+w], dut[start-limit:start+limit+w], limit)
        windows.append((start, result))
    good = [(start, *result) for start, result in windows if result is not None]
    if len(good) < 3:
        raise ValueError("insufficient unique correlated windows; verify signal, wiring and lag range")
    times = np.array([(start + w / 2) / rate for start, _, _ in good])
    lags = np.array([lag / rate * 1000 for _, lag, _ in good])
    gain = []
    for start, lag, _ in good:
        x, y = ref[start:start+w], dut[start+lag:start+lag+w]
        gain.append(np.sqrt(np.mean(y*y) / max(np.mean(x*x), 1e-20)))
    median_gain = float(np.median(gain))
    if median_gain < 1e-6:
        raise ValueError("test signal too quiet to evaluate")
    # Interpolate observed alignment over rejected windows; low signal is an
    # amplitude observation and can reflect faults anywhere in either path.
    known_starts = np.array([s for s, _, _ in good])
    known_lags = np.array([lag for _, lag, _ in good])
    def detect_slices(width_ms,step_ms=None,low_ratio=.1):
        low, mismatch = [], []
        unassessable = 0
        slice_n = max(1, round(rate * width_ms / 1000))
        step_n = slice_n if step_ms is None else max(1,round(rate * step_ms / 1000))
        for start, _result in windows:
            lag = int(round(float(np.interp(start, known_starts, known_lags))))
            for offset in range(0, w, step_n):
                piece_n = min(slice_n, w-offset)
                if piece_n < slice_n and step_ms is not None:
                    continue
                if piece_n < round(rate * .005):
                    continue
                a = start + offset
                b = a + lag
                x, y = ref[a:a+piece_n], dut[b:b+piece_n]
                xrms = float(np.sqrt(np.mean(x*x)))
                yrms = float(np.sqrt(np.mean(y*y)))
                if xrms <= .003:
                    unassessable += 1
                elif yrms < low_ratio * median_gain * xrms:
                    low.append((a / rate, (a + piece_n) / rate))
                else:
                    x0, y0 = x - np.mean(x), y - np.mean(y)
                    norm = np.sqrt(np.dot(x0, x0) * np.dot(y0, y0))
                    if norm < 1e-12 or abs(float(np.dot(x0, y0) / norm)) < .3:
                        mismatch.append((a / rate, (a + piece_n) / rate))
        return low,mismatch,unassessable
    low,mismatch,unassessable=detect_slices(slice_ms)
    def merge(intervals):
        merged = []
        for lo, hi in intervals:
            if merged and lo <= merged[-1][1] + 1/rate:
                merged[-1][1] = hi
            else:
                merged.append([lo, hi])
        return [[round(a, 3), round(b, 3)] for a, b in merged]
    corrected = lags - (calibration_ms or 0)
    result = {
        "measurement": "channel 2 relative to simultaneous channel 1; positive means channel 2 is later",
        "sample_rate_hz": rate,
        "defect_slice_ms": slice_ms,
        "correlated_windows": len(good),
        "unmatched_or_ambiguous_windows": len(windows) - len(good),
        "correlation_coverage_fraction": round(len(good) / len(windows), 4),
        "uncertain_alignment_intervals_s": merge([
            (start / rate, (start+w) / rate) for start, result in windows if result is None]),
        "relative_lag_ms": {"median": round(float(np.median(corrected)), 3),
                            "p95": round(float(np.percentile(corrected, 95)), 3),
                            "min": round(float(np.min(corrected)), 3),
                            "max": round(float(np.max(corrected)), 3)},
        "calibration_ms_subtracted": calibration_ms,
        "observed_lag_trend_ppm": round(float(np.polyfit(times, lags, 1)[0] * 1000), 2),
        "median_abs_correlation": round(float(np.median([abs(s) for _, _, s in good])), 4),
        "inverted_polarity_fraction": round(sum(s < 0 for _, _, s in good) / len(good), 4),
        "median_rms_gain_ratio": round(median_gain, 4),
        "near_silent_test_intervals_s": merge(low),
        "low_similarity_intervals_s": merge(mismatch),
        "quiet_reference_pieces_not_assessed": unassessable,
        "clipped_samples_fraction": {"reference": round(float(np.mean(np.abs(ref) >= .999)), 6),
                                     "test": round(float(np.mean(np.abs(dut) >= .999)), 6)},
        "limitations": "same-clock relative measurement only; path offsets and calibration matter; "
                       "lag trend is not proof of clock drift; quiet/uncorrelated windows are not a root cause",
    }
    if short_slice_ms is not None:
        # Slide continuously across long-window boundaries. A per-long-window
        # loop misses short defects that straddle a 250 ms boundary.
        width=max(1,round(rate*short_slice_ms/1000))
        step=max(1,round(rate*.001))
        starts=np.arange(windows[0][0],windows[-1][0]+w-width+1,step)
        aligned=np.rint(np.interp(starts,known_starts,known_lags)).astype(int)
        short_low,short_mismatch=[],[]
        short_unknown=0
        for a,lag in zip(starts,aligned):
            a,lag=int(a),int(lag)
            x,y=ref[a:a+width],dut[a+lag:a+lag+width]
            if len(y)!=width:
                short_unknown+=1
                continue
            xrms=float(np.sqrt(np.mean(x*x)))
            yrms=float(np.sqrt(np.mean(y*y)))
            if xrms<=.003:
                short_unknown+=1
            elif yrms<.5*median_gain*xrms:
                short_low.append((a/rate,(a+width)/rate))
            else:
                x0,y0=x-np.mean(x),y-np.mean(y)
                norm=np.sqrt(np.dot(x0,x0)*np.dot(y0,y0))
                if norm<1e-12 or abs(float(np.dot(x0,y0)/norm))<.3:
                    short_mismatch.append((a/rate,(a+width)/rate))
        result['experimental_short_window']={
            'slice_ms':short_slice_ms,
            'step_ms':1,
            'low_energy_ratio_threshold':.5,
            'low_energy_test_intervals_s':merge(short_low),
            'low_similarity_intervals_s':merge(short_mismatch),
            'quiet_reference_pieces_not_assessed':short_unknown,
            'limits':'Experimental; uses the same interpolated long-window alignment and fixed thresholds; smaller windows may increase false positives or still miss defects.'}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate", help="write a deterministic broadband stereo stimulus WAV")
    gen.add_argument("wav", type=Path)
    gen.add_argument("--seconds", type=float, default=12)
    gen.add_argument("--rate", type=int, default=48000)
    run = sub.add_parser("analyze", help="read a simultaneous reference/test stereo PCM WAV")
    run.add_argument("wav", type=Path)
    run.add_argument("--max-lag-ms", type=float, default=500)
    run.add_argument("--window-ms", type=float, default=250)
    run.add_argument("--calibration-ms", type=float)
    args = parser.parse_args()
    if args.command == "generate":
        signal = stimulus(args.rate, args.seconds)
        write_stereo(args.wav, signal, signal, args.rate)
        print(f"Wrote generated stereo stimulus ({args.seconds:g} s, {args.rate} Hz).")
    else:
        rate, ref, dut = read_stereo(args.wav)
        print(json.dumps(analyze(ref, dut, rate, max_lag_ms=args.max_lag_ms,
                                 window_ms=args.window_ms, calibration_ms=args.calibration_ms), indent=2))


if __name__ == "__main__":
    main()
