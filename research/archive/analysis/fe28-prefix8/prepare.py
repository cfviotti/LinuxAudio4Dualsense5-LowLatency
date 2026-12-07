"""Isolate byte 8 of the current compact FE28 headset report; default closed."""

import argparse
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
BASE = run_path(str(HERE.parent / 'linuxaudio-neo34-offline/prepare.py'))
CHANGE = run_path(str(HERE.parent / 'linuxaudio-neo35-offline/prepare.py'))['change']
GUARD = BASE['GUARD']


def generate(original, isolated=False):
    source = BASE['generate'](original)
    source = CHANGE(source, '    bool neo_headset, neo34_headset;',
                    '    bool neo_headset, neo34_headset;\n    unsigned compact_prefix8;')
    source = CHANGE(source, '        pkt[9] = d->neo_headset_fe;',
                    '        pkt[8] = d->compact_prefix8;\n        pkt[9] = d->neo_headset_fe;')
    source = CHANGE(source, '''        d.neo34_headset = true;
    }
    atomic_init(&d.research_failed, 0);''', '''        d.neo34_headset = true;
    }
    const char *prefix8 = getenv("EDGE_AUDIO_COMPACT_PREFIX8");
    if (prefix8) {
        if (!d.neo34_headset || d.neo_headset_fe != 28 ||
                (strcmp(prefix8, "0") && strcmp(prefix8, "28"))) return 2;
        d.compact_prefix8 = (unsigned)strtoul(prefix8, NULL, 10);
    }
    atomic_init(&d.research_failed, 0);''')
    source = CHANGE(source, r',\"headset_report_id\":%u}\n",',
                    r',\"headset_report_id\":%u,\"compact_prefix8\":%u}\n",')
    source = CHANGE(source,
                    '(d->neo34_headset ? 0x34u : d->neo_headset ? 0x35u : 0x36u));',
                    '(d->neo34_headset ? 0x34u : d->neo_headset ? 0x35u : 0x36u), d->compact_prefix8);')
    if source.count(GUARD) != 1:
        raise ValueError('Expected exactly one closed entry guard.')
    if isolated:
        source = CHANGE(source, GUARD, '''    const char *trial = getenv("EDGE_AUDIO_PREFIX8_TRIAL");
    if (!trial || strcmp(trial, "1") || !getenv("EDGE_AUDIO_REPRIME_FILE")) return 79;''')
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--isolated-trial', action='store_true')
    args = parser.parse_args()
    with args.destination.open('x') as output:
        output.write(generate(args.source.read_bytes(), args.isolated_trial))


if __name__ == '__main__':
    main()
