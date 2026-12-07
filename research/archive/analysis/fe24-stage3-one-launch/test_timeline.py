"""Closed scalar fixtures; no game, recorder, or device is opened."""
from pathlib import Path
from runpy import run_path
import unittest


V = run_path(str(Path(__file__).with_name('timeline.py')))
S = 1_000_000_000
OFFSETS = (0, 31, 32, 33, 65, 66, 67, 89, 90, 91, 92, 124, 125)


def fixture():
    base = 1_000_000_000_000
    events = []
    for index, (step, offset) in enumerate(zip(V['STEPS'], OFFSETS)):
        row = {'step': step, 'mono_ns': base + offset*S, 'capture_id': 'owned-1',
               'program_node_serial': 42, 'sender_stream': 9}
        if 2 <= index <= 10:
            row.update(game_pid=123, game_birth_ticks=456, game_stream_index=7)
        events.append(row)
    assessment = {'capture_id': 'owned-1',
                  'clock_bounded_start_ns': base + 67*S + 200_000_000,
                  'clock_bounded_end_ns': base + 88*S + 800_000_000,
                  'analysis_domain_adc_s': [0.0, 21.6],
                  'unknown_intervals_adc_s': [], 'status': 'screened',
                  'known_slices': 1080, 'candidate_slices': 0,
                  'recorder_cleanup': True}
    return events, assessment


class OneLaunchTimeline(unittest.TestCase):
    def test_one_capture_one_game_one_exit_with_clean_overlap(self):
        events, assessment = fixture()
        result = V['verify'](events, assessment)
        self.assertEqual((result['launches'], result['exits'],
                          result['unmuted_longest_assessed_s']), (1, 1, 21.6))
        self.assertIn('raw and analog proof required', result['scope'])

    def test_second_launch_or_changed_owner_is_not_one_run(self):
        events, assessment = fixture()
        events.insert(7, dict(events[2], mono_ns=events[6]['mono_ns']+1000))
        with self.assertRaisesRegex(ValueError, 'one game launch'):
            V['verify'](events, assessment)
        events, assessment = fixture()
        events[8]['game_birth_ticks'] += 1
        with self.assertRaisesRegex(ValueError, 'process or stream changed'):
            V['verify'](events, assessment)

    def test_post_exit_must_follow_probe_restore_and_last_thirty_seconds(self):
        events, assessment = fixture()
        events[10]['mono_ns'] = events[9]['mono_ns'] - 1
        with self.assertRaisesRegex(ValueError, 'strictly ordered'):
            V['verify'](events, assessment)
        events, assessment = fixture()
        events[11]['mono_ns'] = events[10]['mono_ns'] + 29*S
        with self.assertRaisesRegex(ValueError, 'shorter than 30 seconds'):
            V['verify'](events, assessment)

    def test_clock_bounded_audio_and_contiguous_assessed_span(self):
        events, assessment = fixture()
        assessment['capture_id'] = 'second-recorder'
        with self.assertRaisesRegex(ValueError, 'different capture'):
            V['verify'](events, assessment)
        assessment['capture_id'] = 'owned-1'
        assessment['unknown_intervals_adc_s'] = [[9.0, 14.0]]
        with self.assertRaisesRegex(ValueError, 'clean assessable audio'):
            V['verify'](events, assessment)
        assessment['unknown_intervals_adc_s'] = []
        assessment['clock_bounded_start_ns'] = events[5]['mono_ns']
        with self.assertRaisesRegex(ValueError, 'inside the live game'):
            V['verify'](events, assessment)


if __name__ == '__main__':
    unittest.main()
