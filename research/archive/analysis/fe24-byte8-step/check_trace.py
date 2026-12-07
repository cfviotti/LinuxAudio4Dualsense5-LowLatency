#!/usr/bin/env python3
"""Validate the scalar report readback from one bounded byte8 diagnostic."""
import argparse
import csv
import json
from pathlib import Path

FIRST, SECOND = 2625, 5531
EXPECTED_COLUMNS = [
    'block', 'write_start_mono_ns', 'write_end_mono_ns', 'write_result',
    'pcm_ready_us', 'reprime_generation', 'report_counter', 'byte8',
    'report_ordinal',
]


def check(path: Path, mode: str, *, min_post: int = 1000):
    if mode not in ('step', 'sham'):
        raise ValueError('mode must be step or sham')
    if not 0 <= min_post <= FIRST:
        raise ValueError('min_post outside bounded arm')
    with path.open(newline='') as stream:
        header = stream.readline().strip().split(',')
        if header != EXPECTED_COLUMNS:
            raise ValueError('Unexpected trace schema')
        reader = csv.DictReader(stream, fieldnames=header)
        count = 0
        previous_start = 0
        switch_starts = {}
        switch_ends = {}
        generations = set()
        saw_generation_one = False
        for row in reader:
            if row['block'].startswith('# end'):
                footer = ','.join(value for value in row.values() if value is not None)
                break
            if count >= 65536:
                raise ValueError('Trace exceeded ring capacity')
            ordinal = int(row['report_ordinal'])
            byte8 = int(row['byte8'])
            start = int(row['write_start_mono_ns'])
            end = int(row['write_end_mono_ns'])
            ready = int(row['pcm_ready_us'])
            generation = int(row['reprime_generation'])
            expected = 33 if mode == 'step' and FIRST <= ordinal < SECOND else 32
            if ordinal != count or byte8 != expected:
                raise ValueError(f'Wrong byte8 or ordinal at row {count}')
            if int(row['write_result']) != 270 or int(row['report_counter']) != count % 256:
                raise ValueError(f'Wrong write size or counter at row {count}')
            if not start or end < start or start < previous_start or ready > start // 1000:
                raise ValueError(f'Nonmonotonic or implausible write time at row {count}')
            if generation not in (0, 1):
                raise ValueError(f'Unexpected reprime generation at row {count}')
            if saw_generation_one and generation == 0:
                raise ValueError(f'Reprime generation regressed at row {count}')
            saw_generation_one |= generation == 1
            if ordinal >= FIRST:
                generations.add(generation)
            if ordinal in (FIRST, SECOND):
                switch_starts[str(ordinal)] = start
                switch_ends[str(ordinal)] = end
            previous_start = start
            count += 1
        else:
            raise ValueError('Trace has no terminal footer')
    if f'rows={count}' not in footer or 'truncated=0' not in footer or 'clock_error=0' not in footer:
        raise ValueError('Trace footer rejects the run')
    if count < SECOND + min_post:
        raise ValueError('Final 32 arm did not have enough outgoing reports')
    if generations != {1}:
        raise ValueError('The sender reprime state changed or was absent during treatment')
    return {'mode': mode, 'reports': count, 'switch_start_mono_ns': switch_starts,
            'switch_end_mono_ns': switch_ends,
            'first_treatment_ordinal': FIRST, 'first_return_ordinal': SECOND,
            'post_return_reports': count - SECOND, 'reprime_generation': 1,
            'trace_integrity': 'complete'}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('trace', type=Path)
    p.add_argument('mode', choices=('step', 'sham'))
    args = p.parse_args()
    print(json.dumps(check(args.trace, args.mode), indent=2))
