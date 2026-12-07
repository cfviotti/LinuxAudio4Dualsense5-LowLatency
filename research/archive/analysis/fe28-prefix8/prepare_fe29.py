"""Isolated compact FE29 report with byte 8 fixed to 0 or 32."""

import argparse
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
BASE = run_path(str(HERE / 'prepare_neighbor.py'))
CHANGE = run_path(str(HERE.parent / 'linuxaudio-neo35-offline/prepare.py'))['change']


def generate(original, isolated=False):
    source = BASE['generate'](original, isolated=isolated)
    source = CHANGE(source, '''        if (!d.neo34_headset || d.neo_headset_fe != 28 ||
                (strcmp(prefix8, "24") && strcmp(prefix8, "28") &&
                 strcmp(prefix8, "32"))) return 2;''', '''        if (!d.neo34_headset || d.neo_headset_fe != 29 ||
                (strcmp(prefix8, "0") && strcmp(prefix8, "32"))) return 2;''')
    if isolated:
        source = CHANGE(source, '''    const char *trial = getenv("EDGE_AUDIO_PREFIX8_NEIGHBOR_TRIAL");
    if (!trial || strcmp(trial, "1") || !getenv("EDGE_AUDIO_COMPACT_PREFIX8") ||
            !getenv("EDGE_AUDIO_REPRIME_FILE")) return 79;''', '''    const char *trial = getenv("EDGE_AUDIO_PREFIX8_FE29_TRIAL");
    if (!trial || strcmp(trial, "1") || !getenv("EDGE_AUDIO_COMPACT_PREFIX8") ||
            !getenv("EDGE_AUDIO_REPRIME_FILE")) return 79;''')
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
