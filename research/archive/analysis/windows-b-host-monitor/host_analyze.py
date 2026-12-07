#!/usr/bin/env python3
"""Estimate Edge-minus-Deck delay at two PipeWire sink monitor ports.

This is a host-graph control, never an estimate of sound at the Edge jack.
The separate simultaneous Windows B analog recording is required to assess
what happens after the monitor boundary.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows-b-fanout"))
import b_analyze  # noqa: E402


def analyze(path: Path, max_lag_ms: int = 100) -> dict:
    # The recorder's first channel is Deck monitor_FL and its second is Edge
    # monitor_FL. Reuse the tested same-clock correlation/window gates.
    result = b_analyze.analyze(path, max_lag_ms=max_lag_ms, deck_channel="left")
    return {
        "measurement": "Edge sink monitor_FL minus Deck headphone sink monitor_FL; positive means Edge monitor later",
        "boundary": "two PipeWire sink monitors recorded by one pw-record clock",
        "verdict": result["verdict"],
        "sample_rate_hz": result["sample_rate_hz"],
        "windows": result["windows"],
        "relative_lag_ms": result["relative_lag_ms"],
        "median_abs_correlation": result["median_abs_correlation"],
        "quiet_floor_dbfs": result["quiet_floor_dbfs"],
        "observed_lag_trend_ppm": result["observed_lag_trend_ppm"],
        "limits": "Host sink monitors precede the Bluetooth sender, controller DAC and jack. This control cannot prove physical headphone latency, and a difference from a Windows analog B capture is only suggestive unless both recordings came from the same clean trial. Graph scheduling and monitor resampling can affect this offset.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", type=Path)
    parser.add_argument("--max-lag-ms", type=int, default=100)
    args = parser.parse_args()
    try:
        print(json.dumps(analyze(args.wav, args.max_lag_ms), indent=2))
        return 0
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
