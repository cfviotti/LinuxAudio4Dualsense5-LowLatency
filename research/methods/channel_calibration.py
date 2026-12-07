"""Generate and analyze the direct stereo common-signal channel check."""

from array import array
from math import log10, sqrt
from random import Random
import wave

from wav_capture import wav_format


RATE = 48000
WINDOW = 4096
HOP = RATE // 4


def calibration_probe():
    """Preserve the seven-second historical stimulus and append a quiet tail."""
    noise = Random(4213)
    samples = array("h")
    filtered = 0.0
    sections = ((1.5, True, False), (1.5, False, True), (4, True, True))
    for seconds, play_left, play_right in sections:
        frames = round(seconds * RATE)
        for frame in range(frames):
            filtered = .65 * filtered + .35 * noise.randrange(-1300, 1301)
            envelope = min(1, frame / 1000, (frames - 1 - frame) / 1000)
            value = round(envelope * filtered)
            samples.extend((value if play_left else 0, value if play_right else 0))
    samples.extend(array("h", [0, 0]) * (2 * RATE))
    return samples.tobytes()


def correlation(left, right):
    energy = sqrt(sum(a * a for a in left) * sum(b * b for b in right))
    return sum(a * b for a, b in zip(left, right)) / energy if energy else 0


def channel_check(path):
    with wave.open(str(path), "rb") as recording:
        frames = recording.getnframes()
        if wav_format(recording) != RATE or not 9 * RATE <= frames <= 60 * RATE:
            raise ValueError("Use a 9 to 60 second stereo PCM WAV at 48 kHz with a quiet final second.")
        pcm = recording.readframes(frames)
        if len(pcm) != frames * 4:
            raise ValueError("The WAV is shorter than its header reports.")

    samples = array("h")
    samples.frombytes(pcm)
    left, right = (array("f", (sample / 32768 for sample in samples[channel::2]))
                   for channel in (0, 1))
    channel_levels = {}
    for name, branch in (("left", left), ("right", right)):
        peak = max(max(branch), -min(branch))
        channel_levels[name] = {"peak_dbfs": round(20 * log10(peak), 2) if peak else None,
                                "full_scale_samples": branch.count(-1) + branch.count(32767 / 32768)}
    floors = [sum(value * value for value in branch[-RATE:]) / RATE for branch in (left, right)]
    minimum = [max(1e-9, 16 * floor) for floor in floors]
    left_only, right_only, matches = [], [], []

    for start in range(HOP, frames - RATE, HOP):
        end = start + WINDOW
        left_chunk, right_chunk = left[start:end], right[start:end]
        left_power = sum(value * value for value in left_chunk) / WINDOW
        right_power = sum(value * value for value in right_chunk) / WINDOW
        if left_power >= minimum[0] and left_power >= 16 * right_power:
            left_only.append(start)
        if right_power >= minimum[1] and right_power >= 16 * left_power:
            right_only.append(start)
        if left_power < minimum[0] or right_power < minimum[1]:
            continue
        candidates = sorted((correlation(left_chunk, right[start + lag:end + lag]), lag)
                            for lag in range(-16, 17))
        value, lag = candidates[-1]
        if value > .9 and value - candidates[-2][0] > .02:
            matches.append({"adc_frame": start, "right_minus_left_samples": lag,
                            "correlation": round(value, 5)})

    stereo = (len(left_only) >= 3 and len(right_only) >= 3 and bool(matches)
              and max(left_only) < min(right_only) < max(right_only) < matches[0]["adc_frame"])
    at_full_scale = any(levels["full_scale_samples"] for levels in channel_levels.values())
    aligned = (stereo and not at_full_scale and len(matches) >= 5
               and all(row["right_minus_left_samples"] == 0 for row in matches))
    return {"sample_rate": RATE, "quiet_channel_power": floors, "channel_levels": channel_levels,
            "left_only_windows": left_only, "right_only_windows": right_only,
            "stereo_verified": stereo, "zero_skew_at_sample_resolution": aligned,
            "matched_windows": matches,
            "scope": "Combined Deck jack, cable and Windows ADC. WAV metadata does not establish native packet continuity."}
