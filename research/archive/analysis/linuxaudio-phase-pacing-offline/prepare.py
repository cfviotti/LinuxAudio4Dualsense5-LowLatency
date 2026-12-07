"""Generate a closed stock-frame phase-pacing sender from an exact source pin."""

import argparse
import hashlib
from pathlib import Path


SOURCE_SHA256 = '239e74712d2a2d9e1efcb2c4c757acc2a31f77f4588a63fe16effee71f05cef1'


def change(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Expected one source anchor: {old}')
    return source.replace(old, new)


PHASE_DEADLINE = """
/* PCM-ready phase relative to the nominal 512-source-frame, 48 kHz clock. */
static uint64_t phase_deadline(struct data *d, uint64_t ready, uint64_t now) {
    if (!d->phase_last_ready || ready < d->phase_last_ready ||
            ready - d->phase_last_ready > 60000) {
        d->phase_anchor = ready;
        d->phase_ordinal = 0;
        d->phase_count = 0;
        d->phase_position = 0;
    }
    d->phase_last_ready = ready;
    uint64_t ideal = d->phase_anchor + d->phase_ordinal++ * 32000 / 3;
    d->phase_history[d->phase_position++ % 32] = (int64_t)ready - (int64_t)ideal;
    if (d->phase_count < 32) d->phase_count++;
    int64_t sorted[32];
    for (unsigned i = 0; i < d->phase_count; i++) {
        int64_t phase = d->phase_history[i];
        unsigned insert = i;
        while (insert && sorted[insert - 1] > phase) {
            sorted[insert] = sorted[insert - 1];
            insert--;
        }
        sorted[insert] = phase;
    }
    unsigned p90 = (d->phase_count * 9 + 9) / 10 - 1;
    int64_t preferred = (int64_t)ideal + sorted[p90] + d->phase_margin_us;
    uint64_t target = preferred > 0 ? (uint64_t)preferred : now;
    if (target > ready + 5000) target = ready + 5000;
    if (d->packet_last_attempt_us && target < d->packet_last_attempt_us + 9700)
        target = d->packet_last_attempt_us + 9700;
    return target > now ? target : now;
}
"""


def generate(source, *, close_entry=True, telemetry=True):
    entry = 'int main(int argc, char **argv) {'
    if close_entry:
        source = change(source, entry, entry + '''
    return 79; // Offline fixture: do not open a device or real graph.''')
    source = change(source, '    pthread_t worker;', '''    pthread_t worker;
    bool phase_pacing;
    unsigned phase_margin_us, phase_count, phase_position;
    uint64_t phase_slot_ready[8], phase_ready, phase_last_ready, phase_anchor, phase_ordinal;
    int64_t phase_history[32];''')
    pace = 'static uint64_t pace_next_report(struct data *d) {'
    source = change(source, pace, PHASE_DEADLINE + pace)
    source = change(source, '''    if (!pacing || !now || !d->packet_last_attempt_us) return now;
    uint64_t target = d->packet_last_attempt_us + (uint64_t)pacing * 1000;''', '''    if (!now) return now;
    uint64_t target;
    if (d->phase_pacing && d->phase_ready) {
        target = phase_deadline(d, d->phase_ready, now);
    } else {
        if (!pacing || !d->packet_last_attempt_us) return now;
        target = d->packet_last_attempt_us + (uint64_t)pacing * 1000;
    }''')
    source = change(source, 'uint64_t started_us = (d->packet_stats_path ||',
                    'uint64_t started_us = (d->phase_pacing || d->packet_stats_path ||')
    push = '    memcpy(d->worker_slots[h % 8], block, sizeof(d->worker_slots[0]));'
    source = change(source, push, push + '\n    if (d->phase_pacing) d->phase_slot_ready[h % 8] = packet_clock_us();')
    pop = '        memcpy(block, d->worker_slots[t % 8], sizeof(block));'
    source = change(source, pop, pop + '\n        if (d->phase_pacing) d->phase_ready = d->phase_slot_ready[t % 8];')
    if telemetry:
        source = change(source, r''',\"block_observed\":%u}\n",''', r''',\"block_observed\":%u"
        ",\"phase_pacing\":%u,\"phase_margin_us\":%u}\n",''')
        source = change(source, '        atomic_load_explicit(&d->block_observed, memory_order_relaxed));',
                        '''        atomic_load_explicit(&d->block_observed, memory_order_relaxed),
        (unsigned)d->phase_pacing, d->phase_margin_us);''')
    setup = '    atomic_init(&d.block_observed, 0);'
    return change(source, setup, setup + '''
    const char *margin = getenv("EDGE_AUDIO_PHASE_PACING_US");
    if (margin) {
        size_t length = strlen(margin);
        if (length < 1 || length > 4 || strspn(margin, "0123456789") != length ||
                atoi(margin) > 1500) {
            fprintf(stderr, "Phase pacing margin must be 0 to 1500 microseconds.\\n");
            return 2;
        }
        d.phase_pacing = true;
        d.phase_margin_us = (unsigned)atoi(margin);
    }''')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    original = args.source.read_bytes()
    if hashlib.sha256(original).hexdigest() != SOURCE_SHA256:
        raise ValueError('Installed source differs from the reviewed pin.')
    args.destination.write_text(generate(original.decode()))


if __name__ == '__main__':
    main()
