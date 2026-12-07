"""Stage an offline-only re-prime quiet interval on the reviewed combined sender."""

import argparse
from pathlib import Path
from runpy import run_path


ANALYSIS = Path(__file__).resolve().parents[1]
COMBINED = ANALYSIS / 'linuxaudio-phase-reprime-offline' / 'prepare.py'
BASE_PROBE = ANALYSIS / 'linuxaudio-reprime-offline' / 'probe.c'
QUIET_CONFIG = """
static unsigned parse_reprime_quiet_ms(const char *text) {
    if (!text || !strcmp(text, "60")) return 60;
    if (!strcmp(text, "32")) return 32;
    if (!strcmp(text, "45")) return 45;
    if (!strcmp(text, "82")) return 82;
    if (!strcmp(text, "105")) return 105;
    return 0;
}

"""


def change(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Expected a single quiet-interval source anchor: {old!r}')
    return source.replace(old, new, 1)


def apply(source, guard, *, compact=False):
    source = change(source, '    const char *reprime_path;',
                    '    const char *reprime_path;\n    unsigned reprime_quiet_ms;')
    method = 'static bool reprime_worker_tick(struct data *d, unsigned *generation, uint64_t *deadline) {'
    source = change(source, method, QUIET_CONFIG + method)
    source = change(source, '        *deadline = now + 60000;',
                    '        *deadline = now + (uint64_t)d->reprime_quiet_ms * 1000;')
    field = 'headset_report_id' if compact else 'phase_margin_us'
    terminal = r',\"' + field + r'\":%u'
    source = change(source, terminal + r'}\n",', terminal + r',\"reprime_quiet_ms\":%u}\n",')
    arguments = '        (unsigned)d->phase_pacing, d->phase_margin_us'
    if compact:
        arguments += ', (d->neo34_headset ? 0x34u : d->neo_headset ? 0x35u : 0x36u)'
    source = change(source, arguments + ');', arguments + ', d->reprime_quiet_ms);')
    setup = '    d.reprime_path = getenv("EDGE_AUDIO_REPRIME_FILE");'
    source = change(source, setup, '''    d.reprime_quiet_ms = parse_reprime_quiet_ms(getenv("EDGE_AUDIO_REPRIME_QUIET_MS"));
    if (!d.reprime_quiet_ms) {
        fprintf(stderr, "Invalid EDGE_AUDIO_REPRIME_QUIET_MS (use 32, 45, 60, 82 or 105)\\n");
        return 1;
    }
''' + setup)
    if source.count(guard) != 1:
        raise ValueError('Expected exactly one closed startup guard.')
    return source


def generate(original):
    combined = run_path(str(COMBINED))
    return apply(combined['generate'](original), combined['GUARD'])


def prepare_probe():
    probe = BASE_PROBE.read_text()
    marker = '    sender.hidraw_fd = -1;'
    probe = change(probe, marker, '''    sender.reprime_quiet_ms = parse_reprime_quiet_ms(getenv("EDGE_AUDIO_REPRIME_QUIET_MS"));
    assert(sender.reprime_quiet_ms == (unsigned)strtoul(argv[3], NULL, 10));
    assert(!parse_reprime_quiet_ms("0") && !parse_reprime_quiet_ms("100000")
           && !parse_reprime_quiet_ms("60garbage") && !parse_reprime_quiet_ms(""));
    uint64_t minimum_hold = (uint64_t)sender.reprime_quiet_ms * 1000;
''' + marker)
    probe = change(probe, 'assert(argc == 3 &&', 'assert(argc == 4 &&')
    probe = change(probe, '    assert(packet[9] == (index ? 21 : 30) && packet[142] == 0x96);',
                   '    assert(size == 398 && packet[9] == (index ? 21 : 30) && packet[142] == 0x96 && packet[143] == 200);')
    probe = change(probe, '    assert(first_pause >= 60000);', '    assert(first_pause >= minimum_hold);')
    probe = change(probe, 'assert(latest_write_us - second_requested_at >= 60000);',
                   'assert(latest_write_us - second_requested_at >= minimum_hold);')
    probe = change(probe, '    printf("60 ms hold,', '    printf("%u ms hold,')
    return change(probe, '           returned_buffers, first_pause', '           sender.reprime_quiet_ms, returned_buffers, first_pause')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--probe', type=Path)
    args = parser.parse_args()
    args.destination.write_text(generate(args.source.read_bytes()))
    if args.probe:
        args.probe.write_text(prepare_probe())


if __name__ == '__main__':
    main()
