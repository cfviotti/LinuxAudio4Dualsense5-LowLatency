"""Pure chronology check for a prospective one-launch Stage 3 game run.

This checks scalar evidence supplied by a future live runner. It does not
authenticate the evidence, open a game, score audio, or grant Stage 3 credit.
"""

STEPS = (
    'capture_started', 'baseline_scored', 'game_launched', 'game_muted',
    'game_scored', 'program_muted', 'game_unmuted', 'game_audio_scored',
    'game_remuted', 'program_restored', 'game_exited', 'recovery_scored',
    'capture_closed',
)
GAME_STEPS = STEPS[2:11]
SECOND = 1_000_000_000


def _positive_int(value):
    return type(value) is int and value > 0


def _longest_assessed(result):
    domain = result.get('analysis_domain_adc_s')
    unknown = result.get('unknown_intervals_adc_s')
    if (not isinstance(domain, list) or len(domain) != 2 or
            not all(type(x) in (int, float) and x >= 0 for x in domain) or
            domain[1] <= domain[0] or not isinstance(unknown, list)):
        raise ValueError('Unmuted assessment has no valid ADC domain.')
    cursor, longest = domain[0], 0.0
    for interval in unknown:
        if (not isinstance(interval, list) or len(interval) != 2 or
                not all(type(x) in (int, float) for x in interval) or
                not cursor <= interval[0] < interval[1] <= domain[1]):
            raise ValueError('Unknown ADC intervals are malformed or unordered.')
        longest = max(longest, interval[0] - cursor)
        cursor = interval[1]
    return max(longest, domain[1] - cursor)


def verify(events, assessment):
    """Return a compact chronology receipt, with no physical pass decision.

    The future runner must hash-seal the raw native ADC, monitor, graph and
    event records independently. `assessment` must be recomputed from the
    same owned capture's clock-bounded ADC interval and monitor stream.
    """
    if (not isinstance(events, list) or len(events) != len(STEPS) or
            [row.get('step') for row in events if isinstance(row, dict)] != list(STEPS)):
        raise ValueError('Expected one capture, one game launch, one exit, and all ordered stages.')
    stamps = [row.get('mono_ns') for row in events]
    if (not all(_positive_int(x) for x in stamps) or
            any(a >= b for a, b in zip(stamps, stamps[1:]))):
        raise ValueError('Stage timestamps are not strictly ordered.')
    fields = ('capture_id', 'program_node_serial', 'sender_stream')
    for field in fields:
        first = events[0].get(field)
        if (not first or any(row.get(field) != first for row in events)):
            raise ValueError('The source, sender stream, or ADC capture changed.')
    owner_fields = ('game_pid', 'game_birth_ticks', 'game_stream_index')
    owner = tuple(events[2].get(key) for key in owner_fields)
    if (not all(_positive_int(value) for value in owner) or
            any(tuple(row.get(key) for key in owner_fields) != owner
                for row in events[2:11])):
        raise ValueError('The owned game process or stream changed.')
    by_step = dict(zip(STEPS, stamps))
    if (by_step['baseline_scored'] - by_step['capture_started'] < 30*SECOND or
            by_step['game_scored'] - by_step['game_muted'] < 30*SECOND or
            by_step['recovery_scored'] - by_step['game_exited'] < 30*SECOND):
        raise ValueError('A frozen Program phase is shorter than 30 seconds.')
    if by_step['game_audio_scored'] - by_step['game_unmuted'] < 20*SECOND:
        raise ValueError('The unmuted game interval is shorter than 20 seconds.')
    if not isinstance(assessment, dict) or assessment.get('capture_id') != events[0]['capture_id']:
        raise ValueError('The unmuted assessment belongs to a different capture.')
    start, end = (assessment.get(key) for key in ('clock_bounded_start_ns',
                                                  'clock_bounded_end_ns'))
    if (not _positive_int(start) or not _positive_int(end) or
            not by_step['game_unmuted'] <= start < end <= by_step['game_audio_scored'] or
            end - start < 20*SECOND):
        raise ValueError('The unmuted ADC interval is not clock-bounded inside the live game.')
    longest = _longest_assessed(assessment)
    if (assessment.get('status') != 'screened' or
            type(assessment.get('candidate_slices')) is not int or
            assessment['candidate_slices'] != 0 or
            type(assessment.get('known_slices')) is not int or
            assessment['known_slices'] < 1000 or
            assessment.get('recorder_cleanup') is not True or longest < 20.0):
        raise ValueError('The unmuted game lacks 20 seconds of clean assessable audio.')
    return {'scope': 'structural chronology only; raw and analog proof required',
            'capture_id': events[0]['capture_id'],
            'game_pid': owner[0], 'game_birth_ticks': owner[1],
            'game_stream_index': owner[2],
            'unmuted_longest_assessed_s': round(longest, 4),
            'launches': 1, 'exits': 1}
