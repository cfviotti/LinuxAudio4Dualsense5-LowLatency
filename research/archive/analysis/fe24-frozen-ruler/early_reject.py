"""Find a failing median from rows guaranteed to lie in a frozen phase."""

import argparse
from bisect import bisect_left, bisect_right
from functools import cache
from hashlib import file_digest
import json
from pathlib import Path
from runpy import run_path


LAB = Path(__file__).resolve().parent.parent
ALIGN = run_path(str(LAB/'host_clock_alignment.py'))
SCORE = run_path(str(LAB/'fe23-25-timed-endurance/score.py'))['scored']
RATE = 8_000
PHASE_FRAMES = 30*RATE
BASELINE_START = 6*RATE
FIELDS = ('deck_ms', 'edge_ms', 'delay_ms', 'uncertainty_ms')
INTEGRITY = ('integrity', 'deck_integrity', 'gap_comparison')


def reject(rows, adc, clock_rows, starts, observed_ns, *, target=None):
    index = len(starts)-1
    if index not in (1, 2, 3, 4, 6) or len(clock_rows) < 2 or not adc:
        return None
    echoes = [ALIGN['Echo'](**row) for row in clock_rows]
    qpc = [packet[3]*100 for packet in adc]
    if any(right <= left for left, right in zip(qpc, qpc[1:])):
        return None
    left = bisect_left(qpc, min(e.windows_send_ns for e in echoes))
    right = bisect_right(qpc, max(e.windows_receive_ns for e in echoes))
    if left >= right:
        return None

    @cache
    def bounds(i):
        return ALIGN['deck_bounds'](qpc[i], echoes, relative_drift_ppm=200,
                                    stamp_error_ns=70_000)

    def crossing(stamp, bound):
        target = stamp+100_000_000
        pos = bisect_left(range(left, right), target, key=lambda i: bounds(i)[bound])
        return left + pos

    def adc_frame(i):
        return (adc[i][0]+5)//6

    try:
        earliest = crossing(starts[index], 1)
        latest = crossing(starts[index], 0)
        previous_latest = crossing(starts[index-1], 0) if index > 1 else left
        baseline_next = crossing(starts[1], 1)
        next_earliest = crossing(observed_ns, 1)
        if not previous_latest < earliest <= latest < next_earliest <= right:
            return None
        if baseline_next <= left or next_earliest <= left:
            return None
        # Earlier packets precede this known packet. Future echoes only
        # tighten its upper bound if they remain mutually consistent.
        bounds(earliest-1)
        cutoff = adc_frame(next_earliest - 1)
    except ValueError:
        return None

    anchors = [(row['anchor']['adc_frame_end']-row['window_frames'],
                row['anchor']['adc_frame_end'], row) for row in rows if row.get('anchor')]
    if (not anchors or len(anchors) != len(rows) or any(
            after[0] <= before[0] or after[1] <= before[1] for before, after in zip(anchors, anchors[1:]))):
        return None
    domain = {(r.get('epoch'), *(r['anchor'].get(key) for key in
                ('capture_id', 'probe_revision', 'continuity'))) for _, _, r in anchors}
    if len(domain) != 1 or None in next(iter(domain)):
        return None

    baseline = SCORE([r for start, end, r in anchors if start >= BASELINE_START and
                      end <= adc_frame(baseline_next-1)], duration_s=30)
    if (not baseline.get('full_timed_coverage') or baseline['paired_windows'] != 119 or
            any(baseline[key] for key in ('edge_only_clusters', 'unresolved_event_windows',
                                         'shared_event_annotations', 'malformed_edge_events'))):
        return None
    first_early = next((start for start, _, _ in anchors if start >= adc_frame(earliest)), None)
    first_late = next((start for start, _, _ in anchors if start >= adc_frame(latest)), None)
    if first_early is None or first_late is None:
        return None
    eligible = [(end, r) for start, end, r in anchors if first_late <= start and
                end <= min(first_early+PHASE_FRAMES, cutoff) and
                all(type(r.get(key)) in (int, float) for key in FIELDS) and r['uncertainty_ms'] >= 0 and
                all(r.get(key, {}).get('status') == 'available' for key in INTEGRITY)]
    recovery = index in (2, 4, 6)
    metrics = (('edge_ms', 'edge_ms'), ('added_same_pairs_ms', 'delay_ms')) if recovery else (('edge_ms', 'edge_ms'),)
    limit = 1.0 if recovery else 1.5
    for metric, field in metrics:
        reference = baseline[metric]['median']
        for direction in (-1, 1):
            if target is not None and target != (metric, direction):
                continue
            votes = [end for end, r in eligible if direction*round(round(r[field], 2)-reference, 2) > limit]
            if len(votes) >= 60:
                return {'phase_index': index, 'metric': metric, 'direction': direction,
                        'limit_ms': limit, 'baseline_median_ms': reference,
                        'first_possible_scored_frame': first_early, 'last_possible_scored_start': first_late,
                        'observed_ns': observed_ns, 'majority_window_end_frames': votes[:60],
                        'guaranteed_window_end_frames': votes,
                        'clock_count': len(clock_rows), 'adc_packet_count': len(adc), 'window_count': len(rows)}
    return None


def confirm(witness, rows, adc, clocks, starts):
    target = witness['metric'], witness['direction']
    proof = reject(rows, adc, clocks, starts, witness['observed_ns'], target=target)
    keys = ('phase_index', 'baseline_median_ms')
    confirmed = bool(proof and all(proof[key] == witness[key] for key in keys) and
                     set(witness['majority_window_end_frames']) <= set(proof['guaranteed_window_end_frames']))
    return proof, confirmed


def receipt(span):
    def read(name):
        return json.loads((span/name).read_text())

    saved = read('early-reject.json')
    witness = saved['witness']
    starts = {int(key): stamp for key, stamp in read('transitions.json').items()}
    rows, adc, clocks = read('windows.json'), read('adc.json'), read('clocks.json')
    proof, confirmed = confirm(witness, rows, adc, clocks, starts)
    if saved['confirmed'] is not True or proof != saved['replay'] or not confirmed:
        raise ValueError('The physical early witness cannot be reproduced from the final clock and ADC trace.')
    timed = witness.get('timed_window_end_frames')
    if timed is not None:
        finalized = set(timed)
        prefix = [{key: value for key, value in row.items()
                   if key not in ('edge_ms', 'deck_ms', 'uncertainty_ms') or
                   row['anchor']['adc_frame_end'] in finalized} for row in rows[:witness['window_count']]]
        original = reject(prefix, adc[:witness['adc_packet_count']], clocks[:witness['clock_count']],
                          starts, witness['observed_ns'])
        if original != {key: value for key, value in witness.items() if key != 'timed_window_end_frames'}:
            raise ValueError('The saved live prefix cannot reproduce the original decision.')
    hashes = {}
    for name in ('early-reject.json', 'windows.json', 'adc.json', 'clocks.json', 'transitions.json',
                 'request-graph.json', 'source.pcm', 'source-callbacks.jsonl', 'sender.json', 'adc.f32le'):
        with (span/name).open('rb') as stream:
            hashes[name] = file_digest(stream, 'sha256').hexdigest()
    metric = 'edge_ms' if witness['metric'] == 'edge_ms' else 'delay_ms'
    votes = set(witness['majority_window_end_frames'])
    adverse = [witness['direction']*round(round(row[metric], 2)-witness['baseline_median_ms'], 2)
               for row in rows if row['anchor']['adc_frame_end'] in votes]
    return {'scope': 'Replayed negative median certificate. This is a partial capture.',
            'capture_directory': span.parent.name, 'phase_index': witness['phase_index'],
            'metric': witness['metric'], 'direction': witness['direction'], 'limit_ms': witness['limit_ms'],
            'baseline_median_ms': witness['baseline_median_ms'],
            'qualifying_votes': len(witness['majority_window_end_frames']),
            'median_adverse_shift_at_least_ms': min(adverse),
            'last_vote_adc_seconds': witness['majority_window_end_frames'][-1]/RATE,
            'native_adc_seconds': (span/'adc.f32le').stat().st_size/(48_000*8), 'raw_sha256': hashes}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path, help='The mixed-transitions capture directory')
    print(json.dumps(receipt(parser.parse_args().capture), indent=2, allow_nan=False))
