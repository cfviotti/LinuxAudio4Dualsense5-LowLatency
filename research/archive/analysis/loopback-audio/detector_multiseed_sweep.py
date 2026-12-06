#!/usr/bin/env python3
"""Bounded in-memory characterization of the existing 5 ms detector.

Deterministic broadband signals and mutations only. No audio I/O, WAVs,
microphones, devices, Bluetooth, or controller simulation. Counts are
scenario-specific and are not estimates of real-world detection probability.
"""
import json
from collections import defaultdict

import numpy as np
import loopback_audio as core

RATE = 48000
SECONDS = 3
DELAY = round(.08 * RATE)
SEEDS = (11, 89, 491, 1597, 8128)
EVENT_TIMES = (.900, 1.12125, 1.3495, 1.60025, 1.87575, 2.12425)
DURATIONS_MS = (1, 2, 5, 10)
ENERGY = 'low_energy_test_intervals_s'
SIMILARITY = 'low_similarity_intervals_s'


def overlaps(intervals, begin, end):
    # The analyzer rounds interval boundaries to 1 ms. This calculation is
    # against the actual injected interval but inherits that rounding error.
    return any(max(a, begin) < min(b, end) for a, b in intervals)


def evaluate(reference, candidate):
    try:
        result = core.analyze(reference, candidate, RATE, max_lag_ms=350, short_slice_ms=5)
    except ValueError as error:
        return None, f'{type(error).__name__}: {error}'
    short = result['experimental_short_window']
    if (result['correlation_coverage_fraction'] != 1.0
            or result['relative_lag_ms']['median'] != DELAY * 1000 / RATE
            or short['quiet_reference_pieces_not_assessed'] != 0):
        return None, 'coverage, synthetic alignment or reference coverage incomplete'
    return short, None


def main():
    assert overlaps([[1.000, 1.002]], 1.001, 1.003)
    assert not overlaps([[1.000, 1.002]], 1.002, 1.003)
    assert not overlaps([], 1.000, 1.001)
    results = defaultdict(lambda: defaultdict(lambda: {
        'attempted': 0, 'assessed': 0, 'unknown': 0,
        'energy_overlap': 0, 'similarity_overlap': 0,
        'either_overlap': 0, 'missed_event_starts_s': [],
    }))
    clean = []
    for seed in SEEDS:
        ref = core.stimulus(RATE, SECONDS, seed=seed)
        direct = np.r_[np.zeros(DELAY), ref[:-DELAY]] * .6
        baseline, why = evaluate(ref, direct)
        if why:
            clean.append({'seed': seed, 'unknown': why})
        else:
            clean.append({'seed': seed, 'unknown': None,
                          'any_energy_flag': bool(baseline[ENERGY]),
                          'any_similarity_flag': bool(baseline[SIMILARITY]),
                          'energy_intervals_s': baseline[ENERGY],
                          'similarity_intervals_s': baseline[SIMILARITY]})
        for event_time in EVENT_TIMES:
            source_start = round(event_time * RATE)
            start = source_start + DELAY
            for ms in DURATIONS_MS:
                length = round(ms * RATE / 1000)
                begin, end = source_start / RATE, (source_start + length) / RATE
                for kind in ('mute', 'repeat_previous'):
                    row = results[f'{kind}_{ms}ms'][str(seed)]
                    row['attempted'] += 1
                    altered = direct.copy()
                    if kind == 'mute':
                        altered[start:start + length] = 0
                    else:
                        altered[start:start + length] = direct[start - length:start]
                    short, why = evaluate(ref, altered)
                    if why:
                        row['unknown'] += 1
                        continue
                    row['assessed'] += 1
                    energy = overlaps(short[ENERGY], begin, end)
                    similarity = overlaps(short[SIMILARITY], begin, end)
                    row['energy_overlap'] += int(energy)
                    row['similarity_overlap'] += int(similarity)
                    row['either_overlap'] += int(energy or similarity)
                    if not (energy or similarity):
                        row['missed_event_starts_s'].append(begin)
    summary = {}
    for condition, per_seed in sorted(results.items()):
        for row in per_seed.values():
            assert row['attempted'] == row['assessed'] + row['unknown']
        summary[condition] = {
            key: sum(row[key] for row in per_seed.values())
            for key in ('attempted', 'assessed', 'unknown', 'energy_overlap',
                        'similarity_overlap', 'either_overlap')
        }
        summary[condition]['per_seed'] = dict(per_seed)
    print(json.dumps({
        'scope': 'Deterministic synthetic PCM only; not audio quality, real sensitivity, hardware or latency.',
        'seeds': SEEDS, 'event_times_s': EVENT_TIMES, 'durations_ms': DURATIONS_MS,
        'signal': '3 s mono generated broadband PCM, fixed 80 ms delay, gain 0.6, no codec/noise',
        'detector': 'existing 5 ms window and 1 ms step; actual event overlap, 1 ms rounded flags',
        'clean_controls': clean,
        'cases': summary,
        'uncertainty': '5 predetermined seeds and 6 positions are not a random independent sample. '
                       'Per-seed counts show variation in this small scenario; no inferential confidence '
                       'interval, general sensitivity or false-positive rate follows. Reference '
                       'interval rounding limits submillisecond overlap precision; no audible judgment.',
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
