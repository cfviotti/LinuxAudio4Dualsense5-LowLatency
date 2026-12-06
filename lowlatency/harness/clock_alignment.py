"""Bound a WASAPI capture event on Deck monotonic time without assuming symmetric I/O."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Echo:
    deck_send_ns: int
    windows_receive_ns: int
    windows_send_ns: int
    deck_receive_ns: int


def deck_bounds(windows_ns, echoes, *, relative_drift_ppm, stamp_error_ns=0):
    """Return inclusive Deck-ns bounds for one Windows performance-counter time.

    Clock rates may differ by up to relative_drift_ppm over these exchanges.
    stamp_error_ns is a per-clock-read allowance, separate from ADC and
    waveform-event localization error. Use echoes from the same uninterrupted
    Deck and Windows clock epochs. Unbracketed events are rejected.
    """
    if not 0 <= relative_drift_ppm < 1_000_000 or stamp_error_ns < 0:
        raise ValueError('Invalid timestamp or relative drift bound.')
    if not echoes or any(e.deck_send_ns > e.deck_receive_ns or e.windows_receive_ns > e.windows_send_ns
                         for e in echoes):
        raise ValueError('Timestamp echoes are absent or unordered.')
    if not (any(e.windows_send_ns <= windows_ns for e in echoes)
            and any(e.windows_receive_ns >= windows_ns for e in echoes)):
        raise ValueError('The event is not bracketed by clock exchanges.')

    # W - D has a lower bound at Windows send and an upper bound at Windows
    # receive. Propagate each constraint to the event using elapsed W time.
    def drift(at):
        return (abs(windows_ns - at) * relative_drift_ppm + 999_999) // 1_000_000

    uncertainty = 2 * stamp_error_ns
    lower = max(e.windows_send_ns - e.deck_receive_ns - drift(e.windows_send_ns) - uncertainty
                for e in echoes)
    upper = min(e.windows_receive_ns - e.deck_send_ns + drift(e.windows_receive_ns) + uncertainty
                for e in echoes)
    if lower > upper:
        raise ValueError('Clock constraints conflict. Check drift, startup, resume and timestamp validity.')
    return windows_ns - upper, windows_ns - lower


def packet_frame_qpc_ns(frame, *, first_frame, frame_count, qpc_100ns, sample_rate):
    """Project a native PCM frame from one known-good WASAPI packet timestamp."""
    elapsed = frame - first_frame
    if not 0 <= elapsed < frame_count or qpc_100ns <= 0 or sample_rate <= 0:
        raise ValueError('Frame is outside the valid packet or the packet clock is unknown.')
    return qpc_100ns * 100 + round(elapsed * 1_000_000_000 / sample_rate)
