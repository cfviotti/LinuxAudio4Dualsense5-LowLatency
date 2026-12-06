"""Match a saved stereo Line In recording using the live probe and resampler."""

from array import array
from hashlib import sha256
from pathlib import Path
import sys
import wave

from waveform import LIMIT_SECONDS, Matcher, RATE, normalize_options, probe


def wav_format(source):
    if (source.getnchannels() != 2 or source.getsampwidth() != 2
            or source.getcomptype() != "NONE" or sys.byteorder != "little"):
        raise ValueError("Use a stereo, signed 16-bit PCM WAV on a little-endian system.")
    return source.getframerate()


def converted_audio(source, frames, rate):
    """Decimate both channels together without inventing a host timestamp."""
    root = Path(__file__).resolve().parents[2]
    harness = root / "harness" if (root / "harness").is_dir() else root / "lowlatency/harness"
    sys.path.insert(0, str(harness))
    from resample_stream import StereoResampler
    from wasapi_stream import Packet

    with StereoResampler(rate) as resampler:
        frame = 0
        while frame < frames:
            length = min(frames - frame, 4096)
            pcm = source.readframes(length)
            if len(pcm) != length * 4:
                raise ValueError("The WAV ends before the requested interval.")
            words = array("h")
            words.frombytes(pcm)
            samples = array("f", (word / 32768 for word in words))
            # The PCM frame index provides the shared ADC order. This WAV
            # contains neither a verified packet clock nor a source time.
            yield resampler.push(Packet(frame, length, frame, 0, 0, samples.tobytes())).pcm
            frame += length
        yield resampler.finish().pcm


def match_wav(path, *, settings, start_seconds, duration_seconds):
    if start_seconds < 0 or not 1 <= duration_seconds <= LIMIT_SECONDS:
        raise ValueError(f"Choose a nonnegative start and a duration of 1 to {LIMIT_SECONDS} seconds.")
    settings = normalize_options(settings)
    if settings["probe"] not in ("program", "reference"):
        raise ValueError("Choose the Program or Reference probe for waveform integrity scoring.")
    deck, edge, source_pcm = probe(settings)
    width = RATE * settings["window_ms"] // 1000
    windows = []

    with wave.open(str(path), "rb") as source:
        rate = wav_format(source)
        if rate not in (44100, 48000):
            raise ValueError("Use one capture at 44.1 or 48 kHz, with Edge left and Deck right.")
        if (start_seconds + duration_seconds) * rate > source.getnframes():
            raise ValueError("The selected interval exceeds the WAV duration.")
        source.setpos(start_seconds * rate)
        matcher = Matcher(deck, edge, width, width // 2)
        pending = bytearray()
        start_frame = start_seconds * RATE
        end_frame = start_frame + width
        try:
            for pcm in converted_audio(source, duration_seconds * rate, rate):
                pending.extend(pcm)
                while len(pending) >= width * 4:
                    row, _ = matcher.read(pending[:width * 4], at_ms=end_frame * 1000 // RATE,
                                          timing_anchor=True, waveform_integrity=True)
                    row.update(window_frames=width, epoch=0)
                    row["anchor"].update(capture_id="offline-stereo", adc_frame_end=end_frame,
                                         continuity=0, probe_revision=0)
                    windows.append(row)
                    del pending[:matcher.hop * 4]
                    end_frame += matcher.hop
        finally:
            matcher.close()

    return {"start_adc_seconds": start_seconds, "duration_seconds": duration_seconds,
            "input_sample_rate": rate, "capture_channels": ["Edge", "Deck"],
            "probe": settings["probe"], "level_db": settings["level_db"],
            "source_pcm_sha256": sha256(source_pcm).hexdigest(),
            "timing_basis": "WAV frame positions on one reported capture clock. Source timestamps and packet-loss evidence are unavailable.",
            "windows": windows}
