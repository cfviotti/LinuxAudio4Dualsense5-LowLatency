"""Find source-verified early Edge-only energy gaps in a saved Program receipt."""

import argparse
from array import array
import json
from math import isfinite, log10, sqrt
from pathlib import Path
from statistics import median
import sys
import wave


BRANCHES = ('edge', 'deck')
BIN_MS = 10
LOCK_CORRELATION = .75
LOCK_LEVEL_TOLERANCE_DB = 6
GAP_ATTENUATION_DB = -20
MIN_REFERENCE_DBFS = -65
MIN_GAP_BINS = 2


def stats(observed, reference):
    size = len(observed)
    xmean, ymean = sum(observed) / size, sum(reference) / size
    xx = yy = xy = 0.0
    for observed_value, reference_value in zip(observed, reference):
        x, y = observed_value - xmean, reference_value - ymean
        xx += x * x
        yy += y * y
        xy += x * y
    if not yy:
        return 0.0, 0.0, 0.0
    correlation = xy / sqrt(xx * yy) if xx else 0.0
    return correlation, sqrt(xx / yy), sqrt(yy / size)


def db(value):
    return 20 * log10(max(value, 1e-12))


def source_bin(samples, repeated, start, width, origin):
    index = (start - origin) % (len(repeated) // 2)
    return stats(samples[start:start + width], repeated[index:index + width])


def first_anchor(rows):
    for row in rows:
        timing = row.get('anchor') or {}
        fields = (row.get('window_frames'), timing.get('adc_frame_end'),
                  timing.get('edge_phase'), timing.get('deck_phase'))
        delay = row.get('delay_ms')
        if (all(type(field) is int for field in fields) and type(delay) in (int, float) and isfinite(delay)
                and all(row.get(key, {}).get('status') == 'available' for key in
                        ('integrity', 'deck_integrity', 'gap_comparison'))):
            width, end, edge, deck = fields
            if width <= 0 or end < width or min(edge, deck) < 0:
                raise ValueError('The first scored window has invalid PCM coordinates.')
            return end - width, end, (end - width - edge, end - width - deck)
    return None


def calibrate(channels, references, origins, start, end, width):
    calibrated = []
    for samples, reference, origin in zip(channels, references, origins):
        match = [source_bin(samples, reference, index, width, origin)
                 for index in range(start, end - width + 1, width)]
        reliable = [(correlation, gain) for correlation, gain, expected in match
                    if abs(correlation) >= LOCK_CORRELATION and gain > 0 and expected > 10]
        if len(reliable) < 5:
            return None
        sign = 1 if median(item[0] for item in reliable) > 0 else -1
        oriented = [gain for correlation, gain in reliable if sign * correlation >= LOCK_CORRELATION]
        if len(oriented) < 5 or 5 * len(oriented) < 4 * len(reliable):
            return None
        calibrated.append((sign, median(oriented)))
    return calibrated


def early_bins(channels, references, origins, calibration, start, width):
    for index in range(0, start - width + 1, width):
        locked, residual, expected_dbfs = [], [], []
        for samples, reference, origin, (polarity, scale) in zip(channels, references, origins, calibration):
            correlation, gain, reference_rms = source_bin(samples, reference, index, width, origin)
            level = db(gain / scale)
            residual.append(level)
            expected_dbfs.append(db(reference_rms * scale / 32768))
            locked.append(polarity * correlation >= LOCK_CORRELATION and abs(level) <= LOCK_LEVEL_TOLERANCE_DB)
        gap = locked[1] and expected_dbfs[0] >= MIN_REFERENCE_DBFS and residual[0] <= GAP_ATTENUATION_DB
        yield tuple(locked), gap, residual[0]


def lock_end(bins):
    consecutive = 0
    for position, (locked, _, _) in enumerate(bins):
        consecutive = consecutive + 1 if all(locked) else 0
        if consecutive == 3:
            return position + 1
    return None


def detected_gaps(bins, after_lock):
    events, uncertain = [], 0
    position = after_lock
    while position < len(bins):
        start = position
        if not bins[position][1]:
            position += 1
            continue
        while position < len(bins) and bins[position][1]:
            position += 1
        if position - start < MIN_GAP_BINS:
            continue
        nearby_before = any(all(locked) for locked, _, _ in bins[max(after_lock - 1, start - 3):start])
        after = [all(locked) for locked, _, _ in bins[position:position + 7]]
        recovery = any(left and right for left, right in zip(after, after[1:]))
        if nearby_before and recovery:
            events.append({'start_adc_ms': start * BIN_MS, 'end_adc_ms': position * BIN_MS,
                           'lower_bound_duration_ms': (position - start) * BIN_MS,
                           'worst_edge_residual_db': round(min(row[2] for row in bins[start:position]), 1)})
        else:
            uncertain += 1
    return events, uncertain


def audit(folder):
    meta = json.loads((folder / 'run.json').read_text())
    if meta.get('options', {}).get('probe') != 'program':
        raise ValueError('This startup audit requires a saved paired Program stimulus.')
    with (folder / 'windows.jsonl').open() as stream:
        anchor = first_anchor(json.loads(line) for line in stream)
    result = {'diagnostic_only': True, 'alignment': 'first_scored_program_window', 'bin_ms': BIN_MS,
              'status': 'unverified', 'events': []}
    if anchor is None:
        return result | {'reason': 'no_scored_source_anchor'}
    start, end, origins = anchor
    with wave.open(str(folder / 'line-in.wav'), 'rb') as stream:
        rate = stream.getframerate()
        if (stream.getnchannels(), stream.getsampwidth(), rate) != (2, 2, 8000) or end > stream.getnframes():
            raise ValueError('Expected the paired stereo 8 kHz S16 receipt and a contained anchor.')
        samples = array('h', stream.readframes(end))
    if sys.byteorder != 'little':
        samples.byteswap()
    channels = (samples[::2], samples[1::2])
    reference = json.loads((folder / 'references.json').read_text())
    width = rate * BIN_MS // 1000
    if min(len(reference[key]) for key in BRANCHES) < width:
        raise ValueError('The saved Program references are too short.')
    references = tuple(reference[key] * 2 for key in BRANCHES)
    result['first_scored_window_adc_ms'] = [round(1000 * point / rate, 3) for point in (start, end)]
    calibration = calibrate(channels, references, origins, start, end, width)
    if calibration is None:
        return result | {'reason': 'insufficient_branch_calibration'}
    bins = list(early_bins(channels, references, origins, calibration, start, width))
    locked = lock_end(bins)
    if locked is None:
        return result | {'reason': 'no_source_lock_on_both_branches_before_scoring'}
    events, uncertain = detected_gaps(bins, locked)
    unverified = [not all(pair) for pair, _, _ in bins[locked:]]
    result.update(both_branches_locked_by_adc_ms=locked * BIN_MS,
                  pre_lock_unverified_ms=locked * BIN_MS,
                  post_lock_bins=len(unverified), post_lock_unverified_bins=sum(unverified),
                  confirmed_events=len(events), unconfirmed_candidates=uncertain,
                  events=events)
    if events:
        result['status'] = 'confirmed_early_edge_gap'
    elif uncertain:
        result['reason'] = 'candidate_without_verified_bracketing_source_lock'
    elif len(bins) - locked < MIN_GAP_BINS:
        result['reason'] = 'insufficient_post_lock_startup_before_scoring'
    elif any(left and right for left, right in zip(unverified, unverified[1:])):
        result['reason'] = 'post_lock_waveform_unverified'
    else:
        result['status'] = 'no_confirmed_gap_in_audited_startup'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('receipt', type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.receipt), allow_nan=False))


if __name__ == '__main__':
    main()
