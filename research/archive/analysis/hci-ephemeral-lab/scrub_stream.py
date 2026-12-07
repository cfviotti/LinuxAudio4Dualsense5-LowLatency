#!/usr/bin/env python3
"""Offline/pipe-only BlueZ monitor btsnoop reducer; never opens an HCI socket."""

import argparse
from collections import defaultdict
import json
import struct
import sys


HEADER = struct.Struct('>8sII')
RECORD = struct.Struct('>IIIIQ')
FILE_ID = (b'btsnoop\0', 1, 2001)
BTSNOOP_EPOCH_2000 = 0x00E03AB44A676000
UNIX_FROM_2000_US = 946684800 * 1_000_000
MAX_RECORD = 1 << 20
MAX_RECORDS = 100_000
MAX_GAPS = 64
GAP_US = 15_000


class TraceFormatError(ValueError):
    pass


def exact(source, size):
    chunks = []
    remaining = size
    while remaining:
        chunk = source.read(remaining)
        if not chunk:
            raise TraceFormatError('truncated')
        chunks.append(chunk)
        remaining -= len(chunk)
    return b''.join(chunks)


def discard(source, size):
    while size:
        chunk = source.read(min(size, 8192))
        if not chunk:
            raise TraceFormatError('truncated')
        size -= len(chunk)


def analyze(source, adapter, ready=None):
    if HEADER.unpack(exact(source, HEADER.size)) != FILE_ID:
        raise TraceFormatError('unsupported_format')
    tx = defaultdict(list)
    completed = defaultdict(int)
    completed_events = 0
    dropped_reported = False
    previous_time = None
    first_time = None
    last_time = None
    order_reversals = 0
    records = 0
    while True:
        head = source.read(RECORD.size)
        if not head:
            break
        if len(head) != RECORD.size:
            head += exact(source, RECORD.size - len(head))
        original, included, flags, drops, encoded_stamp = RECORD.unpack(head)
        stamp = encoded_stamp - BTSNOOP_EPOCH_2000
        records += 1
        if records > MAX_RECORDS or original > MAX_RECORD or included != original or stamp < 0:
            raise TraceFormatError('record_bounds')
        order_reversals += int(previous_time is not None and stamp < previous_time)
        previous_time = stamp
        first_time = stamp if first_time is None else min(stamp, first_time)
        last_time = stamp if last_time is None else max(stamp, last_time)
        dropped_reported |= bool(drops)
        opcode, index = flags & 0xffff, flags >> 16
        if index != adapter:
            discard(source, included)
            if records == 1 and ready is not None:
                ready()
            continue
        if opcode == 4:  # Outgoing ACL. Read the four-byte HCI header only.
            if included < 4 or included != original:
                raise TraceFormatError('short_acl')
            hci = exact(source, 4)
            handle_flags, length = struct.unpack('<HH', hci)
            if original != length + 4:
                raise TraceFormatError('acl_length')
            discard(source, included - 4)
            tx[handle_flags & 0x0fff].append(stamp)
        elif opcode == 3:  # HCI event; only completion metadata is consumed.
            if included < 2:
                raise TraceFormatError('short_event')
            event, length = exact(source, 2)
            if event == 0x13:
                if included != original or length != included - 2 or length < 1 or length > 253:
                    raise TraceFormatError('completed_length')
                count = exact(source, 1)[0]
                if count > 63 or length != 1 + count * 4:
                    raise TraceFormatError('completed_count')
                seen = set()
                for _ in range(count):
                    handle, packets = struct.unpack('<HH', exact(source, 4))
                    handle &= 0x0fff
                    if handle in seen:
                        raise TraceFormatError('completed_duplicate')
                    seen.add(handle)
                    completed[handle] += packets
                completed_events += 1
            else:
                discard(source, included - 2)
        else:
            discard(source, included)
        if records == 1 and ready is not None:
            ready()

    handles = list(tx)
    unique = len(handles) == 1
    times = sorted(tx[handles[0]]) if unique else []
    gaps = []
    excess = 0
    for before, after in zip(times, times[1:]):
        if after - before > GAP_US:
            if len(gaps) < MAX_GAPS:
                gaps.append({'at_unix_us': after + UNIX_FROM_2000_US,
                             'duration_us': after - before})
            else:
                excess += 1
    return {'schema': 1, 'scope': 'single_outgoing_acl_handle_unverified_edge' if unique else 'adapter_wide_only',
            'adapter_index': adapter, 'record_count': records,
            'outgoing_acl_count': sum(map(len, tx.values())), 'outgoing_handle_count': len(handles),
            'single_handle_completed_packets': completed.get(handles[0]) if unique else None,
            'completed_event_count': completed_events, 'reported_drops_nonzero': dropped_reported,
            'observer_loss_status': 'unknown', 'stream_integrity': 'framed_complete',
            'record_timestamp_order_reversals': order_reversals,
            'last_record_unix_us': last_time + UNIX_FROM_2000_US if last_time is not None else None,
            'first_record_unix_us': first_time + UNIX_FROM_2000_US if first_time is not None else None,
            'tx_gaps_over_15ms': gaps if unique else None,
            'tx_gaps_omitted': excess if unique else None,
            'interpretation': 'HCI host monitor only; not RF delivery, Edge receipt or jack playback'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--adapter', type=int, required=True, choices=range(16))
    parser.add_argument('--status-json', action='store_true')
    args = parser.parse_args()
    try:
        result = analyze(sys.stdin.buffer, args.adapter)
    except TraceFormatError as error:
        if args.status_json:
            print(json.dumps({'schema': 1, 'status': 'invalid_stream', 'reason': str(error)}))
            return 2
        parser.error(str(error))
    print(json.dumps(result, allow_nan=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
