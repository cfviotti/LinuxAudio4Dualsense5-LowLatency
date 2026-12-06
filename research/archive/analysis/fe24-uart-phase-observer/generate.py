#!/usr/bin/env python3
"""Create an offline 1 ms UART-counter observer from the pinned sampler."""
from hashlib import sha256
from pathlib import Path
import argparse

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'deck-hci-uart-counter/sample.c'
PIN = '5d3be13ffd250e200471966292520bb33da84ed719d2d5cdaad446874841cc24'


def once(text, before, after):
    if text.count(before) != 1:
        raise ValueError('Original sampler anchor is missing or ambiguous')
    return text.replace(before, after)


def generate():
    raw = BASE.read_bytes()
    if sha256(raw).hexdigest() != PIN:
        raise ValueError('Original sampler changed')
    text = raw.decode('utf-8')
    text = once(text, '#define SAMPLE_INTERVAL_NS 10000000u', '#define SAMPLE_INTERVAL_NS 1000000u')
    text = once(text, '#define MIN_SAMPLES 201u', '#define MIN_SAMPLES 8001u')
    text = once(text, '#define MAX_SAMPLES 801u', '#define MAX_SAMPLES 12001u')
    text = once(text, '    alarm(11);', '    alarm(13);')
    text = once(text, '''        && next->lower_ns - old->upper_ns <= 3 * SAMPLE_INTERVAL_NS
        && next->upper_ns - next->lower_ns <= SAMPLE_INTERVAL_NS
''', '')
    marker = 'static int bounded_number(const char *text, unsigned min, unsigned max) {'
    text = once(text, marker, '''/* Skip overdue grid slots; never issue a catch-up burst. */
static bool next_deadline(uint64_t previous, uint64_t now, uint64_t *next, uint64_t *skipped) {
    if (!now || previous > UINT64_MAX - SAMPLE_INTERVAL_NS) return false;
    uint64_t proposed = previous + SAMPLE_INTERVAL_NS;
    if (now >= proposed) {
        uint64_t missed = (now - proposed) / SAMPLE_INTERVAL_NS + 1;
        if (missed > (UINT64_MAX - proposed) / SAMPLE_INTERVAL_NS ||
                missed > UINT64_MAX - *skipped) return false;
        proposed += missed * SAMPLE_INTERVAL_NS;
        *skipped += missed;
    }
    *next = proposed;
    return true;
}

''' + marker)
    old = '''    uint64_t target_ns = mono_ns();
    if (!error && !target_ns) { failure = "sample_clock"; error = EIO; }
    for (int index = 0; index < amount && !error; index++, target_ns += SAMPLE_INTERVAL_NS) {'''
    new = '''    uint64_t target_ns = mono_ns();
    uint64_t skipped = 0;
    uint64_t stop_ns = target_ns + UINT64_C(12000000000);
    int acquired = 0;
    bool deadline = false;
    if (!error && (!target_ns || stop_ns < target_ns)) { failure = "sample_clock"; error = EIO; }
    for (int index = 0; index < amount && !error; index++) {
        if (target_ns >= stop_ns) { deadline = true; break; }'''
    text = once(text, old, new)
    old = '''        failure = "sample_continuity";
        if (index && !sane_interval(&values[index - 1], &values[index])) error = ERANGE;
    }
    close(fd);'''
    new = '''        failure = "sample_continuity";
        if (index && !sane_interval(&values[index - 1], &values[index])) { error = ERANGE; break; }
        if (values[index].upper_ns > stop_ns) { deadline = true; break; }
        acquired++;
        if (acquired == amount) break;
        uint64_t after_ns = mono_ns();
        if (!next_deadline(target_ns, after_ns, &target_ns, &skipped)) {
            failure = "sample_clock"; error = EIO; break;
        }
    }
    if (!error && acquired < (int)MIN_SAMPLES) { failure = "insufficient_samples"; error = ETIMEDOUT; }
    close(fd);'''
    text = once(text, old, new)
    text = once(text, '    for (int i = 1; i < amount; i++) {',
                '    for (int i = 1; i < acquired; i++) {')
    text = once(text, '''    printf("# end,rows=%d,period_ns=%u\\n", amount - 1, SAMPLE_INTERVAL_NS);''',
                '''    printf("# end,rows=%d,period_ns=%u,skipped_deadlines=%" PRIu64 ",stop_reason=%s\\n",
           acquired - 1, SAMPLE_INTERVAL_NS, skipped, deadline ? "deadline" : "complete");''')
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('new_source', type=Path)
    args = parser.parse_args()
    with args.new_source.open('x') as output:
        output.write(generate())


if __name__ == '__main__':
    main()
