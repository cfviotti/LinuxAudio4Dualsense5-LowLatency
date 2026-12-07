"""Generate paired Program-like receipts for conservative startup detection."""

from array import array
import json
from pathlib import Path
from random import Random
from runpy import run_path
import sys
from tempfile import TemporaryDirectory
import unittest
import wave


AUDIT = run_path(str(Path(__file__).with_name('audit.py')))['audit']


def fixture(folder, *, edge_gap=(), deck_gap=(), edge_onset=960):
    random = Random(81)
    refs = {key: [random.randrange(-5000, 5001) for _ in range(8192)] for key in ('edge', 'deck')}
    origin, count, accepted = 960, 10400, 6400
    pcm = array('h')
    for index in range(count):
        for branch, outage, onset, scale in (('edge', edge_gap, edge_onset, .65), ('deck', deck_gap, origin, -.4)):
            silent = index < onset or any(begin <= index < end for begin, end in outage)
            sample = random.randrange(-3, 4) if silent else round(scale * refs[branch][(index - origin) % 8192])
            pcm.append(sample)
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(folder / 'line-in.wav'), 'wb') as recording:
        recording.setparams((2, 2, 8000, 0, 'NONE', 'not compressed'))
        recording.writeframes(pcm.tobytes())
    (folder / 'run.json').write_text('{"options":{"probe":"program"}}')
    (folder / 'references.json').write_text(json.dumps(refs))
    anchor = {'adc_frame_end': count, 'edge_phase': accepted - origin, 'deck_phase': accepted - origin}
    row = dict(window_frames=count - accepted, anchor=anchor, delay_ms=0, **{
        key: {'status': 'available'} for key in ('integrity', 'deck_integrity', 'gap_comparison')})
    (folder / 'windows.jsonl').write_text(json.dumps(row) + '\n')


class StartupAuditTest(unittest.TestCase):
    def measure(self, **kwargs):
        scratch = Path.home() / '.cache/edge-research/work-tmp'
        scratch.mkdir(mode=0o700, parents=True, exist_ok=True)
        with TemporaryDirectory(dir=scratch) as root:
            folder = Path(root)
            fixture(folder, **kwargs)
            return AUDIT(folder)

    def test_early_dropout_after_both_locked_is_found_before_formal_scoring(self):
        row = self.measure(edge_gap=[(5840, 6240)])
        self.assertEqual(row['first_scored_window_adc_ms'], [800, 1300])
        self.assertEqual(row['status'], 'confirmed_early_edge_gap')
        self.assertEqual({key: row['events'][0][key] for key in ('start_adc_ms', 'end_adc_ms', 'lower_bound_duration_ms')},
                         {'start_adc_ms': 730, 'end_adc_ms': 780, 'lower_bound_duration_ms': 50})
        self.assertLess(row['events'][0]['worst_edge_residual_db'], -20)

    def test_shared_silence_or_missing_pre_score_lock_stays_unverified(self):
        row = self.measure(edge_gap=[(2400, 2800)], deck_gap=[(2400, 2800)])
        self.assertEqual((row['status'], row['reason'], row['events']),
                         ('unverified', 'post_lock_waveform_unverified', []))
        row = self.measure(edge_onset=6400)
        self.assertEqual((row['status'], row['reason'], row['events']),
                         ('unverified', 'no_source_lock_on_both_branches_before_scoring', []))

    def test_clean_after_lock_never_labels_earliest_silence_as_gap(self):
        row = self.measure()
        self.assertEqual(row['status'], 'no_confirmed_gap_in_audited_startup')
        self.assertEqual(row['pre_lock_unverified_ms'], 150)
        self.assertEqual(row['events'], [])


if __name__ == '__main__':
    unittest.main()
