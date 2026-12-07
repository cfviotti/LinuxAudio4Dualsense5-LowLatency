"""Streaming stereo float-to-8 kHz PCM conversion with native-clock mapping.

Uses local libsamplerate; opens no device or network. PCM remains in memory.
Native/QPC mappings describe nominal output sample centers, not filter support
or an independently calibrated jack latency.
"""
from array import array
import ctypes as ct
from dataclasses import dataclass
from fractions import Fraction
import math
import sys


OUTPUT_RATE = 8000
SINC_FASTEST = 2


class SrcData(ct.Structure):
    _fields_ = [
        ('data_in', ct.POINTER(ct.c_float)),
        ('data_out', ct.POINTER(ct.c_float)),
        ('input_frames', ct.c_long),
        ('output_frames', ct.c_long),
        ('input_frames_used', ct.c_long),
        ('output_frames_gen', ct.c_long),
        ('end_of_input', ct.c_int),
        ('src_ratio', ct.c_double),
    ]


@dataclass(frozen=True)
class QpcSpan:
    output_start: int
    output_end: int
    native_start: Fraction
    qpc_start_100ns: Fraction | None
    flags: int
    timing_valid: bool
    discontinuity: bool


@dataclass(frozen=True)
class ResampledChunk:
    pcm: bytes
    output_start: int
    frames: int
    spans: tuple[QpcSpan, ...]
    clipped_samples: int


class StereoResampler:
    """Feed native WASAPI Packets, then call finish() and close().

    PCM order remains ADC left then right. Each push may produce no frames
    while the sinc converter buffers. Output center j maps exactly to the
    rational nominal input position j * input_rate / 8000. Timestamp spans
    never interpolate across separate native packets. A native sample gap
    stops conversion before the sinc filter can mix samples across the gap.
    """
    def __init__(self, input_rate):
        if input_rate not in (44100, 48000) or sys.byteorder != 'little':
            raise ValueError('Expected little-endian native 44.1 or 48 kHz.')
        self.input_rate = input_rate
        self.lib = ct.CDLL('libsamplerate.so.0')
        self.lib.src_new.argtypes = [ct.c_int, ct.c_int, ct.POINTER(ct.c_int)]
        self.lib.src_new.restype = ct.c_void_p
        self.lib.src_process.argtypes = [ct.c_void_p, ct.POINTER(SrcData)]
        self.lib.src_process.restype = ct.c_int
        self.lib.src_delete.argtypes = [ct.c_void_p]
        self.lib.src_delete.restype = ct.c_void_p
        error = ct.c_int()
        self.state = self.lib.src_new(SINC_FASTEST, 2, ct.byref(error))
        if not self.state or error.value:
            raise RuntimeError('Could not initialize stereo sample-rate converter.')
        self.input_end = 0
        self.output_end = 0
        self.packets = []
        self.previous_device_end = None
        self.previous_qpc = None
        self.previous_frames = None
        self.finished = False
        self.pending = None

    def _convert(self, samples, final):
        data = (ct.c_float * len(samples)).from_buffer(samples) if samples else None
        consumed = 0
        output = array('f')
        while True:
            remaining = len(samples) // 2 - consumed
            capacity = max(1024, math.ceil(remaining * OUTPUT_RATE / self.input_rate) + 512)
            dest = (ct.c_float * (capacity * 2))()
            pointer = (ct.cast(ct.byref(data, consumed * 2 * ct.sizeof(ct.c_float)), ct.POINTER(ct.c_float))
                       if remaining else None)
            args = SrcData(pointer, dest, remaining, capacity, 0, 0,
                           int(final), OUTPUT_RATE / self.input_rate)
            rc = self.lib.src_process(self.state, ct.byref(args))
            if rc != 0 or not 0 <= args.input_frames_used <= remaining:
                raise RuntimeError('Sample-rate conversion failed.')
            if not 0 <= args.output_frames_gen <= capacity:
                raise RuntimeError('Sample-rate converter returned invalid length.')
            consumed += args.input_frames_used
            output.extend(dest[:args.output_frames_gen * 2])
            if consumed == len(samples) // 2 and (not final or args.output_frames_gen < capacity):
                break
            if not args.input_frames_used and not args.output_frames_gen:
                raise RuntimeError('Sample-rate converter made no progress.')
        return output

    def _spans(self, start, end):
        spans = []
        cursor = start
        while cursor < end:
            native = Fraction(cursor * self.input_rate, OUTPUT_RATE)
            packet = next((p for p in self.packets if p['first'] <= native < p['end']), None)
            if packet is None:
                raise ValueError('Output center has no retained native packet.')
            limit = min(end, (packet['end'] * OUTPUT_RATE + self.input_rate - 1) // self.input_rate)
            valid = bool(packet['qpc'] and not (packet['flags'] & 5) and not packet['discontinuity'])
            qpc = None
            if valid:
                qpc = Fraction(packet['qpc']) + (native - packet['first']) * Fraction(10_000_000, self.input_rate)
            spans.append(QpcSpan(cursor, limit, native, qpc, packet['flags'], valid,
                                 packet['discontinuity']))
            cursor = limit
        # Keep a short history for converter buffering; a center before the
        # retained boundary would be rejected above rather than guessed.
        self.packets = [p for p in self.packets if p['end'] * OUTPUT_RATE > end * self.input_rate]
        return tuple(spans)

    def _chunk(self, output, clipped):
        if len(output) % 2 or any(not math.isfinite(x) for x in output):
            raise ValueError('Invalid converted PCM.')
        start = self.output_end
        frames = len(output) // 2
        self.output_end += frames
        pcm = array('h')
        for value in output:
            pcm.append(max(-32768, min(32767, round(value * 32768))))
        spans = self._spans(start, self.output_end) if frames else ()
        return ResampledChunk(pcm.tobytes(), start, frames, spans, clipped)

    def push(self, packet):
        if self.finished or not self.state:
            raise RuntimeError('Converter already finished or closed.')
        if (packet.first_frame != self.input_end or not 0 < packet.frames <= self.input_rate * 2 or
                len(packet.payload) != packet.frames * 8 or packet.flags & ~7):
            raise ValueError('Invalid native packet framing.')
        if packet.first_frame and packet.flags & 1:
            raise ValueError('Windows flagged a Line In capture gap. The probe stopped and retained earlier readings.')
        if (not packet.flags & 4 and self.previous_device_end is not None
                and packet.device_position != self.previous_device_end):
            raise ValueError('The Windows Line In sample position jumped. The probe stopped and retained earlier readings.')
        samples = array('f')
        samples.frombytes(packet.payload)
        if any(not math.isfinite(x) for x in samples):
            raise ValueError('Native float PCM contains nonfinite samples.')
        if packet.flags & 2 and any(x != 0 for x in samples):
            raise ValueError('Native silent packet contains nonzero PCM.')
        clipped = sum(abs(x) >= .999 for x in samples)
        discontinuity = bool(packet.flags & 1)
        if self.previous_qpc is not None and not (packet.flags & 4):
            expected_qpc = (Fraction(self.previous_qpc) +
                            Fraction(self.previous_frames * 10_000_000, self.input_rate))
            if packet.qpc_100ns <= self.previous_qpc or abs(packet.qpc_100ns - expected_qpc) > 20_000:
                discontinuity = True
        self.packets.append({'first': packet.first_frame, 'end': packet.first_frame + packet.frames,
                             'qpc': packet.qpc_100ns, 'flags': packet.flags,
                             'discontinuity': discontinuity})
        self.input_end += packet.frames
        self.previous_device_end = None if packet.flags & 4 else packet.device_position + packet.frames
        self.previous_qpc = None if packet.flags & 4 or not packet.qpc_100ns else packet.qpc_100ns
        self.previous_frames = packet.frames
        previous = self.pending
        self.pending = (samples, clipped)
        if previous is None:
            return ResampledChunk(b'', self.output_end, 0, (), 0)
        return self._chunk(self._convert(previous[0], False), previous[1])

    def finish(self):
        if self.finished or not self.state:
            raise RuntimeError('Converter already finished or closed.')
        self.finished = True
        if self.pending is None:
            return ResampledChunk(b'', self.output_end, 0, (), 0)
        samples, clipped = self.pending
        self.pending = None
        return self._chunk(self._convert(samples, True), clipped)

    def close(self):
        if self.state:
            self.lib.src_delete(self.state)
            self.state = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()
        return False
