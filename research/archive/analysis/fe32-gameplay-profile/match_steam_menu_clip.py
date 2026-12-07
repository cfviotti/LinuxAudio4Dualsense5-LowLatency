"""Compare a pinned Steam UI sound with known positions in saved paired PCM."""

import argparse
from array import array
import hashlib
import json
import math
from pathlib import Path
from statistics import mean
import subprocess
import wave


ASSET = Path.home() / '.local/share/Steam/steamui/sounds/deck_ui_side_menu_fly_in.wav'
ASSET_SHA256 = 'ab44148f6dde74c20f477dbdde517300c69776aa23c492ceaa87f5826c9a089e'
RATE = 8000
WIDTH = 3300
ASSET_START = 544
PERIOD = 8192


def dot(left, right):
    return sum(a * b for a, b in zip(left, right))


def center(samples):
    midpoint = mean(samples)
    return [value - midpoint for value in samples]


def difference(samples):
    return [b - a for a, b in zip(samples, samples[2:])]


def correlation(left, right):
    return dot(left, right) / math.sqrt(max(1, dot(left, left) * dot(right, right)))


def remove(samples, template, gain):
    return [value - gain * reference for value, reference in zip(samples, template)]


def left_window(recording, first):
    recording.setpos(first)
    return center(array('h', recording.readframes(WIDTH))[::2])


def describe(recording, start, asset):
    observed = left_window(recording, start)
    nominal_clip = center(asset[ASSET_START:ASSET_START + WIDTH])
    corrected = difference(remove(observed, nominal_clip, dot(observed, nominal_clip) / dot(nominal_clip, nominal_clip)))
    repeats = (left_window(recording, start + cycle * PERIOD + shift)
               for cycle in (-3, -2, -1, 1, 2, 3) for shift in range(-3, 4))
    source = max(repeats, key=lambda window: correlation(corrected, difference(window)))
    source_power = dot(source, source)
    source_observed = dot(source, observed)

    def fit(offset):
        clip = center(asset[offset:offset + WIDTH])
        clip_power = dot(clip, clip)
        clip_observed = dot(clip, observed)
        shared = dot(source, clip)
        determinant = max(1, source_power * clip_power - shared * shared)
        source_gain = (clip_power * source_observed - shared * clip_observed) / determinant
        clip_gain = (source_power * clip_observed - shared * source_observed) / determinant
        residual = remove(observed, source, source_gain)
        source_recovery = remove(observed, clip, clip_gain)
        quarters = [correlation(center(clip[i:i + 825]), center(residual[i:i + 825]))
                    for i in range(0, WIDTH, 825)]
        return {'adc_frame': start, 'asset_frame': offset, 'clip_r': correlation(clip, residual),
                'clip_difference_r': correlation(difference(clip), difference(residual)),
                'clip_quarter_r': quarters, 'clip_gain': clip_gain, 'program_gain': source_gain,
                'program_r_before': correlation(observed, source),
                'program_r_after': correlation(source_recovery, source)}

    return max((fit(offset) for offset in range(ASSET_START - 3, ASSET_START + 4)),
               key=lambda result: result['clip_r'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('recording', type=Path)
    parser.add_argument('adc_frames', type=int, nargs='+', help='known starts, in 8 kHz ADC frames')
    parser.add_argument('--asset', type=Path, default=ASSET)
    args = parser.parse_args()
    if hashlib.sha256(args.asset.read_bytes()).hexdigest() != ASSET_SHA256:
        parser.error('The Steam sound must match the pinned local asset digest.')
    samples = subprocess.check_output(['/usr/bin/ffmpeg', '-nostdin', '-loglevel', 'error', '-threads', '1',
                                       '-i', str(args.asset), '-ac', '2', '-ar', str(RATE),
                                       '-f', 's16le', 'pipe:1'], timeout=5)
    left = array('h', samples)[::2]
    with wave.open(str(args.recording), 'rb') as recording:
        if (recording.getnchannels(), recording.getsampwidth(), recording.getframerate()) != (2, 2, RATE):
            parser.error('Expected a signed 16-bit stereo 8 kHz paired recording.')
        guard = 3 * PERIOD + 3
        if any(start < guard or start + WIDTH + guard > recording.getnframes() for start in args.adc_frames):
            parser.error('Each position needs three source repeats on both sides.')
        print(json.dumps([describe(recording, start, left) for start in args.adc_frames], indent=2))


if __name__ == '__main__':
    main()
