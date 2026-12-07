"""Compare exact host writes with the scrubbed HCI timeline at aggregate scope."""

import argparse
import json
from pathlib import Path


NS_PER_US = 1000
NS_PER_MS = 1_000_000
MAX_CLOCK_ENVELOPE_NS = NS_PER_MS
NEARBY_NS = 25 * NS_PER_MS
TRACE_SCOPE = 'single_outgoing_acl_handle_unverified_edge'
CLOCK_KEYS = ('before_producer_launch', 'after_producer_launch', 'producer_stop_requested')


def natural(value):
    return type(value) is int and value >= 0


def clock_model(samples):
    if not isinstance(samples, dict) or set(samples) != set(CLOCK_KEYS):
        return 'missing_clock_samples', None
    offsets, moments = [], []
    for name in CLOCK_KEYS:
        row = samples[name]
        if not isinstance(row, dict):
            return 'invalid_clock_samples', None
        before, real, after = (row.get(k) for k in
                               ('monotonic_before_ns', 'realtime_ns', 'monotonic_after_ns'))
        if (not all(natural(v) and v > 0 for v in (before, real, after))
                or before > after or real <= after or moments and before < moments[-1][1]):
            return 'invalid_clock_samples', None
        moments.append((before, after))
        offsets.append((real - after, real - before))
    low, high = min(a for a, _ in offsets), max(b for _, b in offsets)
    if high - low > MAX_CLOCK_ENVELOPE_NS:
        return 'clock_offset_unstable', None
    # No inference before the first sampling call or after the stop request.
    return None, (low, high, moments[0][1], moments[-1][0])


def write_brackets(labels):
    if not isinstance(labels, list) or not 1 <= len(labels) <= 18:
        raise ValueError('Expected bounded sender-write labels.')
    previous_id = previous_end = 0
    result = []
    for row in labels:
        if not isinstance(row, dict):
            raise ValueError('Expected a sender-write row.')
        marker, low, high = (row.get(key) for key in
                             ('marker_id', 'write_start_mono_ns', 'write_end_mono_ns'))
        if (not all(natural(v) for v in (marker, low, high)) or not previous_id < marker <= 18
                or not previous_end < low <= high <= low + 2 * NS_PER_MS):
            raise ValueError('Expected ordered bounded exact writes.')
        result.append((marker, low, high))
        previous_id, previous_end = marker, high
    return result


def metadata_gaps(info, first, last):
    gaps, omitted = info.get('tx_gaps_over_15ms'), info.get('tx_gaps_omitted')
    if not isinstance(gaps, list) or len(gaps) > 64 or not natural(omitted):
        raise ValueError('Expected bounded scrubber gaps.')
    result = []
    previous = first
    for row in gaps:
        if not isinstance(row, dict):
            raise ValueError('Expected a scrubbed gap row.')
        at, duration = row.get('at_unix_us'), row.get('duration_us')
        if (not natural(at) or not natural(duration) or duration <= 15_000
                or not first <= at - duration < at <= last or at <= previous):
            raise ValueError('A scrubber gap lies outside the ordered record span.')
        result.append((at - duration, at, duration))
        previous = at
    return result, omitted


def unknown(reason):
    return {'status': 'unknown', 'reason': reason}


def align(observed, labels):
    if (not isinstance(observed, dict) or observed.get('schema') != 1
            or observed.get('status') != 'complete'):
        return unknown('observer_not_complete')
    info = observed.get('metadata')
    if (not isinstance(info, dict) or info.get('schema') != 1
            or info.get('adapter_index') != 0 or info.get('stream_integrity') != 'framed_complete'):
        return unknown('observer_metadata_unusable')
    if info.get('reported_drops_nonzero') is not False:
        return unknown('reported_drops_or_missing_drop_status')
    if (info.get('scope') != TRACE_SCOPE or info.get('outgoing_handle_count') != 1
            or observed.get('comparison_status') != 'exploratory_unverified_edge'):
        return unknown('single_observed_outgoing_handle_missing')
    if info.get('record_timestamp_order_reversals') != 0:
        return unknown('observer_timestamp_order_unverified')
    problem, model = clock_model(observed.get('deck_clock'))
    if problem:
        return unknown(problem)
    offset_low, offset_high, producer_first, producer_last = model
    first, last = info.get('first_record_unix_us'), info.get('last_record_unix_us')
    if not natural(first) or not natural(last) or not 0 < first < last:
        return unknown('observer_record_span_missing')
    try:
        gaps, omitted = metadata_gaps(info, first, last)
        brackets = write_brackets(labels)
    except ValueError:
        return unknown('invalid_gap_or_sender_labels')

    def monotonic(unix_us):
        ns = unix_us * NS_PER_US
        return ns - offset_high, ns + NS_PER_US - 1 - offset_low

    first_min, first_max = monotonic(first)
    last_min, last_max = monotonic(last)
    possible = max(first_min, producer_first), min(last_max, producer_last)
    secure = max(first_max, producer_first), min(last_min, producer_last)
    if possible[0] >= possible[1] or secure[0] >= secure[1]:
        return unknown('observer_record_span_disagrees_with_producer_clock')

    matches = []
    for marker, low, high in brackets:
        if secure[0] <= low <= high <= secure[1]:
            near = [duration for start, end, duration in gaps
                    if monotonic(start)[0] <= high + NEARBY_NS and monotonic(end)[1] >= low - NEARBY_NS]
            matches.append({'marker_id': marker, 'coverage': 'inside_record_span',
                            'possible_nearby_retained_tx_gaps': len(near),
                            'longest_nearby_retained_tx_gap_ms': round(max(near) / 1000, 3) if near else None})
        else:
            coverage = 'outside_record_span' if high < possible[0] or low > possible[1] else 'record_boundary_ambiguous'
            matches.append({'marker_id': marker, 'coverage': coverage,
                            'possible_nearby_retained_tx_gaps': None,
                            'longest_nearby_retained_tx_gap_ms': None})
    return {'status': 'exploratory_clock_aligned', 'scope': TRACE_SCOPE,
            'offset_envelope_width_ms': round((offset_high - offset_low) / NS_PER_MS, 6),
            'clock_sample_count': len(CLOCK_KEYS), 'nearby_window_each_side_ms': NEARBY_NS // NS_PER_MS,
            'markers_inside_observed_span': sum(row['coverage'] == 'inside_record_span' for row in matches),
            'markers_with_ambiguous_boundary': sum(row['coverage'] == 'record_boundary_ambiguous' for row in matches),
            'markers_outside_observed_span': sum(row['coverage'] == 'outside_record_span' for row in matches),
            'retained_tx_gaps_over_15ms': len(gaps), 'omitted_tx_gaps_over_15ms': omitted,
            'observer_loss_status': 'unknown', 'markers': matches,
            'limits': ['The clock envelope is sampled only at producer start and stop.',
                       'Coverage brackets observed records. Capture completeness within those bounds is unknown.',
                       'Gap neighborhoods are aggregate host-monitor observations for an unidentified handle.',
                       'No report-to-packet or acknowledgement attribution.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('hci_metadata', type=Path)
    parser.add_argument('sender_labels', type=Path)
    args = parser.parse_args()
    for path in (args.hci_metadata, args.sender_labels):
        if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 16_384:
            parser.error('Provide the original bounded metadata and scalar sender labels.')
    labels = [json.loads(line) for line in args.sender_labels.read_text().splitlines()]
    print(json.dumps(align(json.loads(args.hci_metadata.read_text()), labels), indent=2))


if __name__ == '__main__':
    main()
