"""Synthetic prefix controls for the live fail-only screen."""

from pathlib import Path
from runpy import run_path
import unittest


E = run_path(str(Path(__file__).with_name('early_reject.py')))
NS = 1_000_000_000


class EarlyReject(unittest.TestCase):
    def setUp(self):
        origin = NS*100
        offset = NS*1_000
        self.rows = []
        for start in range(0, 8_000*95, 2_000):
            self.rows.append({'anchor': {'adc_frame_end': start+4_000, 'capture_id': 'test',
                                        'probe_revision': 0, 'continuity': 0}, 'epoch': 1,
                              'window_frames': 4_000, 'deck_ms': 6.0, 'edge_ms': 10.0,
                              'delay_ms': 6.0 if start >= 70*8_000 else 4.0, 'uncertainty_ms': 0.8,
                              'integrity': {'status': 'available'}, 'deck_integrity': {'status': 'available'},
                              'gap_comparison': {'status': 'available'}})
        self.adc = [[index*480, 480, index*480, (origin+offset+index*10_000_000)//100, 0]
                    for index in range(9_500)]
        self.clocks = [{'deck_send_ns': t-1_000_000, 'deck_receive_ns': t+1_000_000,
                        'windows_receive_ns': t+offset, 'windows_send_ns': t+offset}
                       for t in range(origin, origin+95*NS, NS)]
        self.starts = {0: None, 1: origin+37*NS, 2: origin+69*NS}
        self.now = origin+89*NS

    def reject(self, **options):
        return E['reject'](self.rows, self.adc, self.clocks, self.starts, self.now, **options)

    def test_late_absolute_vote_keeps_paired_proof(self):
        paired = self.reject(target=('added_same_pairs_ms', 1))
        self.assertEqual(paired['metric'], 'added_same_pairs_ms')
        votes = set(paired['majority_window_end_frames'])
        last = max(votes)
        for row in self.rows:
            end = row['anchor']['adc_frame_end']
            if end in votes and end != last:
                row['edge_ms'] = 12.0
        self.assertIsNone(self.reject(target=('edge_ms', 1)))
        row = next(row for row in self.rows if row['anchor']['adc_frame_end'] == last)
        row['edge_ms'] = 12.0
        self.assertEqual(self.reject()['metric'], 'edge_ms')
        proof, confirmed = E['confirm'](paired, self.rows, self.adc, self.clocks, self.starts)
        self.assertTrue(confirmed)
        self.assertEqual(proof['metric'], 'added_same_pairs_ms')

    def test_unfinished_timing_never_supplies_votes(self):
        for row in self.rows:
            if row['anchor']['adc_frame_end']>70*8_000:
                del row['uncertainty_ms']
        self.assertIsNone(self.reject())

    def test_conflicting_clock_and_changed_domain_are_inconclusive(self):
        conflicting = self.clocks[-1] | {'windows_send_ns': self.clocks[-1]['windows_send_ns']+10*NS,
                                        'windows_receive_ns': self.clocks[-1]['windows_receive_ns']+10*NS}
        self.clocks.append(conflicting)
        self.assertIsNone(self.reject())
        self.clocks.pop()
        self.rows[-1]['anchor']['continuity'] = 1
        self.assertIsNone(self.reject())


if __name__ == '__main__':
    unittest.main()
