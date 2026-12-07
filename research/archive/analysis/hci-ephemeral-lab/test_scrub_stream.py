#!/usr/bin/env python3
"""Synthetic framing/privacy controls; no host Bluetooth or privilege."""

from io import BytesIO
from pathlib import Path
from runpy import run_path
import struct
import subprocess
import sys
import unittest


LAB = run_path(str(Path(__file__).with_name('scrub_stream.py')))


def packet(opcode, index, stamp, body, *, drops=0, original=None):
    length = len(body) if original is None else original
    return struct.pack('>IIIIQ', length, len(body), index << 16 | opcode, drops, stamp + 0x00E03AB44A676000) + body


def acl(handle, payload=b'private-headphone-or-microphone-payload'):
    return struct.pack('<HH', handle, len(payload)) + payload


def fixture(*records):
    return BytesIO(struct.pack('>8sII', b'btsnoop\0', 1, 2001) + b''.join(records))


class ScrubStreamTests(unittest.TestCase):
    def test_single_handle_and_no_payload_output(self):
        completion = b'\x13\x05\x01' + struct.pack('<HH', 0x0042, 2)
        stream = fixture(packet(4, 0, 1_000_000, acl(0x0042)),
                         packet(5, 0, 1_005_000, b'PRIVATE_INBOUND_MICROPHONE'),
                         packet(4, 0, 1_020_000, acl(0x0042)),
                         packet(3, 0, 1_021_000, completion))
        result = LAB['analyze'](stream, 0)
        self.assertEqual(result['outgoing_acl_count'], 2)
        self.assertEqual(result['single_handle_completed_packets'], 2)
        self.assertEqual(result['tx_gaps_over_15ms'][0]['duration_us'], 20_000)
        self.assertEqual(result['observer_loss_status'], 'unknown')
        self.assertNotIn('PRIVATE', str(result))
        self.assertNotIn('0x0042', str(result))

    def test_multi_handle_has_no_target_gap_or_completion(self):
        stream = fixture(packet(4, 0, 1_000_000, acl(0x0042)),
                         packet(4, 0, 1_020_000, acl(0x0043)))
        result = LAB['analyze'](stream, 0)
        self.assertEqual(result['scope'], 'adapter_wide_only')
        self.assertIsNone(result['tx_gaps_over_15ms'])

    def test_drop_and_wrong_adapter(self):
        stream = fixture(packet(4, 1, 1_000_000, acl(0x0042)),
                         packet(4, 0, 1_010_000, acl(0x0042), drops=1))
        result = LAB['analyze'](stream, 0)
        self.assertEqual(result['outgoing_acl_count'], 1)
        self.assertTrue(result['reported_drops_nonzero'])
        self.assertEqual(result['observer_loss_status'], 'unknown')

    def test_truncated_or_malformed_fails_closed(self):
        cases = [fixture(packet(4, 0, 1_000_000, acl(0x0042))[:-1]),
                 fixture(packet(4, 0, 1_000_000, acl(0x0042), original=999))]
        for stream in cases:
            with self.subTest(case=cases.index(stream)), self.assertRaises(ValueError):
                LAB['analyze'](stream, 0)

    def test_reordered_timestamps_are_reported_and_sort_for_gap_math(self):
        stream = fixture(packet(4, 0, 2_020_000, acl(0x0042)),
                         packet(4, 0, 2_000_000, acl(0x0042)))
        result = LAB['analyze'](stream, 0)
        self.assertEqual(result['record_timestamp_order_reversals'], 1)
        self.assertEqual(result['tx_gaps_over_15ms'][0]['duration_us'], 20_000)

    def test_invalid_cli_outputs_static_category(self):
        result = subprocess.run([sys.executable, '-I', '-B',
                                 str(Path(__file__).with_name('scrub_stream.py')),
                                 '--adapter', '0', '--status-json'], input=b'PRIVATE',
                                capture_output=True, timeout=3)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(__import__('json').loads(result.stdout),
                         {'schema': 1, 'status': 'invalid_stream', 'reason': 'truncated'})
        self.assertNotIn(b'PRIVATE', result.stdout + result.stderr)

    def test_pipe_cli_emits_metadata_only(self):
        payload = b'private-headphone-samples'
        stream = fixture(packet(4, 0, 1_000_000, acl(0x0042, payload)))
        result = subprocess.run([sys.executable, '-I', '-B',
                                 str(Path(__file__).with_name('scrub_stream.py')),
                                 '--adapter', '0'], input=stream.getvalue(),
                                capture_output=True, timeout=3, check=True)
        self.assertNotIn(payload, result.stdout + result.stderr)
        self.assertEqual(__import__('json').loads(result.stdout)['outgoing_acl_count'], 1)


if __name__ == '__main__':
    unittest.main()
