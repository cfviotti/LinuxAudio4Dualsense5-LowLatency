"""Compose the guarded compact sender with the existing adjustable re-prime hold."""

import argparse
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
COMPACT = run_path(str(HERE.parent / 'linuxaudio-neo34-offline/prepare.py'))
QUIET = run_path(str(HERE.parent / 'linuxaudio-reprime-quiet-offline/prepare.py'))
CHANGE = QUIET['change']


def generate(original, isolated=False):
    guard = COMPACT['GUARD']
    source = QUIET['apply'](COMPACT['generate'](original), guard, compact=True)
    if isolated:
        source = CHANGE(source, guard, '''    const char *trial = getenv("EDGE_AUDIO_NEO34_TRIAL");
    const char *upper_trial = getenv("EDGE_AUDIO_NEO34_UPPER_FE");
    const char *profile = getenv("EDGE_AUDIO_HEADSET_REPORT");
    if (!trial || strcmp(trial, "1") || !upper_trial || strcmp(upper_trial, "1")
            || !profile || strcmp(profile, "neo35") || !getenv("EDGE_AUDIO_REPRIME_FILE")) return 79;''')
    return source


def probe():
    source = QUIET['prepare_probe']()
    source = CHANGE(source, 'assert(argc == 4 &&', 'assert(argc == 5 &&')
    source = CHANGE(source, '    sender.hidraw_fd = -1;', '''    assert(!strcmp(argv[4], "34") || !strcmp(argv[4], "35"));
    sender.neo_headset = true;
    sender.neo34_headset = !strcmp(argv[4], "34");
    sender.neo_headset_fe = 35;
    assert(neo34_upper_fe(33) && neo34_upper_fe(35) && !neo34_upper_fe(32) && !neo34_upper_fe(37));
    atomic_init(&sender.neo_headset_gain, 92);
    sender.hidraw_fd = -1;''')
    source = CHANGE(source, '    sender.headphone_volume = 64;', '    sender.headphone_volume = 92;')
    source = CHANGE(source, '    research_control_slot = 30;', '    research_control_slot = 35;')
    source = CHANGE(source, '    assert(fd == -1 && size == REPORT_SIZE && index < 3);', '''    assert(fd == -1 && index < 3 && size == (sender.neo34_headset ? 270 : 334));''')
    source = CHANGE(source, '    assert(packet[0] == 0x36 && packet[1] == (index << 4) && packet[10] == index);',
                    '    assert(packet[0] == (sender.neo34_headset ? 0x34 : 0x35) && packet[1] == (index << 4) && packet[10] == index);')
    source = CHANGE(source, '    assert(size == 398 && packet[9] == (index ? 21 : 30) && packet[142] == 0x96 && packet[143] == 200);',
                    '''    assert(packet[9] == 35 && packet[11] == 0x96 && packet[12] == 200);
    assert(opus_packet_get_nb_channels(packet + 13) == 2);
    assert(opus_packet_get_nb_frames(packet + 13, 200) == 1);
    assert(opus_packet_get_nb_samples(packet + 13, 200, 48000) == 480);''')
    source = CHANGE(source, r'    command(sender.preset_path, "30\n");', r'    command(sender.preset_path, "35\n");')
    source = CHANGE(source, r'    command(sender.reprime_path, "10 30\n");', r'    command(sender.reprime_path, "10 35\n");')
    source = CHANGE(source, r'    command(sender.preset_path, "21\n");', r'    command(sender.reprime_path, "12 35\n");')
    source = CHANGE(source, r'    command(sender.reprime_path, "12 21\n");', r'    command(sender.reprime_path, "13 35\n");')
    return CHANGE(source, 'FE30/#0 → FE21/#1 after %.1f ms → FE21/#2', 'FE35/#0 → FE35/#1 after %.1f ms → FE35/#2')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--probe', type=Path)
    parser.add_argument('--isolated-trial', action='store_true')
    args = parser.parse_args()
    with args.destination.open('x', encoding='utf-8') as output:
        output.write(generate(args.source.read_bytes(), args.isolated_trial))
    if args.probe:
        with args.probe.open('x', encoding='utf-8') as output:
            output.write(probe())


if __name__ == '__main__':
    main()
