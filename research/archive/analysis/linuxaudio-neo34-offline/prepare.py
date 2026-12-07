"""Compare compact report IDs around the same headset-only content."""

import argparse
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
GUARD = '    return 79; // Offline fixture: do not open a device or real graph.'


def generate(original):
    neo = run_path(str(HERE.parent / 'linuxaudio-neo35-offline/prepare.py'))
    source = neo['generate'](original)
    change = neo['change']
    support = 'static bool neo_headset_supported_fe(unsigned fe, bool exploratory) {'
    source = change(source, support, '''static bool neo34_nearby_fe(unsigned fe) {
    return fe >= 29 && fe <= 31;
}

static bool neo34_upper_fe(unsigned fe) {
    return fe >= 33 && fe <= 36;
}

''' + support)
    fe28 = '    const char *fe28 = getenv("EDGE_AUDIO_NEO35_EXPLORATORY_FE28");'
    source = change(source, fe28, fe28 + '''
    const char *nearby = getenv("EDGE_AUDIO_NEO34_NEARBY_FE");
    const char *upper = getenv("EDGE_AUDIO_NEO34_UPPER_FE");
    if ((nearby && (!report || fe28 || upper || strcmp(nearby, "1"))) ||
            (upper && (!report || fe28 || strcmp(upper, "1")))) return 2;''')
    source = change(source, 'neo_headset_supported_fe(fe, fe28 != NULL)) {',
                    '(nearby ? neo34_nearby_fe(fe) : upper ? neo34_upper_fe(fe) :\n'
                    '                 neo_headset_supported_fe(fe, fe28 != NULL))) {')
    source = change(source, 'or explicit exploratory FE28.',
                    'explicit exploratory FE28, or an explicit compact trial range.')
    source = change(source, '    bool neo_headset;', '    bool neo_headset, neo34_headset;')
    source = change(source, '        size = 334;\n        pkt[0] = 0x35;',
                    '        size = d->neo34_headset ? 270 : 334;\n        pkt[0] = d->neo34_headset ? 0x34 : 0x35;')
    source = change(source, 'd->neo_headset ? 0x35u : 0x36u);',
                    '(d->neo34_headset ? 0x34u : d->neo_headset ? 0x35u : 0x36u));')
    initialize = '    atomic_init(&d.research_failed, 0);'
    source = change(source, initialize, '''    const char *short_report = getenv("EDGE_AUDIO_NEO34_SHORT");
    if (short_report) {
        if (strcmp(short_report, "1") || !d.neo_headset ||
                (d.neo_headset_fe != 32 && d.neo_headset_fe != 28 && !nearby && !upper)) return 2;
        d.neo34_headset = true;
    }
''' + initialize)
    if source.count(GUARD) != 1:
        raise ValueError('Missing offline startup guard.')
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--isolated-trial', action='store_true')
    args = parser.parse_args()
    source = generate(args.source.read_bytes())
    if args.isolated_trial:
        source = source.replace(GUARD, '''    const char *trial = getenv("EDGE_AUDIO_NEO34_TRIAL");
    if (!trial || strcmp(trial, "1") || !getenv("EDGE_AUDIO_REPRIME_FILE")) return 79;''')
    with args.destination.open('x') as output:
        output.write(source)


if __name__ == '__main__':
    main()
