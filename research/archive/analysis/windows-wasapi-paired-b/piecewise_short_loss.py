#!/usr/bin/env python3
"""Offline source-aligned review of native B five-millisecond energy candidates.

Replays b_diagnostics' candidate starts, then checks each against independently
matched 100-ms source windows. A low-energy label describes captured analog
samples, not an audible dropout or a Bluetooth component fault.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[0] / "windows-b-fanout"))
import source_lineage as lineage  # noqa: E402
import host_source_lineage as host_lineage  # noqa: E402
import b_diagnostics as diagnostics  # noqa: E402
import numpy as np  # noqa: E402


def _correlation(x: np.ndarray, y: np.ndarray) -> float:
    x = x - np.mean(x)
    y = y - np.mean(y)
    denom = float(np.sqrt(np.dot(x, x) * np.dot(y, y)))
    return 0.0 if denom < 1e-12 else abs(float(np.dot(x, y) / denom))


def _floor(values: np.ndarray, rate: int) -> float:
    bins = [diagnostics.rms(values[i:i + rate // 10]) for i in
            list(range(0, rate, rate // 10)) +
            list(range(len(values) - rate, len(values), rate // 10))]
    return float(np.median(bins))


def original_five_ms(deck: np.ndarray, edge: np.ndarray, rate: int) -> dict:
    """Replay the exact active/lag/threshold loops in b_diagnostics.scan."""
    floor_deck, floor_edge = _floor(deck, rate), _floor(edge, rate)
    active_deck = max(1e-5, floor_deck * 4)
    active_edge = max(1e-5, floor_edge * 4)
    window, step, limit = rate // 2, rate // 4, rate // 2
    rows = []
    for start in range(limit, len(deck) - limit - window + 1, step):
        x = deck[start:start + window]
        if diagnostics.rms(x) < active_deck:
            continue
        outcome = diagnostics.audio.best_lag(
            x, edge[start - limit:start + window + limit], limit,
            min_score=.25, ambiguity_ratio=1.2)
        if outcome is None:
            continue
        lag, _score = outcome
        y = edge[start + lag:start + lag + window]
        if diagnostics.rms(y) < active_edge:
            continue
        rows.append((start, lag, diagnostics.rms(y) / diagnostics.rms(x)))
    if len(rows) < 8:
        raise ValueError("fewer than eight matched half-second windows")
    starts = np.array([r[0] for r in rows], dtype=float)
    lags = np.array([r[1] for r in rows], dtype=float)
    typical_gain = float(np.median([r[2] for r in rows]))
    width, stride = round(rate * .005), round(rate * .0025)
    candidates = []
    for start in range(int(starts[0]), int(starts[-1]) + window - width + 1, stride):
        lag = int(round(float(np.interp(start, starts, lags))))
        xr = diagnostics.rms(deck[start:start + width])
        if xr < active_deck:
            continue
        yr = diagnostics.rms(edge[start + lag:start + lag + width])
        threshold = max(active_edge, .2 * typical_gain * xr)
        if yr < threshold:
            candidates.append({"start": start, "old_lag": lag,
                               "old_edge_rms": yr, "deck_rms": xr,
                               "threshold": threshold})
    return {"starts": candidates, "gain": typical_gain,
            "active_deck": active_deck, "active_edge": active_edge,
            "slice_samples": width, "step_samples": stride}


def _local_offsets(mapped: np.ndarray, deck: np.ndarray, edge: np.ndarray,
                   rate: int, coarse: dict) -> dict[int, dict]:
    count, limit = rate // 10, rate // 40
    first = coarse["rows"][0]
    d_center = round(first["deck_offset_ms"] * rate / 1000)
    e_center = round(first["edge_offset_ms"] * rate / 1000)
    rows = {}
    for tenth in range(20, 140):
        start = tenth * count
        d = lineage._lag(mapped, deck, rate, start, count, d_center, limit)
        e = lineage._lag(mapped, edge, rate, start, count, e_center, limit)
        rows[tenth] = {"deck": d, "edge": e}
    return rows


def _nearby_offsets(local: dict[int, dict], tenth: int) -> list[int]:
    """Plausible local offsets, including both sides of a short timing step."""
    return sorted({row["edge"][0] for i in range(tenth - 4, tenth + 5)
                   if (row := local.get(i)) is not None and row["deck"] is not None
                   and row["edge"] is not None and abs(row["deck"][1]) >= .85
                   and abs(row["edge"][1]) >= .6})


def _stable_bracket(local: dict[int, dict], tenth: int, rate: int,
                    margin_ms: float) -> tuple[int, int] | None:
    """Bound timing through a damaged window using strong neighbours."""
    def strong(i: int) -> bool:
        row = local.get(i)
        return bool(row and row["deck"] is not None and row["edge"] is not None
                    and abs(row["deck"][1]) >= .9 and abs(row["edge"][1]) >= .9)
    left = next((i for i in range(tenth - 1, tenth - 5, -1) if strong(i)), None)
    right = next((i for i in range(tenth + 1, tenth + 5) if strong(i)), None)
    if left is None or right is None:
        return None
    a, b = local[left]["edge"][0], local[right]["edge"][0]
    if abs(a - b) > round(rate * .001):
        return None
    margin = round(rate * margin_ms / 1000)
    return min(a, b) - margin, max(a, b) + margin


def _short_source_match(source_piece: np.ndarray, edge: np.ndarray,
                        source_start: int, center: int, rate: int):
    """Find a relocated exact 5-ms nonperiodic slice within 25 ms."""
    limit = rate // 40
    begin = source_start + center - limit
    search = edge[begin:begin + len(source_piece) + 2 * limit]
    if begin < 0 or len(search) != len(source_piece) + 2 * limit:
        return None
    outcome = diagnostics.audio.best_lag(source_piece, search, limit,
                                         min_score=.9, ambiguity_ratio=1.05)
    return None if outcome is None else (center + outcome[0], abs(float(outcome[1])))


def _intervals(rows: list[dict], width: int, step: int, rate: int) -> list[dict]:
    groups: list[list[dict]] = []
    for row in rows:
        if groups and row["start"] <= groups[-1][-1]["start"] + width + step * .51:
            groups[-1].append(row)
        else:
            groups.append([row])
    result = []
    for group in groups:
        runs: list[list[dict]] = []
        for row in group:
            if runs and runs[-1][-1]["class"] == row["class"]:
                runs[-1].append(row)
            else:
                runs.append([row])
        counts = {label: sum(row["class"] == label for row in group)
                  for label in ("persistent_low_energy", "alignment_rescued", "uncertain")}
        if counts["uncertain"]:
            verdict = "unresolved"
        elif counts["persistent_low_energy"] and counts["alignment_rescued"]:
            verdict = "mixed_low_and_rescued"
        elif counts["persistent_low_energy"]:
            verdict = "likely_captured_edge_low_energy"
        else:
            verdict = "source_recovered_at_other_lag"
        result.append({"source_time_interval_s": [round(group[0]["source_time_s"], 3),
                                                  round(group[-1]["source_time_s"] + width / rate, 3)],
                       "original_analog_reference_interval_s": [round(group[0]["start"] / rate, 3),
                                                                   round((group[-1]["start"] + width) / rate, 3)],
                       "candidate_slices": len(group), "classes": counts,
                       "classification": verdict,
                       "class_subintervals_s": [
                           {"class": run[0]["class"],
                            "source_interval_s": [round(run[0]["source_time_s"], 3),
                                                  round(run[-1]["source_time_s"] + width / rate, 3)],
                            "slices": len(run)} for run in runs],
                       "minimum_rescued_source_correlation": round(min(r["rescue_correlation"] for r in group
                                                                      if r["rescue_correlation"] is not None), 3)
                           if any(r["rescue_correlation"] is not None for r in group) else None,
                       "rescued_shift_ms_range": [round(min(r["rescue_shift_ms"] for r in group
                                                              if r["rescue_shift_ms"] is not None), 3),
                                                  round(max(r["rescue_shift_ms"] for r in group
                                                            if r["rescue_shift_ms"] is not None), 3)]
                           if any(r["rescue_shift_ms"] is not None for r in group) else None,
                       "minimum_piecewise_edge_to_threshold": round(min(r["piecewise_ratio"] for r in group
                                                                        if r["piecewise_ratio"] is not None), 3)
                           if any(r["piecewise_ratio"] is not None for r in group) else None})
    return result


def analyze_arrays(source: np.ndarray, source_right: np.ndarray, sr: int,
                   deck: np.ndarray, edge: np.ndarray, rate: int,
                   host_deck: np.ndarray, host_edge: np.ndarray,
                   *, alignment_margin_ms: float = .5) -> dict:
    if sr != 48000 or rate != 44100 or len(host_deck) != len(host_edge) or len(host_deck) != 18 * sr:
        raise ValueError("expected reviewed 48-kHz source/host and 44.1-kHz analog")
    if alignment_margin_ms not in (.5, 1.0, 2.0):
        raise ValueError("unsupported timing margin")
    coarse = lineage.trace_arrays(source, source_right, sr, deck, edge, rate)
    mapped = lineage.resample_source(source, sr, rate)
    diagnostic = diagnostics.scan(deck, edge, rate)
    original = original_five_ms(deck, edge, rate)
    old = diagnostic["severe_energy_loss_5ms"]
    if len(original["starts"]) != old["candidate_slices"]:
        raise ValueError("original five-ms candidate replay count changed")
    local = _local_offsets(mapped, deck, edge, rate, coarse)
    host_check = {"deck": host_lineage.one_channel(source, host_deck, sr),
                  "edge": host_lineage.one_channel(source, host_edge, sr)}
    host_exact = {}
    lo, hi = 2 * sr, 14 * sr
    for name, values in (("deck", host_deck), ("edge", host_edge)):
        offset = host_check[name]["early_offset_samples"]
        host_exact[name] = bool(np.array_equal(source[lo:hi], values[lo + offset:hi + offset]))
    median_deck_offset = round(float(np.median([r["deck"][0] for r in local.values()
                                                if r["deck"] is not None])))
    first_edge_offset = round(coarse["rows"][0]["edge_offset_ms"] * rate / 1000)
    rows = []
    reversed_short_matches = 0
    short_source_tests = 0
    width = original["slice_samples"]
    for candidate in original["starts"]:
        start = candidate["start"]
        source_start = start - median_deck_offset
        tenth = source_start // (rate // 10)
        row = local.get(tenth)
        source_piece = mapped[source_start:source_start + width]
        usable_source = (bool(host_exact["deck"] and host_exact["edge"]) and
                         len(source_piece) == width and
                         diagnostics.rms(source_piece) >= .005)
        ratio = None
        classification = "uncertain"
        rescue_correlation = None
        rescue_shift_ms = None
        if usable_source:
            short_source_tests += 1
            if _short_source_match(source_piece[::-1], edge, source_start,
                                   first_edge_offset, rate) is not None:
                reversed_short_matches += 1
            found = _short_source_match(source_piece, edge, source_start,
                                        first_edge_offset, rate)
            if found is not None:
                edge_start = source_start + found[0]
                aligned = edge[edge_start:edge_start + width]
                this_ratio = diagnostics.rms(aligned) / candidate["threshold"]
                if this_ratio >= 1:
                    classification, ratio = "alignment_rescued", this_ratio
                    rescue_correlation = found[1]
                    rescue_shift_ms = ((found[0] - median_deck_offset - candidate["old_lag"])
                                       * 1000 / rate)
            # A positive 5-ms match to the exact nonperiodic source is direct
            # evidence that the old interpolated lag sampled the wrong place.
            for offset in _nearby_offsets(local, tenth) if classification == "uncertain" else ():
                edge_start = source_start + offset
                aligned = edge[edge_start:edge_start + width]
                if len(aligned) != width:
                    continue
                this_ratio = diagnostics.rms(aligned) / candidate["threshold"]
                score = _correlation(source_piece, aligned)
                if this_ratio >= 1 and score >= .9:
                    classification, ratio = "alignment_rescued", this_ratio
                    rescue_correlation = score
                    rescue_shift_ms = ((offset - median_deck_offset - candidate["old_lag"])
                                       * 1000 / rate)
                    break
            if classification == "uncertain":
                bracket = _stable_bracket(local, tenth, rate, alignment_margin_ms)
                if bracket is not None:
                    strongest = max(diagnostics.rms(edge[source_start + offset:
                                                        source_start + offset + width])
                                    for offset in range(bracket[0], bracket[1] + 1))
                    ratio = strongest / candidate["threshold"]
                    if ratio < .8:
                        classification = "persistent_low_energy"
        rows.append({"start": start, "source_time_s": source_start / rate,
                     "class": classification, "piecewise_ratio": ratio,
                     "rescue_correlation": rescue_correlation,
                     "rescue_shift_ms": rescue_shift_ms})
    if reversed_short_matches:
        raise ValueError("reversed five-ms source unexpectedly matched a candidate")
    intervals = _intervals(rows, width, original["step_samples"], rate)
    counts = {label: sum(row["class"] == label for row in rows)
              for label in ("persistent_low_energy", "alignment_rescued", "uncertain")}
    return {"status": "offline_piecewise_short_loss_review", "rate_hz": rate,
            "alignment_margin_ms": alignment_margin_ms,
            "source_matches": coarse["accepted_windows"],
            "reversed_source_matches": coarse["negative_reversed_source_accepted_windows"],
            "host_active_exact_source": host_exact,
            "original_candidate_slices": len(rows),
            "reversed_five_ms_source_matches": reversed_short_matches,
            "five_ms_source_searches": short_source_tests,
            "local_deck_source_windows": sum(r["deck"] is not None for r in local.values()),
            "local_edge_source_windows": sum(r["edge"] is not None for r in local.values()),
            "minimum_local_deck_abs_correlation": round(min(abs(r["deck"][1]) for r in local.values()
                                                           if r["deck"] is not None), 4),
            "original_candidate_intervals": len(old["candidate_intervals_s"]),
            "original_intervals_replayed": [r["original_analog_reference_interval_s"] for r in intervals]
                == old["candidate_intervals_s"],
            "class_counts": counts, "intervals": intervals,
            "limits": "Original candidates are 5-ms Edge-relative energy alarms. Strong local 100-ms source matches and exact host samples support a captured Edge-channel low-energy observation, but do not prove silence, audibility or component cause. Windows near timing changes, weak correlation or a host gap remain uncertain. A 5-ms exact source match at another lag rejects the original low-energy alignment for that slice but may itself reflect a real transient timing fault. The stated alignment margin and 20%-gain threshold can miss smaller or different defects."}


def analyze(source_path: Path, analog_path: Path, host_path: Path, *, deck_channel: str,
            alignment_margin_ms: float = .5) -> dict:
    if deck_channel not in ("left", "right"):
        raise ValueError("deck channel must come from solo maps")
    sr, source, source_right = lineage.audio.read_stereo(source_path)
    rate, left, right = lineage.audio.read_stereo(analog_path)
    deck, edge = (right, left) if deck_channel == "right" else (left, right)
    host_rate, host_deck, host_edge = lineage.audio.read_stereo(host_path)
    if host_rate != sr:
        raise ValueError("host and source rates differ")
    result = analyze_arrays(source, source_right, sr, deck, edge, rate, host_deck, host_edge,
                            alignment_margin_ms=alignment_margin_ms)
    result["deck_windows_channel"] = deck_channel
    result["source_sha256"] = hashlib.sha256(source_path.read_bytes()).hexdigest()
    result["analog_sha256"] = hashlib.sha256(analog_path.read_bytes()).hexdigest()
    result["host_sha256"] = hashlib.sha256(host_path.read_bytes()).hexdigest()
    return result


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("analog", type=Path)
    p.add_argument("host", type=Path)
    p.add_argument("--deck-channel", choices=("left", "right"), required=True)
    p.add_argument("--alignment-margin-ms", type=float, choices=(.5, 1.0, 2.0), default=.5)
    args = p.parse_args()
    print(json.dumps(analyze(args.source, args.analog, args.host,
                             deck_channel=args.deck_channel,
                             alignment_margin_ms=args.alignment_margin_ms), indent=2))


if __name__ == "__main__":
    main()
