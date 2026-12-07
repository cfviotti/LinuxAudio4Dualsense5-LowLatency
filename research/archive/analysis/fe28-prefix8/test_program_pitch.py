"""Closed stereo/anchor fixtures for the read-only Program pitch check."""

from array import array
import json
import math
from pathlib import Path
from runpy import run_path
import sys
import tempfile
import unittest
import wave


HERE = Path(__file__).resolve().parent
PITCH = run_path(str(HERE / 'program_pitch.py'))


def fixture(directory, edge_ratio):
    frames = PITCH['PERIOD'] * 6
    pcm = array('h', [0]) * (frames * 2)
    for repeat in range(6):
        base = repeat * PITCH['PERIOD']
        for _, start, stop, notes in PITCH['NOTES']:
            first = round(start * PITCH['RATE'] / 1000)
            length = round((stop - start) * PITCH['RATE'] / 1000)
            for channel, branch in ((0, 'edge'), (1, 'deck')):
                frequency = notes[branch] * (edge_ratio if branch == 'edge' else 1)
                for offset in range(length):
                    t = offset / PITCH['RATE']
                    pcm[2 * (base + first + offset) + channel] = round(
                        7000 * math.exp(-t * 9) * math.sin(math.tau * frequency * t))
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(directory / 'line-in.wav'), 'wb') as output:
        output.setparams((2, 2, PITCH['RATE'], 0, 'NONE', 'not compressed'))
        output.writeframes(pcm.tobytes())
    (directory / 'run.json').write_text(json.dumps(
        {'options': {'probe': 'program'}, 'sample_rate': PITCH['RATE'],
         'harness_sha256': PITCH['HARNESS_SHA256']}))
    with (directory / 'windows.jsonl').open('w') as output:
        for repeat in range(6):
            for start in (0, 4000):
                output.write(json.dumps({'reason': 'matched', 'match': 1,
                    'gap_ms': 0, 'deck_gap_ms': 0,
                    'anchor': {'edge_phase': start, 'deck_phase': start,
                               'adc_frame_end': repeat * PITCH['PERIOD'] + start + 4000}}) + '\n')


class ProgramPitch(unittest.TestCase):
    def check(self, edge_ratio):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            fixture(directory, edge_ratio)
            result = PITCH['score_capture'](directory)
        for note in result['results'].values():
            self.assertAlmostEqual(note['deck']['ratio'], 1, delta=.015)
            self.assertAlmostEqual(note['edge']['ratio'], edge_ratio, delta=.015)

    def test_nominal(self):
        self.check(1)

    def test_gross_shift_only_on_edge(self):
        self.check(1.0667)


if __name__ == '__main__':
    unittest.main()
