#!/usr/bin/env python3
"""Read-only gross pitch check for the two isolated Program-probe plucks.

This checks order-of-percent playback-rate errors. It is not a ppm clock
estimator and cannot attribute a pitch shift to a particular transport stage.
"""

import argparse
from array import array
from functools import lru_cache
import json
import math
from pathlib import Path
import sys
import wave


RATE = 8000
PERIOD = 8192
WINDOW = 4000
HARNESS_SHA256 = 'dae6fa3d5de287d35e7731fe4889517f4a13f54b27284902aa7f3d2a1594378f'
# The prior pluck ends at 237/666 ms; the next begins at 414/868 ms.
NOTES = (
    ('third_pluck', 245, 350, {'edge': 440, 'deck': 392}),
    ('sixth_pluck', 680, 790, {'edge': 349, 'deck': 494}),
)


@lru_cache(maxsize=4)
def hann(length):
    return tuple(.5 - .5 * math.cos(math.tau * index / (length - 1))
                 for index in range(length))


def power(samples, frequency):
    """Single-frequency Hann-window projection; no optional FFT dependency."""
    length = len(samples)
    rotation = complex(math.cos(-math.tau * frequency / RATE),
                       math.sin(-math.tau * frequency / RATE))
    phase = 1 + 0j
    total = 0j
    for sample, weight in zip(samples, hann(length)):
        total += sample * weight * phase
        phase *= rotation
    return total.real * total.real + total.imag * total.imag


def estimate(clips, expected):
    """Search a bounded gross-ratio range; sum powers, never raw phases."""
    if len(clips) < 4 or any(len(clip) != len(clips[0]) for clip in clips):
        raise ValueError('Need at least four equal-length pluck clips.')
    start = round(expected * .85 * 2)
    stop = round(expected * 1.15 * 2)
    scores = [(sum(power(clip, index / 2) for clip in clips), index / 2)
              for index in range(start, stop + 1)]
    maximum, frequency = max(scores)
    # A dominant note must beat nearby random-code energy and search aliases.
    rivals = [strength for strength, hertz in scores if abs(hertz - frequency) >= 9]
    contrast = maximum / max(rivals, default=1e-30)
    if contrast < 1.4:
        raise ValueError('No sufficiently distinct pluck pitch peak.')
    return {'frequency_hz': frequency, 'ratio': round(frequency / expected, 5),
            'contrast': round(contrast, 3), 'clips': len(clips)}


def read_capture(directory):
    meta = json.loads((directory / 'run.json').read_text())
    if (meta.get('options', {}).get('probe') != 'program'
            or meta.get('sample_rate') != RATE
            or meta.get('harness_sha256') != HARNESS_SHA256):
        raise ValueError('Expected the pinned 8 kHz Program-probe capture.')
    with wave.open(str(directory / 'line-in.wav'), 'rb') as recording:
        if (recording.getnchannels(), recording.getframerate(), recording.getsampwidth()) != (2, RATE, 2):
            raise ValueError('Expected 8 kHz stereo S16 WAV, Edge left/Deck right.')
        pcm = array('h')
        pcm.frombytes(recording.readframes(recording.getnframes()))
        if sys.byteorder != 'little':
            pcm.byteswap()
    with (directory / 'windows.jsonl').open() as source:
        windows = [json.loads(line) for line in source]
    return pcm, windows


def aligned_clips(pcm, windows, branch, begin_ms, end_ms, *, maximum=20):
    channel = 0 if branch == 'edge' else 1
    first = round(begin_ms * RATE / 1000)
    length = round((end_ms - begin_ms) * RATE / 1000)
    positions = []
    for row in windows:
        if (row.get('reason') != 'matched' or row.get('gap_ms')
                or row.get('deck_gap_ms') or row.get('match', 0) < .7):
            continue
        anchor = row.get('anchor') or {}
        phase = anchor.get(branch + '_phase')
        adc_end = anchor.get('adc_frame_end')
        if phase is None or adc_end is None:
            continue
        offset = (first - phase) % PERIOD
        position = adc_end - WINDOW + offset
        if (offset + length > WINDOW or position < 0
                or position + length > len(pcm) // 2
                or (positions and abs(position - positions[-1]) < PERIOD // 2)):
            continue
        positions.append(position)
    if len(positions) > maximum:
        positions = [positions[round(index * (len(positions) - 1) / (maximum - 1))]
                     for index in range(maximum)]
    return [[pcm[2 * frame + channel] for frame in range(position, position + length)]
            for position in positions]


def score_capture(directory):
    pcm, windows = read_capture(directory)
    results = {}
    for label, begin, end, notes in NOTES:
        results[label] = {}
        for branch, expected in notes.items():
            clips = aligned_clips(pcm, windows, branch, begin, end)
            result = estimate(clips, expected)
            results[label][branch] = {'expected_hz': expected, **result}
    return {'capture': str(directory), 'purpose': 'gross_pitch_only',
            'sample_rate_hz': RATE, 'results': results,
            'limit': 'Short plucks/noise and 8 kHz capture cannot resolve ppm clock drift.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path)
    args = parser.parse_args()
    print(json.dumps(score_capture(args.capture), indent=2))


if __name__ == '__main__':
    main()
