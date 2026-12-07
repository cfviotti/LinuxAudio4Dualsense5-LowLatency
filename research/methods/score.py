"""Offline scoring of saved, paired timed-Harness window metadata.

Coverage is a union of source-anchored ADC intervals; it does not establish
that an analog waveform is uninterrupted or that first content was observed.
No audio, hardware or network access is used.
"""

from collections import Counter
from math import isfinite
from statistics import median

RATE = 8000
EVENT_MERGE_GAP = RATE // 10


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _merge(intervals, gap=0):
    merged = []
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if merged and start <= merged[-1][1] + gap:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def _measure(intervals):
    merged = _merge(intervals)
    longest_frames = max((end - start for start, end in merged), default=0)
    return {
        'seconds': round(sum(end - start for start, end in merged) / RATE, 3),
        'longest_contiguous_s': round(longest_frames / RATE, 3),
        'longest_contiguous_frames': longest_frames,
        'segments': len(merged),
    }


def _numbers(rows, key):
    values = sorted(row[key] for row in rows if _number(row.get(key)))
    return {
        'median': round(median(values), 2) if values else None,
        'p90': values[round(.9 * (len(values) - 1))] if values else None,
        'n': len(values),
    }


def _edge_interval(event, start, end):
    offset, duration = event.get('offset_ms'), event.get('duration_ms')
    if not _number(offset) or not _number(duration) or offset < 0 or duration <= 0:
        return None
    onset = start + round(offset * RATE / 1000)
    stop = onset + round(duration * RATE / 1000)
    return (onset, stop) if start <= onset < stop <= end else None


def continuity_screen(rows):
    """Summarize observed waveform coverage across the retained live windows."""
    available = []
    events_by_epoch = {}
    unresolved = 0
    for row in rows:
        end = row['anchor']['adc_frame_end']
        start = end - row['window_frames']
        if _number(row.get('delay_ms')) and all(row.get(key, {}).get('status') == 'available'
                for key in ('integrity', 'deck_integrity', 'gap_comparison')):
            available.append((start, end))
        events = row.get('gap_comparison', {}).get('edge_events', ())
        unresolved += any(event.get('classification') == 'unknown' for event in events)
        for event in events:
            if event.get('classification') == 'edge_only' and (span := _edge_interval(event, start, end)):
                events_by_epoch.setdefault(row['epoch'], []).append(span)
    clusters = sum(len(_merge(events, EVENT_MERGE_GAP)) for events in events_by_epoch.values())
    return {'assessed_windows': len(available), 'assessed_seconds': _measure(available)['seconds'],
            'candidate_clusters': clusters if available or clusters else None, 'unresolved_windows': unresolved}


def _assessed(row):
    return _number(row.get('delay_ms')) and all(row.get(key, {}).get('status') == 'available'
                for key in ('integrity', 'deck_integrity', 'gap_comparison'))


def scored(rows, *, settle_s=0, duration_s=480, duration_frames=None, start_ready=None):
    """Describe a fixed duration from the first valid anchored window.

    Full-window flags demand complete union coverage of the requested ADC
    interval and a single, strictly ordered capture domain. Absolute timing
    requires separate continuous coverage by valid paired timing estimates.
    Event annotations remain independent from coverage: a detected cut is a
    result, not a reason to erase its sampled interval.
    """
    if duration_frames is None:
        if type(duration_s) is not int or not 1 <= duration_s <= 480:
            raise ValueError('Scored duration must be a whole number of seconds from 1 to 480.')
        duration_frames = duration_s * RATE
    else:
        if type(duration_frames) is not int or not RATE <= duration_frames <= 480 * RATE:
            raise ValueError('Scored frame span must be between one and 480 seconds.')
        duration_s = duration_frames / RATE
    anchored = []
    invalid = 0
    for row in rows:
        anchor = row.get('anchor')
        if not isinstance(anchor, dict):
            continue
        end = anchor.get('adc_frame_end')
        width = row.get('window_frames')
        if type(end) is not int or type(width) is not int or width <= 0 or end < width:
            invalid += 1
            continue
        domain = (row.get('epoch'), anchor.get('capture_id'),
                  anchor.get('probe_revision'), anchor.get('continuity'))
        if any(value is None for value in domain):
            invalid += 1
            continue
        anchored.append((row, end - width, end, domain))
    if not anchored:
        return {'coverage_s': 0, 'paired_windows': 0, 'invalid_anchors': invalid,
                'full_adc_span': False, 'full_matched_coverage': False,
                'full_timed_coverage': False, 'reason': 'no_valid_anchored_windows'}

    first_anchor = anchored[0][1]
    skipped = 0
    settling_window_found = None
    if settle_s:
        settling_window_found = False
        for index, (row, start, _, _) in enumerate(anchored):
            if start > first_anchor + settle_s * RATE:
                break
            ready = (start_ready(row) if start_ready is not None else
                     all(_number(row.get(key)) for key in ('deck_ms', 'edge_ms', 'uncertainty_ms')))
            if ready and _assessed(row):
                skipped = index
                anchored = anchored[index:]
                settling_window_found = True
                break

    first = anchored[0][1]
    limit = first + duration_frames
    interval_anchors = [item for item in anchored if item[1] < limit]
    domains = {item[3] for item in interval_anchors}
    strictly_ordered = all(left[2] < right[2] for left, right in zip(interval_anchors, interval_anchors[1:]))
    single_domain = len(domains) == 1
    valid_domain = single_domain and strictly_ordered and not invalid
    selected = [(row, start, end) for row, start, end, _ in interval_anchors
                if first <= start and end <= limit]
    adc_intervals = [(start, min(end, limit)) for _, start, end, _ in interval_anchors if first <= start]
    good = [(row, start, end) for row, start, end in selected if _assessed(row)]
    timed = [(row, start, end) for row, start, end in good
             if all(_number(row.get(key)) for key in ('deck_ms', 'edge_ms', 'uncertainty_ms'))
             and row['uncertainty_ms'] >= 0]
    adc = _measure(adc_intervals)
    matched = _measure((start, end) for _, start, end in good)
    paired = _measure((start, end) for _, start, end in timed)

    flags = Counter()
    event_intervals = []
    malformed_events = 0
    unknown_windows = 0
    for row, start, end in selected:
        events = row.get('gap_comparison', {}).get('edge_events', ())
        unknown_windows += any(event.get('classification') == 'unknown' for event in events)
        for event in events:
            classification = event.get('classification')
            flags[classification] += 1
            if classification != 'edge_only':
                continue
            span = _edge_interval(event, start, end)
            if span is None:
                malformed_events += 1
                continue
            event_intervals.append(span)
    clusters = _merge(event_intervals, EVENT_MERGE_GAP)
    good_rows = [row for row, _, _ in good]
    timed_rows = [row for row, _, _ in timed]
    return {
        'target_s': float(duration_s),
        'first_adc_s': round(first / RATE, 4),
        'first_adc_frame': first,
        'settle_s': round((first - first_anchor) / RATE, 4),
        'settling_window_found': settling_window_found,
        'startup_windows_excluded_from_latency': skipped,
        'first_content_before_first_anchor': 'unverified',
        'single_domain': single_domain,
        'strictly_ordered': strictly_ordered,
        'invalid_anchors': invalid,
        'domain_count': len(domains),
        'coverage_s': adc['seconds'],
        'adc_longest_contiguous_s': adc['longest_contiguous_s'],
        'adc_segments': adc['segments'],
        'scored_s': matched['seconds'],
        'longest_contiguous_s': matched['longest_contiguous_s'],
        'matched_segments': matched['segments'],
        'timed_s': paired['seconds'],
        'timed_longest_contiguous_s': paired['longest_contiguous_s'],
        'timed_segments': paired['segments'],
        'full_adc_span': valid_domain and adc['longest_contiguous_frames'] >= duration_frames,
        'full_matched_coverage': valid_domain and matched['longest_contiguous_frames'] >= duration_frames,
        'full_timed_coverage': valid_domain and paired['longest_contiguous_frames'] >= duration_frames,
        'observed_windows': len(selected),
        'matched_windows': len(good),
        'paired_windows': len(timed),
        'deck_ms': _numbers(timed_rows, 'deck_ms'),
        'edge_ms': _numbers(timed_rows, 'edge_ms'),
        'added_ms': _numbers(good_rows, 'delay_ms'),
        'added_same_pairs_ms': _numbers(timed_rows, 'delay_ms'),
        'uncertainty_ms': _numbers(timed_rows, 'uncertainty_ms'),
        'edge_only_clusters': len(clusters),
        'edge_only_onsets_s': [round((start - first) / RATE, 4) for start, _ in clusters],
        'edge_only_adc_onsets_s': [round(start / RATE, 4) for start, _ in clusters],
        'edge_only_intervals_s': [[round((start - first) / RATE, 4),
                                   round((end - first) / RATE, 4)] for start, end in clusters],
        'unresolved_event_windows': unknown_windows,
        'shared_event_annotations': flags['source_overlap'],
        'malformed_edge_events': malformed_events,
        'unanchored_windows': len(rows) - len(anchored) - invalid - skipped,
        'percentile_scope': f'complete windows wholly inside first {duration_s} ADC seconds; descriptive unless coverage is full',
        'event_scope': 'paired waveform annotations; not an audible-click or physical-cause diagnosis',
    }
