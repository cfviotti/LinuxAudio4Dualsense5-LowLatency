#!/usr/bin/env python3
"""Noise-relative same-clock lag estimate for a Windows B-layout stereo WAV.

The existing general loopback analyzer uses a fixed -50.5 dBFS reference gate.
This narrower B estimator measures the quiet input floor in the same WAV, so a
Deck headphone reference around -57 dBFS can still be assessed. It reports
relative analog arrival, not Bluetooth-only or game-to-ear latency.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "loopback-audio"))
import loopback_audio as loopback  # noqa: E402
import numpy as np  # noqa: E402


def rms(values: np.ndarray) -> float:
    return float(np.sqrt(np.mean(values * values))) if len(values) else 0.0


def quiet_floor(values: np.ndarray, rate: int) -> float:
    """Median of 100 ms quiet bins near the start and end, robust to a spike."""
    width = max(1, round(rate / 10))
    if len(values) < 4 * rate:
        raise ValueError("recording too short for quiet-floor control")
    samples = np.r_[values[:rate], values[-rate:]]
    bins = [rms(samples[i:i + width]) for i in range(0, len(samples) - width + 1, width)]
    return float(np.median(bins))


def dbfs(value: float) -> float:
    return round(20 * float(np.log10(max(value, 1e-12))), 2)


def analyze(path: Path, max_lag_ms: int = 500, calibration_ms: float | None = None,
            deck_channel: str = "left") -> dict:
    rate, ref, dut = loopback.read_stereo(path)
    if deck_channel not in ("left", "right"):
        raise ValueError("deck channel must be left or right")
    if deck_channel == "right":
        ref, dut = dut, ref
    if len(ref) > rate * 30 or len(ref) < rate * 8:
        raise ValueError("B capture must be 8 to 30 seconds")
    if not 20 <= max_lag_ms <= 1000:
        raise ValueError("max lag must be 20 to 1000 ms")
    floor_ref, floor_dut = quiet_floor(ref, rate), quiet_floor(dut, rate)
    # Four times the measured noise RMS is a 12 dB active-signal requirement.
    # The 1e-5 floor avoids treating digital zero as a high-SNR reference.
    min_ref = max(1e-5, 4 * floor_ref)
    min_dut = max(1e-5, 4 * floor_dut)
    width = round(rate * .5)
    stride = round(rate * .25)
    limit = round(rate * max_lag_ms / 1000)
    lags: list[float] = []
    scores: list[float] = []
    starts: list[float] = []
    quiet = ambiguous = weak_dut = 0
    for start in range(limit, len(ref) - limit - width + 1, stride):
        x = ref[start:start + width]
        if rms(x) < min_ref:
            quiet += 1
            continue
        search = dut[start - limit:start + width + limit]
        outcome = loopback.best_lag(x, search, limit, min_score=.25, ambiguity_ratio=1.2)
        if outcome is None:
            ambiguous += 1
            continue
        lag_samples, score = outcome
        y = dut[start + lag_samples:start + lag_samples + width]
        if rms(y) < min_dut:
            weak_dut += 1
            continue
        lags.append(lag_samples * 1000 / rate)
        scores.append(abs(score))
        starts.append((start + width / 2) / rate)
    if len(lags) < 8:
        raise ValueError("fewer than eight strong unique correlated windows; check mapping and levels")
    lag = np.asarray(lags)
    median = float(np.median(lag))
    mad = float(np.median(np.abs(lag - median)))
    calibrated = lag - (calibration_ms or 0)
    coverage = len(lags) / (len(lags) + quiet + ambiguous + weak_dut)
    # A large spread means this file cannot support a single precise number.
    # Small MAD alone does not prove low systematic bias or true clock parity.
    verdict = "usable_relative_estimate" if mad <= 5 and coverage >= .25 else "unstable_or_sparse"
    return {
        "measurement": ("Windows channel L Edge-left minus channel R Deck-left" if deck_channel == "right"
                        else "Windows channel R Edge-left minus channel L Deck-left") + "; positive means Edge later",
        "deck_windows_channel": deck_channel,
        "verdict": verdict,
        "sample_rate_hz": rate,
        "quiet_floor_dbfs": {"deck_L": dbfs(floor_ref), "edge_L": dbfs(floor_dut)},
        "minimum_active_dbfs": {"deck_L": dbfs(min_ref), "edge_L": dbfs(min_dut)},
        "windows": {"accepted": len(lags), "quiet_reference": quiet,
                    "ambiguous_correlation": ambiguous, "weak_test": weak_dut,
                    "coverage_fraction": round(coverage, 3)},
        "relative_lag_ms": {"median": round(float(np.median(calibrated)), 3),
                            "p05": round(float(np.percentile(calibrated, 5)), 3),
                            "p95": round(float(np.percentile(calibrated, 95)), 3),
                            "median_absolute_deviation": round(mad, 3)},
        "median_abs_correlation": round(float(np.median(scores)), 4),
        "observed_lag_trend_ppm": round(float(np.polyfit(starts, lag, 1)[0] * 1000), 1),
        "calibration_ms_subtracted": calibration_ms,
        "limits": "Same-Windows-clock relative analog output-path delay only. Input-channel skew, Deck and Edge DAC paths, PipeWire scheduling/resampling and Windows capture processing can bias the result. Quiet/ambiguous windows are not a diagnosis of dropouts."
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", type=Path)
    parser.add_argument("--max-lag-ms", type=int, default=500)
    parser.add_argument("--calibration-ms", type=float)
    parser.add_argument("--deck-channel", choices=("left", "right"), default="left")
    args = parser.parse_args()
    print(json.dumps(analyze(args.wav, args.max_lag_ms, args.calibration_ms,
                             args.deck_channel), indent=2))


if __name__ == "__main__":
    main()
