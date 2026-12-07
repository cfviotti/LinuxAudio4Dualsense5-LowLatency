"""Join labeled Program probe writes to paired jack interruption windows."""

import argparse
from bisect import bisect_left, bisect_right
import csv
import json
import math
from pathlib import Path
import re
from statistics import median


PERIOD = 49152
BLOCK = 512
REPORT_LENGTH = 334
SHADOW_POWER = ('input_left_power', 'decoded_left_power', 'decoded_left_first_half', 'decoded_left_second_half')


def read_trace(path):
    lines = path.read_text().splitlines()
    footer = re.fullmatch(r'# end,rows=(\d+),truncated=0,clock_error=0', lines[-1]) if lines else None
    if not footer:
        raise ValueError('The writer trace lacks a complete, untruncated footer.')
    rows = [tuple(int(x) for x in row) for row in csv.reader(lines[1:-1])]
    expected = 'block,write_start_mono_ns,write_end_mono_ns,write_result,program_phase48,report_counter'
    if (lines[0] != expected or len(rows) != int(footer[1]) or not rows
            or any(len(r) != 6 or not 0 < r[1] <= r[2] or not -1 <= r[4] < PERIOD for r in rows)
            or any(a[0] >= b[0] or a[2] > b[1] for a, b in zip(rows, rows[1:]))):
        raise ValueError('The program writer trace fails its row integrity checks.')
    return rows


def event_intervals(annotations):
    candidates = []
    for row in annotations:
        anchor = row.get('anchor', {})
        phase8 = anchor.get('edge_phase')
        if phase8 is None or row['delay_ms'] is None:
            continue
        for event in row.get('gap_comparison', {}).get('edge_events', []):
            if event['classification'] != 'edge_only':
                continue
            offset, duration = event['offset_ms'], event['duration_ms']
            start = anchor['adc_frame_end'] - row['window_frames'] + round(offset * 8)
            candidates.append({'adc_frame': start, 'kind': event['kind'], 'duration_ms': duration,
                               'phase': (phase8 * 6 + round(offset * 48)) % PERIOD,
                               'approx_wall_ms': row['time'] - row['window_frames'] / 8 + offset})
    unique = []
    for event in sorted(candidates, key=lambda r: (r['kind'], r['adc_frame'])):
        if (unique and event['kind'] == unique[-1]['kind']
                and event['adc_frame'] - unique[-1]['adc_frame'] <= 8):
            unique[-1]['duration_ms'] = max(event['duration_ms'], unique[-1]['duration_ms'])
        else:
            unique.append(event)
    return sorted(unique, key=lambda r: r['adc_frame'])


def select_write(writes, clocks, phase, coarse_ms):
    # Timing selects the right 1.024 s repeat. Probe phase selects the report.
    lo = bisect_left(clocks, coarse_ms - 450)
    hi = bisect_right(clocks, coarse_ms + 450)
    matching = [i for i in range(lo, hi) if writes[i][4] >= 0 and (phase - writes[i][4]) % PERIOD < BLOCK]
    return matching[0] if len(matching) == 1 else None


def guard(writes, index, phase, duration_ms):
    start = writes[index]
    covered_after = BLOCK - (phase - start[4]) % PERIOD
    additional = max(0, (round(duration_ms * 48) - covered_after + BLOCK - 1) // BLOCK)
    if index < 1 or index + additional + 1 >= len(writes):
        return None
    rows = writes[index - 1:index + additional + 2]
    pairs = list(zip(rows, rows[1:]))
    return {'writes': len(rows), 'complete_writes': sum(row[3] == REPORT_LENGTH for row in rows),
            'guard_first_ticket': rows[0][0], 'guard_last_ticket': rows[-1][0],
            'first_ticket_mod15': start[0] % 15, 'first_counter': start[5],
            'onset_within_report_ms': round(((phase - start[4]) % PERIOD) / 48, 3),
            'consecutive_tickets': all(b[0] == a[0] + 1 for a, b in pairs),
            'consecutive_source': all(a[4] >= 0 and b[4] >= 0 and (b[4] - a[4]) % PERIOD == BLOCK for a, b in pairs),
            'consecutive_counters': all((b[5] - a[5]) % 256 == 1 for a, b in pairs),
            'max_send_gap_ms': round(max(b[1] - a[1] for a, b in pairs) / 1e6, 3),
            'max_write_ms': round(max(r[2] - r[1] for r in rows) / 1e6, 3)}


def clean_adc_frames(annotations):
    # Merge intact windows so candidate controls need real analog coverage.
    spans = []
    for row in annotations:
        comparison = row.get('gap_comparison', {})
        if (comparison.get('status') != 'available' or comparison['edge_events']
                or comparison['deck_events'] or row['delay_ms'] is None):
            continue
        end = row['anchor']['adc_frame_end']
        start = end - row['window_frames']
        if spans and spans[-1][1] >= start:
            spans[-1][1] = end
        else:
            spans.append([start, end])
    return spans


def read_shadow(path, writes):
    lines = path.read_text().splitlines()
    footer = re.fullmatch(r'# end,rows=(\d+),truncated=0', lines[-1]) if lines else None
    if not footer:
        raise ValueError('The decoder trace lacks a complete, untruncated footer.')
    reader = csv.DictReader(lines[:-1])
    by_ticket = {}
    expected = {row[0]: (row[4], row[3] == REPORT_LENGTH) for row in writes if row[4] >= 0}
    for row in reader:
        ticket = int(row['block'])
        if ticket in by_ticket or expected.get(ticket) != (int(row['source_frame']), row['written'] == '1'):
            raise ValueError('Decoder rows do not match the original write trace.')
        by_ticket[ticket] = row
    if len(by_ticket) != int(footer[1]) or set(by_ticket) != set(expected):
        raise ValueError('The decoder trace does not cover all labeled writes.')
    return by_ticket


def compare_shadow(shadow, cut_guard, control_guard):
    if not cut_guard or not control_guard:
        return None
    coverage = []
    for guard in (cut_guard, control_guard):
        if not guard['consecutive_tickets'] or not guard['consecutive_source']:
            return None
        coverage.append([shadow.get(ticket) for ticket in range(guard['guard_first_ticket'], guard['guard_last_ticket'] + 1)])
    cut, control = coverage
    if len(cut) != len(control) or any(row is None for row in cut + control):
        return None
    if [row['source_frame'] for row in cut] != [row['source_frame'] for row in control]:
        return None
    if len({(row['reprime_generation'], row['codec']) for row in cut + control}) != 1:
        return None
    invalid = sum(row['written'] != '1' or row['decoded_frames'] != '480' for row in cut)
    if invalid or any(row['written'] != '1' or row['decoded_frames'] != '480' for row in control):
        return {'writes_checked': len(cut), 'invalid_cut_writes': invalid, 'power_delta_db': None}
    differences = {}
    for field in SHADOW_POWER:
        ratios = []
        for a, b in zip(cut, control):
            actual, reference = float(a[field]), float(b[field])
            if not all(math.isfinite(x) and x >= 0 for x in (actual, reference)):
                raise ValueError('Decoder trace has invalid mean-square power.')
            if reference > 1e-10:
                ratios.append(10 * math.log10(max(actual, 1e-15) / reference))
        differences[field] = [round(min(ratios), 3), round(max(ratios), 3)] if ratios else None
    return {'writes_checked': len(cut), 'invalid_cut_writes': 0, 'power_delta_db': differences}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture_directory', type=Path)
    parser.add_argument('report_trace', type=Path)
    parser.add_argument('--shadow', type=Path)
    args = parser.parse_args()
    folder = args.capture_directory
    meta = json.loads((folder / 'run.json').read_text())
    if (meta['options']['probe'], meta['options']['level_db'], meta['analog_epochs']) != ('program', -30, 1):
        raise ValueError('The join needs one continuous epoch of the matching Program probe.')
    annotations = [json.loads(line) for line in (folder / 'windows.jsonl').read_text().splitlines()]
    writes = read_trace(args.report_trace)
    shadow = read_shadow(args.shadow, writes) if args.shadow else None
    clocks = [row[1] / 1e6 for row in writes]
    aligned = event_intervals(annotations)
    control_spans = clean_adc_frames(annotations)
    for event in aligned:
        duration = event['duration_ms']
        phase = event.pop('phase')
        coarse = event.pop('approx_wall_ms') - meta['clock_offset_ms']
        index = select_write(writes, clocks, phase, coarse)
        event['candidate_guard'] = guard(writes, index, phase, duration) if index is not None else None
        clean_frame = event['adc_frame'] + 8192
        clean = any(start <= clean_frame - 80 and clean_frame + round(duration * 8) + 80 <= end
                    for start, end in control_spans)
        clean &= not any(abs(other['adc_frame'] - clean_frame) <= 800 for other in aligned)
        control_index = select_write(writes, clocks, phase, coarse + 1024) if clean else None
        event['same_phase_control_guard'] = guard(writes, control_index, phase, duration) if control_index is not None else None
        if shadow is not None:
            event['decoder_comparison'] = compare_shadow(shadow, event['candidate_guard'], event['same_phase_control_guard'])
    lag = sorted(row['delay_ms'] for row in annotations if row['delay_ms'] is not None)
    print(json.dumps({'trace_rows': len(writes), 'phase_labels': sum(r[4] >= 0 for r in writes),
                      'matched_windows': len(lag), 'median_ms': median(lag) if lag else None,
                      'p90_ms': lag[round((len(lag) - 1) * .9)] if lag else None,
                      'events': aligned}, indent=2))


if __name__ == '__main__':
    main()
