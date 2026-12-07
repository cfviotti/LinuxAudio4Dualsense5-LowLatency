#!/usr/bin/env python3
"""Conservative offline diagnostics for a verified B-layout line-input WAV.

Deck left and Edge left are simultaneous analog outputs captured by one Windows
stereo endpoint. This tool reads a file only. It does not play or record audio.
The channel orientation must be given from separate Deck-only/Edge-only checks.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "loopback-audio"))
import loopback_audio as audio  # noqa: E402
import numpy as np  # noqa: E402


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x * x))) if len(x) else 0.0


def dbfs(x: float) -> float:
    return round(20 * np.log10(max(x, 1e-12)), 2)


def merged(starts: list[float], width: float, step: float) -> list[list[float]]:
    intervals: list[list[float]] = []
    for start in starts:
        end = start + width
        if intervals and start <= intervals[-1][1] + step * .51:
            intervals[-1][1] = end
        else:
            intervals.append([start, end])
    return [[round(a, 3), round(b, 3)] for a, b in intervals]


def scan(ref: np.ndarray, dut: np.ndarray, rate: int) -> dict:
    """Report relative lag and only severe, reference-active Edge energy loss.

    A low-energy candidate is not assigned to a specific component. Windows
    capture artifacts, a loose harness, Edge DAC, Neo or Bluetooth can cause it.
    """
    if len(ref) != len(dut) or rate not in (44100, 48000) or not 8 * rate <= len(ref) <= 30 * rate:
        raise ValueError("expected equal 8-30 s 44.1/48 kHz recording")
    if not np.all(np.isfinite(ref)) or not np.all(np.isfinite(dut)):
        raise ValueError("nonfinite recording")
    floor_ref = float(np.median([rms(ref[i:i + rate // 10]) for i in
                                 list(range(0, rate, rate // 10)) +
                                 list(range(len(ref) - rate, len(ref), rate // 10))]))
    floor_dut = float(np.median([rms(dut[i:i + rate // 10]) for i in
                                 list(range(0, rate, rate // 10)) +
                                 list(range(len(dut) - rate, len(dut), rate // 10))]))
    active_ref = max(1e-5, floor_ref * 4)
    active_dut = max(1e-5, floor_dut * 4)
    window, step, limit = rate // 2, rate // 4, rate // 2
    rows = []
    rejected = 0
    for start in range(limit, len(ref) - limit - window + 1, step):
        x = ref[start:start + window]
        if rms(x) < active_ref:
            continue
        outcome = audio.best_lag(x, dut[start - limit:start + window + limit],
                                 limit, min_score=.25, ambiguity_ratio=1.2)
        if outcome is None:
            rejected += 1
            continue
        lag, score = outcome
        y = dut[start + lag:start + lag + window]
        if rms(y) < active_dut:
            rejected += 1
            continue
        rows.append((start, lag, score, rms(y) / rms(x)))
    if len(rows) < 8:
        raise ValueError("fewer than eight uniquely correlated active windows")
    starts = np.array([a for a, _, _, _ in rows], dtype=float)
    lags = np.array([b for _, b, _, _ in rows], dtype=float)
    ratios = np.array([d for _, _, _, d in rows], dtype=float)
    typical_gain = float(np.median(ratios))
    if typical_gain <= 0:
        raise ValueError("no measurable test gain")
    # Severe energy-loss screens at two scales. These are conservative alarms,
    # not a proof of clean audio when no candidates appear.
    def energy_screen(width_ms: int, step_ms: float) -> dict:
        width_n = round(rate * width_ms / 1000)
        step_n = round(rate * step_ms / 1000)
        low: list[float] = []
        examined = quiet = 0
        for start in range(int(starts[0]), int(starts[-1]) + window - width_n + 1, step_n):
            lag = int(round(float(np.interp(start, starts, lags))))
            x = ref[start:start + width_n]
            y = dut[start + lag:start + lag + width_n]
            if len(y) != width_n:
                break
            xr = rms(x)
            if xr < active_ref:
                quiet += 1
                continue
            examined += 1
            if rms(y) < max(active_dut, .2 * typical_gain * xr):
                low.append(start / rate)
        return {"slice_ms": width_ms, "step_ms": step_ms,
                "examined_active_slices": examined,
                "quiet_reference_slices_excluded": quiet,
                "candidate_slices": len(low),
                "candidate_intervals_s": merged(low, width_ms / 1000, step_ms / 1000),
                "candidate_intervals_after_startup_guard_s": merged(
                    [t for t in low if t >= starts[0] / rate + .5],
                    width_ms / 1000, step_ms / 1000),
                "startup_guard_s": .5,
                "threshold": "Edge aligned RMS < max(Edge quiet floor +12 dB, 20% of typical relative gain * Deck RMS)"}
    lag_ms = lags * 1000 / rate
    changes = np.abs(np.diff(lag_ms))
    largest_index = int(np.argmax(changes))
    times = (starts + window / 2) / rate
    return {
        "reference": "Deck-left analog; channel chosen by caller's prior solo capture",
        "test": "Edge-left analog; positive lag means Edge arrives later",
        "sample_rate_hz": rate,
        "capture_duration_s": round(len(ref) / rate, 3),
        "quiet_floor_dbfs": {"deck": dbfs(floor_ref), "edge": dbfs(floor_dut)},
        "accepted_half_second_windows": len(rows),
        "rejected_active_half_second_windows": rejected,
        "median_abs_correlation": round(float(np.median(np.abs([r[2] for r in rows]))), 4),
        "relative_lag_ms": {
            "median": round(float(np.median(lag_ms)), 3),
            "p05": round(float(np.percentile(lag_ms, 5)), 3),
            "p95": round(float(np.percentile(lag_ms, 95)), 3),
            "first_active": round(float(lag_ms[0]), 3),
            "last_active": round(float(lag_ms[-1]), 3),
            "largest_adjacent_change": round(float(changes[largest_index]), 3),
            "largest_change_between_s": [round(float(times[largest_index]), 3),
                                         round(float(times[largest_index + 1]), 3)],
        },
        "lag_timeline_1s": [
            {"time_s": round(float(times[i]), 3), "lag_ms": round(float(lag_ms[i]), 3)}
            for i in range(0, len(rows), 4)
        ],
        "adjacent_lag_jumps_over_2ms": [
            {"from_s": round(float(times[i]), 3),
             "to_s": round(float(times[i + 1]), 3),
             "from_lag_ms": round(float(lag_ms[i]), 3),
             "to_lag_ms": round(float(lag_ms[i + 1]), 3),
             "from_abs_correlation": round(float(abs(rows[i][2])), 4),
             "to_abs_correlation": round(float(abs(rows[i + 1][2])), 4)}
            for i, change in enumerate(changes) if change > 2
        ],
        "median_edge_to_deck_rms_gain_db": dbfs(typical_gain),
        "severe_energy_loss_20ms": energy_screen(20, 20),
        "severe_energy_loss_5ms": energy_screen(5, 2.5),
        "clipped_fraction": {"deck": round(float(np.mean(np.abs(ref) >= .999)), 7),
                             "edge": round(float(np.mean(np.abs(dut) >= .999)), 7)},
        "limits": "One ADC clock removes host/Windows clock-offset ambiguity, but this includes host routing, Bluetooth/Neo, DAC, analog harness and input-channel processing. Energy screens can miss shorter clicks or non-silent corruption; candidate intervals do not isolate the cause. Lag trends may reflect buffering/resampling, not oscillator drift."
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("wav", type=Path)
    p.add_argument("--deck-channel", choices=("left", "right"), required=True,
                   help="must be verified by separate Deck-only and Edge-only recordings")
    args = p.parse_args()
    rate, left, right = audio.read_stereo(args.wav)
    ref, dut = (left, right) if args.deck_channel == "left" else (right, left)
    result = scan(ref, dut, rate)
    result["deck_windows_channel"] = args.deck_channel
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
