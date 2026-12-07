"""Exercise bounded coverage and transport gaps with synthetic deck clock receipts."""

from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest


ALIGN = run_path(str(Path(__file__).resolve().with_name('align_hci_metadata.py')))
SECOND = 1_000_000_000
OFFSET = 1_790_000_000_000_000_000


def sample(monotonic, drift=0):
    return {'monotonic_before_ns': monotonic - 200, 'realtime_ns': OFFSET + monotonic + drift,
            'monotonic_after_ns': monotonic + 200}


def unix_ns(monotonic):
    return (OFFSET + monotonic) // 1000


def marker(index, moment):
    return {'marker_id': index, 'write_start_mono_ns': moment - 200,
            'write_end_mono_ns': moment + 200}


class AlignmentTest(unittest.TestCase):
    def setUp(self):
        first, last = 102 * SECOND, 118 * SECOND
        clock = dict(zip(ALIGN['CLOCK_KEYS'],
                         (sample(100 * SECOND), sample(100 * SECOND + 500), sample(120 * SECOND))))
        self.run = {'schema': 1, 'status': 'complete', 'comparison_status': 'exploratory_unverified_edge',
                    'deck_clock': clock,
                    'metadata': {'schema': 1, 'adapter_index': 0, 'stream_integrity': 'framed_complete',
                                 'scope': ALIGN['TRACE_SCOPE'], 'outgoing_handle_count': 1,
                                 'reported_drops_nonzero': False, 'record_timestamp_order_reversals': 0,
                                 'first_record_unix_us': unix_ns(first), 'last_record_unix_us': unix_ns(last),
                                 'tx_gaps_over_15ms': [{'at_unix_us': unix_ns(103 * SECOND + 12_000_000),
                                                        'duration_us': 17_000}],
                                 'tx_gaps_omitted': 2}}
        self.labels = [marker(i, point) for i, point in
                       enumerate((101 * SECOND, first, 103 * SECOND, 112 * SECOND, last, 119 * SECOND), 1)]

    def test_actual_record_bounds_and_retained_gaps(self):
        out = ALIGN['align'](self.run, self.labels)
        self.assertEqual(out['status'], 'exploratory_clock_aligned')
        self.assertEqual([out[k] for k in ('markers_inside_observed_span', 'markers_with_ambiguous_boundary',
                                          'markers_outside_observed_span')], [2, 2, 2])
        self.assertEqual(out['offset_envelope_width_ms'], 0.0004)
        self.assertEqual(out['omitted_tx_gaps_over_15ms'], 2)
        self.assertEqual(out['markers'][2]['possible_nearby_retained_tx_gaps'], 1)
        self.assertEqual(out['markers'][2]['longest_nearby_retained_tx_gap_ms'], 17)
        self.assertEqual(out['markers'][3]['possible_nearby_retained_tx_gaps'], 0)
        self.assertIsNone(out['markers'][4]['possible_nearby_retained_tx_gaps'])
        self.assertEqual(out['observer_loss_status'], 'unknown')

    def test_offset_jump_and_missing_samples_are_unverified(self):
        updated = self.run | {'deck_clock': self.run['deck_clock'] |
                              {'producer_stop_requested': sample(120 * SECOND, 1_000_000)}}
        self.assertEqual(ALIGN['align'](updated, self.labels)['reason'], 'clock_offset_unstable')
        self.assertEqual(ALIGN['align'](self.run | {'deck_clock': {}}, self.labels)['reason'],
                         'missing_clock_samples')

    def test_aggregation_rejects_other_handles_and_lost_or_unordered_observations(self):
        for patch, reason in [({'outgoing_handle_count': 2}, 'single_observed_outgoing_handle_missing'),
                              ({'reported_drops_nonzero': True}, 'reported_drops_or_missing_drop_status'),
                              ({'record_timestamp_order_reversals': 1}, 'observer_timestamp_order_unverified')]:
            with self.subTest(reason=reason):
                updated = self.run | {'metadata': self.run['metadata'] | patch}
                self.assertEqual(ALIGN['align'](updated, self.labels)['reason'], reason)

    def test_malformed_gaps_write_order_and_disjoint_clock_fail(self):
        damaged = deepcopy(self.run)
        damaged['metadata']['tx_gaps_over_15ms'][0]['duration_us'] = 200_000_000
        self.assertEqual(ALIGN['align'](damaged, self.labels)['reason'], 'invalid_gap_or_sender_labels')
        self.assertEqual(ALIGN['align'](self.run, self.labels[::-1])['reason'], 'invalid_gap_or_sender_labels')
        damaged = deepcopy(self.run)
        damaged['metadata']['tx_gaps_over_15ms'] = []
        damaged['metadata']['first_record_unix_us'] += 33_000_000
        damaged['metadata']['last_record_unix_us'] += 33_000_000
        self.assertEqual(ALIGN['align'](damaged, self.labels)['reason'],
                         'observer_record_span_disagrees_with_producer_clock')


if __name__ == '__main__':
    unittest.main()
