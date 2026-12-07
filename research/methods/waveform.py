"""Signal generation and matching from the two-jack research harness."""

from array import array
import ctypes as ct
import math
import random
import statistics
import time


RATE = 8000
PERIOD = 8192
WINDOW = 4000
LIMIT_SECONDS = 480
STRONG_MATCH = .41
DEFAULT_OPTIONS = {'probe': 'soft', 'level_db': -26, 'window_ms': 500,
                   'duration_s': LIMIT_SECONDS, 'timing_anchor': False}
OPTIONAL_BOOLEANS = ('waveform_integrity', 'external_feeder')
OPTION_CHOICES = {'probe': ('soft', 'reference', 'pilot', 'program', 'prbs'), 'level_db': (-34, -30, -26, -22),
                  'window_ms': (250, 500, 750), 'duration_s': (60, 180, LIMIT_SECONDS)}
PRBS_FRAMES = 16 * 48000
PRBS_DECIMATION = 6
PRBS_ANALYSIS_FRAMES = PRBS_FRAMES // PRBS_DECIMATION
PRBS_FFT = 1 << 17
PILOT_BINS = {'edge': (997, 1543), 'deck': (683, 1229)}
PILOT_RATIOS = (.8333, .9, .9375, 1.0, 1.0667, 1.125, 1.2, 1.25, 1.3333)
PROGRAM_NOTES = {'deck': (165, 330, 392, 196, 659, 494, 247, 330),
                 'edge': (147, 294, 440, 220, 587, 349, 262, 294)}


class HarnessError(RuntimeError):
    """The required waveform matcher is unavailable."""


def normalize_options(options=None):
    if options is None:
        return DEFAULT_OPTIONS.copy()
    if not isinstance(options, dict) or options.keys() - DEFAULT_OPTIONS.keys() - set(OPTIONAL_BOOLEANS):
        raise ValueError('Unknown harness setting.')
    result = DEFAULT_OPTIONS.copy()
    for field, value in options.items():
        if field in ('timing_anchor', *OPTIONAL_BOOLEANS):
            if not isinstance(value, bool):
                raise ValueError(field.replace('_', ' ').capitalize() + ' must be on or off.')
        elif field == 'probe':
            if value not in OPTION_CHOICES[field]:
                raise ValueError('Unknown probe sound.')
        else:
            if str(value) not in {str(choice) for choice in OPTION_CHOICES[field]}:
                raise ValueError('Unsupported harness setting: ' + field)
            value = int(value)
        result[field] = value
    if result['probe'] == 'prbs':
        if result.get('external_feeder'):
            raise ValueError('The finite source-position probe uses the local one-pass feeder.')
        result['timing_anchor'] = True
    return result


def program_waveform(white, branch):
    """Repeatable plucks, attacks and quiet passages with branch-specific timing code."""
    starts_ms = (0, 92, 185, 414, 523, 652, 868, 946)
    lengths_ms = (144, 145, 173, 153, 143, 142, 104, 76)
    waveform = [0.0] * PERIOD
    for start, length, note in zip(starts_ms, lengths_ms, PROGRAM_NOTES[branch]):
        begin = round(start * RATE / 1000)
        count = round(length * RATE / 1000)
        for index in range(count):
            t = index / RATE
            offset = (begin + index) % PERIOD
            phase = math.tau * note * t
            pluck = (math.sin(phase) + .38 * math.sin(2 * phase)
                     + .25 * math.sin(3.01 * phase) + .10 * math.sin(5.02 * phase))
            end = (count - index) / RATE
            envelope = min(1, t / .006, end / .025) * math.exp(-t * 17)
            attack = .7 * white[offset] * min(1, t / .003, end / .01) * math.exp(-t * 95)
            waveform[offset] += envelope * pluck + attack
    for index in range(PERIOD):
        t = index / RATE
        # Fade the code in the two musical pauses. Keep some signal there
        # for alignment, and let the reference-aware gap test check energy.
        quiet = sum(max(0, 1 - abs(t - center) / width) ** 2
                    for center, width in ((.382, .115), (.828, .110)))
        code = (2 * white[index] + white[index - 1] + white[(index + 1) % PERIOD]) / 3
        waveform[index] += .85 * (1 - .88 * quiet) * code
    return waveform


def prbs_probe(level_db):
    """A one-pass Edge PRBS20 and an independent Deck reference at 48 kHz."""
    level = round(32768 * 10 ** (level_db / 20))
    deck_rand = random.Random(0x44E9C16)
    deck_bits = deck_rand.getrandbits(PRBS_FRAMES).to_bytes((PRBS_FRAMES + 7) // 8, 'little')
    deck = array('h')
    edge = array('h')
    state = 1
    for index in range(PRBS_FRAMES):
        deck.append(level if (deck_bits[index // 8] >> (index % 8)) & 1 else -level)
        edge.append(level if state & 1 else -level)
        state = (state >> 1) | (((state ^ (state >> 3)) & 1) << 19)
    pcm = array('h', [0]) * (PRBS_FRAMES * 2)
    pcm[::2], pcm[1::2] = deck, edge
    taps = (1, 2, 3, 4, 5, 6, 6, 5, 4, 3, 2, 1)
    tap_sum = sum(taps)

    def reference(samples):
        padded = array('h', [0]) * 6 + samples + array('h', [0]) * 6
        code = [round(sum(padded[i + j] * tap for j, tap in enumerate(taps)) / tap_sum)
                for i in range(0, PRBS_FRAMES, PRBS_DECIMATION)]
        return code + [0] * (PRBS_FFT - len(code))

    return reference(deck), reference(edge), pcm.tobytes()


def probe(options=None):
    options = normalize_options(options)
    if options['probe'] == 'prbs':
        return prbs_probe(options['level_db'])
    taps = (1, 2, 3, 4, 3, 2, 1) if options['probe'] == 'soft' else (23, 54, 23)
    level = 32768 * 10 ** (options['level_db'] / 20)

    def code(seed, branch):
        rng = random.Random(seed)
        white = [rng.uniform(-1, 1) for _ in range(PERIOD)]
        if options['probe'] == 'program':
            smooth = program_waveform(white, branch)
        else:
            half = len(taps) // 2
            smooth = [sum(tap * white[(i + j - half) % PERIOD] for j, tap in enumerate(taps))
                      for i in range(PERIOD)]
        if options['probe'] == 'pilot':
            bins = PILOT_BINS[branch]
            smooth = [value + 33 * sum(math.sin(math.tau * band * i / PERIOD) for band in bins)
                      for i, value in enumerate(smooth)]
        gain = level / math.sqrt(sum(v * v for v in smooth) / PERIOD)
        return [round(gain * v) for v in smooth]

    deck, edge = code(94462, 'deck'), code(73108, 'edge')
    pcm = array('h')
    for i in range(PERIOD):
        after = (i + 1) % PERIOD
        for part in range(6):
            pcm.append(round((deck[i] * (6 - part) + deck[after] * part) / 6))
            pcm.append(round((edge[i] * (6 - part) + edge[after] * part) / 6))
    return deck, edge, pcm.tobytes()


def quiet_gap_ms(expected, observed, *, spans=None):
    """Find quiet spans where the aligned probe was meant to carry energy."""
    block = RATE // 200  # 5 ms of evidence per energy comparison
    stride = max(1, RATE // 4000)

    def energy_reader(values):
        sums = [0.0]
        squares = [0.0]
        for value in values:
            sums.append(sums[-1] + value)
            squares.append(squares[-1] + value * value)

        def energy(offset):
            end = offset + block
            level = sums[end] - sums[offset]
            return max(0.0, squares[end] - squares[offset] - level * level / block)

        return energy

    if len(expected) != len(observed) or len(expected) < 2 * block:
        return None
    reference_energy = energy_reader(expected)
    captured_energy = energy_reader(observed)
    end = len(expected) - block
    reference_blocks = [(reference_energy(i), captured_energy(i)) for i in range(0, end + 1, block)]
    typical_reference = statistics.median(ref for ref, _ in reference_blocks)
    typical_capture = statistics.median(captured for _, captured in reference_blocks)
    if typical_reference <= 0 or typical_capture <= 0:
        return None
    # A weak source segment cannot prove that playback dropped. Estimate the
    # ordinary capture gain from blocks that had enough probe energy.
    reference_floor = .15 * typical_reference
    typical_gain = statistics.median(captured / ref for ref, captured in reference_blocks
                                     if ref >= reference_floor)
    if typical_gain <= 0:
        return None

    quiet_limit = .075 * typical_capture
    normalized_limit = .18 * typical_gain
    # A 10 ms candidate crosses at least one of the 5 ms grid points.
    # Avoid the denser timing search during ordinary clean playback.
    if not any(ref >= reference_floor and captured < quiet_limit and captured < normalized_limit * ref
               for ref, captured in reference_blocks):
        return None
    start = None
    longest = last_end = 0
    minimum = 2 * block - stride
    for offset in range(0, end + 1, stride):
        captured = captured_energy(offset)
        ref = reference_energy(offset) if captured < quiet_limit else 0.0
        quiet = ref >= reference_floor and captured < normalized_limit * ref
        if quiet:
            if start is None:
                start = offset
            last_end = offset + block
            longest = max(longest, last_end - start)
        else:
            if spans is not None and start is not None and last_end - start >= minimum:
                spans.append((start, last_end))
            start = None
    if spans is not None and start is not None and last_end - start >= minimum:
        spans.append((start, last_end))
    # One stride of tolerance lets a true 10 ms span cross a sampling offset.
    return round(1000 * longest / RATE) if longest >= minimum else None


class WaveformIntegrity:
    """Look for short departures from the dominant phase within a matched window."""

    block = RATE // 100
    hop = block // 2
    short_search = 2
    max_shift = RATE // 25
    min_shift = RATE // 500
    search_budget = 12

    def __init__(self, code):
        self.code = code
        sums, squares = [0], [0]
        for value in code[:PERIOD + self.block]:
            sums.append(sums[-1] + value)
            squares.append(squares[-1] + value * value)
        self.energy = [squares[i + self.block] - squares[i] - (sums[i + self.block] - sums[i]) ** 2 / self.block
                       for i in range(PERIOD)]

    @staticmethod
    def result(status, counts=None, events=None):
        return {'status': status, 'block_ms': 10, 'hop_ms': 5, 'counts': counts or {}, 'events': events or []}

    def score(self, phase, captured, power):
        reference = self.energy[phase]
        if reference == 0 or power == 0:
            return 0.0
        return sum(a * b for a, b in zip(self.code[phase:phase + self.block], captured)) / math.sqrt(reference * power)

    def alternative(self, phase, captured, power, polarity, reference_floor):
        scores = []
        for shift in range(-self.max_shift, self.max_shift + 1):
            alternate = (phase - shift) % PERIOD
            if abs(shift) >= self.min_shift and self.energy[alternate] >= reference_floor:
                scores.append((polarity * self.score(alternate, captured, power), shift))
        if not scores:
            return None
        best, shift = max(scores)
        competing = max((score for score, rival in scores if abs(rival - shift) > self.short_search), default=0)
        return shift if best >= .74 and best - competing >= .12 else None

    def inspect(self, phase, captured, polarity, *, matched_spans=None):
        offsets = range(0, len(captured) - self.block + 1, self.hop)
        blocks = []
        for offset in offsets:
            values = captured[offset:offset + self.block]
            mean = sum(values) / self.block
            centered = [value - mean for value in values]
            power = sum(value * value for value in centered)
            at = (phase + offset) % PERIOD
            nominal = max(polarity * self.score((at + shift) % PERIOD, centered, power)
                          for shift in range(-self.short_search, self.short_search + 1))
            blocks.append((offset, at, centered, power, nominal))
        typical_capture = statistics.median(power for _, _, _, power, _ in blocks)
        reference_floor = .15 * statistics.median(self.energy[at] for _, at, _, _, _ in blocks)
        trusted = [power / self.energy[at] for _, at, _, power, nominal in blocks
                   if self.energy[at] >= reference_floor and nominal >= .60]
        if len(trusted) < len(blocks) // 2 or typical_capture <= 0:
            return self.result('unverified')
        gain = statistics.median(trusted)
        evidence = []
        remaining = self.search_budget
        for offset, at, centered, power, nominal in blocks:
            reference = self.energy[at]
            kind, displacement = 'unknown', 0
            if reference >= reference_floor:
                if nominal >= .60:
                    kind = 'matched'
                elif power < .075 * typical_capture and power < .18 * gain * reference:
                    kind = 'mute'
                elif remaining > 0:
                    remaining -= 1
                    shift = self.alternative(at, centered, power, polarity, reference_floor)
                    if shift is not None:
                        kind, displacement = ('replay' if shift > 0 else 'skip'), shift
            evidence.append((offset, kind, displacement))
        return self.events(evidence, matched_spans=matched_spans)

    def events(self, evidence, *, matched_spans=None):
        counts = {kind: 0 for kind in ('matched', 'mute', 'replay', 'skip', 'unknown')}
        events = []
        start = 0
        while start < len(evidence):
            offset, kind, shift = evidence[start]
            end = start + 1
            while (end < len(evidence) and evidence[end][1] == kind
                   and abs(evidence[end][2] - shift) <= self.short_search):
                end += 1
            if kind in ('mute', 'replay', 'skip') and end - start >= 2:
                # A block that straddles a transition may match neither
                # phase. Inspect up to one hop farther on either side.
                nearby_before = evidence[max(0, start - 2):start]
                nearby_after = evidence[end:end + 2]
                bounded = (any(block[1] == 'matched' for block in nearby_before)
                           and any(block[1] == 'matched' for block in nearby_after))
                events.append({
                    'kind': kind, 'offset_ms': offset * 1000 / RATE,
                    'duration_ms': ((end - start - 1) * self.hop + self.block) * 1000 / RATE,
                    'shift_ms': shift * 1000 / RATE if kind != 'mute' else None,
                    'bounded': bounded,
                })
            elif kind in ('mute', 'replay', 'skip'):
                kind = 'unknown'
            if kind == 'matched' and matched_spans is not None:
                matched_spans.append((offset, evidence[end - 1][0] + self.block))
            counts[kind] += end - start
            start = end
        return self.result('available', counts, events)


def playback_candidates(gaps, integrity):
    candidates = [(start, end, 'mute', 'energy') for start, end in gaps]
    for event in integrity['events']:
        start = round(event['offset_ms'] * RATE / 1000)
        end = start + round(event['duration_ms'] * RATE / 1000)
        if event['kind'] != 'mute' or not any(a < end and b > start for a, b in gaps):
            candidates.append((start, end, event['kind'], 'waveform'))
    return sorted(candidates)


def compare_branch_candidates(edge, deck, deck_spans, delay_frames):
    def overlap(start, end, candidates):
        return max((max(0, min(end, b) - max(start, a)) for a, b, *_ in candidates), default=0)

    def ms(frames):
        return round(frames * 1000 / RATE, 3)

    def span(start, end, kind, detector):
        return {'offset_ms': ms(start), 'duration_ms': ms(end - start), 'kind': kind, 'detector': detector}

    comparisons = []
    for start, end, kind, detector in edge:
        event = span(start, end, kind, detector)
        simultaneous = overlap(start, end, deck)
        aligned_overlap = matched = None
        classification = 'unknown'
        if delay_frames is not None:
            deck_start, deck_end = start - delay_frames, end - delay_frames
            aligned_overlap = overlap(deck_start, deck_end, [row for row in deck if row[2] == kind])
            # Require most of this Edge candidate to coincide with a similar
            # Deck candidate, with stronger support than ADC simultaneity.
            if (aligned_overlap >= RATE // 100 and 2 * aligned_overlap >= end - start
                    and aligned_overlap >= simultaneous + RATE // 500):
                classification = 'source_overlap'
            matched = 0
            checked_until = deck_start
            for a, b in deck_spans:
                left, right = max(a, checked_until), min(b, deck_end)
                if right > left:
                    matched += right - left
                    checked_until = right
            if classification == 'unknown' and matched == end - start:
                if not simultaneous and not overlap(deck_start, deck_end, deck):
                    classification = 'edge_only'
        comparisons.append(event | {'classification': classification, 'adc_overlap_ms': ms(simultaneous),
                                    'source_overlap_ms': ms(aligned_overlap) if aligned_overlap is not None else None,
                                    'deck_matched_ms': ms(matched) if matched is not None else None})
    return {'status': 'available' if delay_frames is not None else 'unverified',
            'edge_events': comparisons, 'deck_events': [span(*candidate) for candidate in deck]}


class Matcher:
    """Match distinct rolling probes on one stereo recording clock."""

    def __init__(self, deck, edge, window=WINDOW, hop=None, *, pilot=False, linear_frames=None):
        lib = ct.CDLL('libfftw3.so.3')
        lib.fftw_plan_dft_r2c_1d.argtypes = (ct.c_int, ct.c_void_p, ct.c_void_p, ct.c_uint)
        lib.fftw_plan_dft_r2c_1d.restype = ct.c_void_p
        lib.fftw_plan_dft_c2r_1d.argtypes = lib.fftw_plan_dft_r2c_1d.argtypes
        lib.fftw_plan_dft_c2r_1d.restype = ct.c_void_p
        lib.fftw_execute.argtypes = lib.fftw_destroy_plan.argtypes = (ct.c_void_p,)
        lib.fftw_execute.restype = lib.fftw_destroy_plan.restype = None
        self.lib = lib
        self.period = len(deck)
        self.linear_frames = linear_frames
        self.source = (ct.c_double * self.period)()
        self.frequency = (ct.c_double * (self.period + 2))()
        self.output = (ct.c_double * self.period)()
        self.forward = lib.fftw_plan_dft_r2c_1d(self.period, self.source, self.frequency, 64)
        self.inverse = lib.fftw_plan_dft_c2r_1d(self.period, self.frequency, self.output, 64)
        if not self.forward or not self.inverse:
            self.close()
            raise HarnessError('Could not initialize the waveform analyzer.')
        self.refs = [self.prepare(code) for code in (edge, deck)]
        self.window = window
        self.hop = hop or window
        self.zeros = [0.0] * (self.period - window)
        self.position = 0
        self.last_strong = None
        self.pending = None
        self.pilot = pilot
        self.pilots = [None, None]
        self.integrity = [None, None]

    def close(self):
        for plan in (self.forward, self.inverse):
            if plan:
                self.lib.fftw_destroy_plan(plan)

    def prepare(self, code):
        self.source[:] = code
        self.lib.fftw_execute(self.forward)
        return code if self.linear_frames else code + code, self.frequency[:]

    def reset_tracking(self):
        self.last_strong = self.pending = None

    @staticmethod
    def correlation(ref, samples):
        mean_ref = sum(ref) / len(ref)
        mean_samples = sum(samples) / len(samples)
        xx = yy = xy = 0.0
        for a, b in zip(ref, samples):
            a -= mean_ref
            b -= mean_samples
            xx += a * a
            yy += b * b
            xy += a * b
        return xy / math.sqrt(xx * yy) if xx and yy else 0.0

    def match(self, channel, samples, *, gap_spans=None):
        self.pilots[channel] = None
        code, ref = self.refs[channel]
        window = self.window
        mean = sum(samples) / window
        centered = [x - mean for x in samples]
        energy = sum(x * x for x in centered)
        db = round(10 * math.log10(max(1e-10, energy / window / 32768**2)), 1)
        if max(map(abs, samples)) >= 32760:
            return None, 0.0, db, None, 'clipped'
        if db < -83:
            return None, 0.0, db, None, 'quiet'
        self.source[:window] = centered
        self.source[window:] = self.zeros
        self.lib.fftw_execute(self.forward)
        if self.pilot:
            branch = 'edge' if channel == 0 else 'deck'
            self.pilots[channel] = self.pilot_ratio(branch, energy)
        for i in range(0, self.period + 2, 2):
            real, imag = self.frequency[i], self.frequency[i + 1]
            self.frequency[i] = ref[i] * real + ref[i + 1] * imag
            self.frequency[i + 1] = ref[i + 1] * real - ref[i] * imag
        self.lib.fftw_execute(self.inverse)
        count = self.linear_frames - window + 1 if self.linear_frames else self.period
        peaks = list(map(abs, self.output[:count] if self.linear_frames else self.output))
        phase = max(range(count), key=peaks.__getitem__)
        expected = code[phase:phase + window]
        reference_energy = sum(x * x for x in expected) - sum(expected)**2 / window
        score = min(1.0, peaks[phase] / self.period / math.sqrt(energy * reference_energy)) if reference_energy else 0.0
        if score < .30:
            return None, score, db, None, 'weak'
        # Rule out equally good aliases, then require the same phase and
        # polarity in two disjoint parts of this window.
        if self.linear_frames:
            alternatives = peaks[:max(0, phase - 12)] + peaks[phase + 13:]
        else:
            left = (phase - 12) % self.period
            right = (phase + 13) % self.period
            alternatives = peaks[right:left] if right < left else peaks[:left] + peaks[right:]
        if peaks[phase] < 1.45 * max(alternatives):
            return None, score, db, None, 'ambiguous'
        direction = 1 if self.output[phase] > 0 else -1
        part = window // 4
        supported = sum(direction * self.correlation(expected[i:i + part], centered[i:i + part]) >= .16
                        for i in range(0, window - part + 1, part))
        if supported < 2:
            return None, score, db, None, 'weak'
        gap = quiet_gap_ms(expected, centered, spans=gap_spans) if channel == 0 or gap_spans is not None else None
        return phase, score, db, gap, 'matched'

    def pilot_ratio(self, branch, energy):
        """Validate two known spectral peaks without using a waveform match."""
        strengths = []
        for ratio in PILOT_RATIOS:
            peaks = []
            for band in PILOT_BINS[branch]:
                center = round(band * ratio)
                peaks.append(max(self.frequency[2 * k] ** 2 + self.frequency[2 * k + 1] ** 2
                                 for k in range(center - 5, center + 6)) / (self.window * energy))
            if min(peaks) >= .035 and sum(peaks) >= .15:
                strengths.append((sum(peaks), ratio))
        return max(strengths)[1] if strengths else None

    def read(self, raw, at_ms=None, *, timing_anchor=False, waveform_integrity=False):
        pcm = array('h')
        pcm.frombytes(raw)
        self.position += self.hop
        edge_pcm, deck_pcm = pcm[::2], pcm[1::2]
        edge_gaps, deck_gaps = ([], []) if waveform_integrity or self.linear_frames else (None, None)
        edge = self.match(0, edge_pcm, gap_spans=edge_gaps)
        deck = self.match(1, deck_pcm, gap_spans=deck_gaps)
        difference = None
        reason = 'weak_match'
        if edge[0] is not None and deck[0] is not None:
            ticks = deck[0] - edge[0]
            if not self.linear_frames:
                ticks = (ticks + self.period // 2) % self.period - self.period // 2
            ms = ticks * 1000 / RATE
            if -150 <= ms <= 450:
                score = min(edge[1], deck[1])
                prior = self.last_strong
                if score >= STRONG_MATCH:
                    self.last_strong = (self.position, ms)
                    self.pending = None
                    difference = round(ms, 2)
                    reason = 'matched'
                elif prior and self.position - prior[0] <= RATE * 2 and abs(ms - prior[1]) <= 2:
                    difference = round(ms, 2)
                    reason = 'corroborated'
                else:
                    pending = self.pending
                    reason = 'confirming'
                    if not pending or self.position - pending[0] > RATE * 2 or abs(ms - pending[1]) > 2:
                        self.pending = (self.position, ms)
                    elif self.position - pending[0] >= self.window:
                        # The candidate and the new match use disjoint PCM;
                        # overlapping chart windows do not count twice.
                        difference = round(ms, 2)
                        self.last_strong = (self.position, ms)
                        self.pending = None
                        reason = 'corroborated'
            else:
                reason = 'out_of_range'

        if difference is None and (edge[0] is None or deck[0] is None):
            bad = [(name, result[4]) for name, result in (('edge', edge), ('deck', deck))
                   if result[0] is None]
            severity = {'clipped': 0, 'quiet': 1, 'ambiguous': 2, 'weak': 3}
            branch, issue = min(bad, key=lambda item: severity[item[1]])
            reason = branch + '_' + issue

        sample = {'time': time.time_ns() // 1000000 if at_ms is None else at_ms,
                  'delay_ms': difference,
                  'match': round(min(edge[1], deck[1]), 2), 'edge_db': edge[2],
                  'deck_db': deck[2], 'gap_ms': (edge[3] or 0) if difference is not None else None,
                  'edge_match': round(edge[1], 2), 'deck_match': round(deck[1], 2), 'reason': reason,
                  'edge_match_status': edge[4], 'deck_match_status': deck[4]}
        if timing_anchor:
            sample['anchor'] = {'edge_phase': edge[0] if edge[1] >= STRONG_MATCH else None,
                                'deck_phase': deck[0] if deck[1] >= STRONG_MATCH else None}
            if self.linear_frames:
                for branch, gaps in (('edge', edge_gaps), ('deck', deck_gaps)):
                    phase = sample['anchor'][branch + '_phase']
                    sample['anchor'][branch + '_source_frame'] = None if phase is None else phase * PRBS_DECIMATION
                    sample['anchor'][branch + '_gap_source_frames'] = None if phase is None else [
                        [(phase + start) * PRBS_DECIMATION, (phase + end) * PRBS_DECIMATION] for start, end in gaps]
                sample['deck_gap_ms'] = (deck[3] or 0) if deck[0] is not None and deck[1] >= STRONG_MATCH else None
        if waveform_integrity:
            sample['integrity'] = WaveformIntegrity.result('unverified')
            sample['deck_integrity'] = WaveformIntegrity.result('unverified')
            sample['deck_gap_ms'] = None
            deck_spans = []
            strong_pair = difference is not None and min(edge[1], deck[1]) >= .60
            if strong_pair:
                sample['integrity'] = self.inspect_waveform(0, edge[0], edge_pcm)
            if deck[0] is not None and deck[1] >= .60:
                sample['deck_gap_ms'] = deck[3] or 0
                sample['deck_integrity'] = self.inspect_waveform(1, deck[0], deck_pcm, matched_spans=deck_spans)
            deck_trusted = sample['deck_integrity']['status'] == 'available'
            sample['gap_comparison'] = compare_branch_candidates(
                playback_candidates(edge_gaps, sample['integrity']),
                playback_candidates(deck_gaps if sample['deck_gap_ms'] is not None else [], sample['deck_integrity']),
                deck_spans, ticks if strong_pair and deck_trusted else None)
        if self.pilot:
            sample.update(edge_pilot_ratio=self.pilots[0], deck_pilot_ratio=self.pilots[1])
        if difference is not None:
            message = ('Both probes matched.' if reason == 'matched'
                       else 'Both probes matched across consistent windows.')
        elif reason == 'confirming':
            message = 'Weak match. Checking a fresh window before showing a delay.'
        elif reason == 'out_of_range':
            message = 'The probe timing is outside the supported comparison range.'
        else:
            name = 'Edge · Windows left' if branch == 'edge' else 'Deck · Windows right'
            direction = {'clipped': 'reduce the input or playback level.',
                         'quiet': 'check this harness branch or raise the probe one step.',
                         'ambiguous': 'pause other audio or try the reference probe.',
                         'weak': 'pause music or game audio so the probe can be identified.'}
            message = f'{name}: {issue} signal match. {direction[issue]}'.replace('quiet signal match', 'input too quiet')
        return sample, message

    def inspect_waveform(self, channel, phase, pcm, *, matched_spans=None):
        code = self.refs[channel][0]
        if self.integrity[channel] is None:
            self.integrity[channel] = WaveformIntegrity(code)
        aligned = code[phase:phase + self.window]
        polarity = 1 if self.correlation(aligned, pcm) > 0 else -1
        return self.integrity[channel].inspect(phase, pcm, polarity, matched_spans=matched_spans)
