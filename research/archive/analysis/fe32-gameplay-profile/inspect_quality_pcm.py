"""Check marked harness intervals against the original paired PCM and probe energy."""

from array import array
import argparse
import cmath
import json
import math
from pathlib import Path
from statistics import median, pstdev
import sys
import wave


def ratio(pcm, ref, start, phase, size):
    if start < 0 or start + size > len(pcm) or phase is None:
        return None
    expected = pstdev(ref[(phase + i) % len(ref)] for i in range(size))
    if expected < 1:
        return None
    return max(.001, pstdev(pcm[start:start + size])) / expected


def normalized_db(pcm, ref, anchor, phase, offset, size, window, rate):
    target = ratio(pcm, ref, anchor + offset, phase + offset, size)
    block = rate // 50
    neighbors = [gain for position in range(0, window - block + 1, block)
                 if position + block <= offset - block or position >= offset + size + block
                 if (gain := ratio(pcm, ref, anchor + position, phase + position, block))]
    if target is not None and len(neighbors) >= 5:
        return round(20 * math.log10(target / median(neighbors)), 2)
    return None


def onset_phase(rows, rate, probe_frames):
    """Compare sparse cut onsets on the ADC and unwrapped source timelines."""
    previous = None
    onsets = []
    for row in rows:
        anchor = row.get('anchor', {})
        if anchor.get('adc_frame_end') is None or anchor.get('edge_phase') is None:
            continue
        part = anchor['continuity']
        start = anchor['adc_frame_end'] - row['window_frames']
        source = anchor['edge_phase']
        if previous is not None and previous[0] == part:
            expected = previous[2] + start - previous[1]
            source += probe_frames * round((expected - source) / probe_frames)
        previous = part, start, source
        for event in row.get('gap_comparison', {}).get('edge_events', []):
            if event['classification'] == 'edge_only':
                offset = round(event['offset_ms'] * rate / 1000)
                onsets.append((part, start + offset, source + offset))

    # The paired dips are one cluster. Retain the first onset across overlapping windows.
    clusters = []
    for event in sorted(onsets):
        if not clusters or event[0] != clusters[-1][0] or event[1] - clusters[-1][1] > rate / 10:
            clusters.append(event)
    results = []
    for continuity in sorted({item[0] for item in clusters}):
        points = [item for item in clusters if item[0] == continuity]
        by_period = {}
        for name, interval in (('160 ms', .160), ('170.667 ms', 512 * 16 / 48000),
                               ('probe loop', probe_frames / rate)):
            for coordinate, label in ((1, 'adc'), (2, 'source')):
                phases = [cmath.exp(math.tau * 1j * row[coordinate] / (interval * rate)) for row in points]
                by_period.setdefault(name, {})[label] = round(abs(sum(phases) / len(phases)), 3)
        results.append({'continuity': continuity, 'clusters': len(points), 'concentration': by_period,
                        'adc_onsets_s': [round(item[1] / rate, 4) for item in points]})
    return results


def report(folder):
    with wave.open(str(folder / 'line-in.wav'), 'rb') as stream:
        if (stream.getnchannels(), stream.getsampwidth()) != (2, 2):
            raise ValueError('Expected stereo signed 16-bit Line In capture.')
        rate = stream.getframerate()
        samples = array('h', stream.readframes(stream.getnframes()))
    if sys.byteorder != 'little':
        samples.byteswap()
    edge, deck = samples[::2], samples[1::2]
    ref = json.loads((folder / 'references.json').read_text())
    rows = [json.loads(line) for line in (folder / 'windows.jsonl').read_text().splitlines()]
    matches = sorted(row['delay_ms'] for row in rows if row['delay_ms'] is not None)
    candidates = []
    for row in rows:
        anchor = row.get('anchor', {})
        if row['delay_ms'] is None or any(anchor.get(key) is None for key in ('adc_frame_end', 'edge_phase', 'deck_phase')):
            continue
        width = row['window_frames']
        start = anchor['adc_frame_end'] - width
        lag = round(row['delay_ms'] * rate / 1000)
        for event in row.get('gap_comparison', {}).get('edge_events', []):
            offset = round(event['offset_ms'] * rate / 1000)
            size = round(event['duration_ms'] * rate / 1000)
            candidates.append({
                'adc_frame': start + offset,
                'duration_ms': event['duration_ms'],
                'kind': event['kind'],
                'detector': event['detector'],
                'classification': event['classification'],
                'edge_relative_db': normalized_db(edge, ref['edge'], start, anchor['edge_phase'], offset, size, width, rate),
                'deck_relative_db': normalized_db(deck, ref['deck'], start, anchor['deck_phase'], offset - lag, size, width, rate),
            })
    return {'capture_seconds': len(edge) / rate, 'windows': len(rows), 'matched_windows': len(matches),
            'p90_ms': matches[round((len(matches) - 1) * .9)] if matches else None,
            'edge_only_onsets': onset_phase(rows, rate, len(ref['edge'])),
            'measured_duplicates_included': True, 'event_windows': candidates}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture_directory', type=Path)
    args = parser.parse_args()
    print(json.dumps(report(args.capture_directory), indent=2))
