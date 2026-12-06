"""Stage stock and unpadded 5 ms translation units from one pinned sender."""

import argparse
import hashlib
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
SHORT = HERE.parent / 'linuxaudio-short-frame-offline'
BASE = run_path(str(SHORT / 'prepare.py'))
change = BASE['change']


def generate(original, closed):
    if hashlib.sha256(original).hexdigest() != BASE['SOURCE_SHA256']:
        raise ValueError('Installed source differs from the reviewed sender.')
    source = original.decode('utf-8')
    for name, stock, short in (('INPUT_BLOCK', 512, 256), ('OPUS_FRAME', 480, 240)):
        original = f'#define {name:<16}{stock}'
        source = change(source, original, f'''#ifdef EDGE_NATIVE_FIVE_BUILD
#define {name} {short}
#else
{original}
#endif''')
    bitrate = '#define OPUS_BITRATE    (200*8*100) // 160 kbps CBR -> exakt 200 byte/frame'
    source = change(source, bitrate, f'''#ifdef EDGE_NATIVE_FIVE_BUILD
#define OPUS_BITRATE (200 * 8 * 200)
#define EDGE_NATIVE_FIVE_TOC 0xec
#define EDGE_NATIVE_FIVE_PERIOD_US 5333
#else
{bitrate}
#define EDGE_NATIVE_FIVE_TOC 0xf4
#define EDGE_NATIVE_FIVE_PERIOD_US 10667
#endif''')
    source = change(source, 'float mono = block512[i*SINK_CH + CH_MEMBRANE];',
                    'float mono = i < INPUT_BLOCK ? block512[i*SINK_CH + CH_MEMBRANE] : 0.f;')
    source = change(source, 'if (n != SPEAKER_BYTES) {',
                    'if (n != SPEAKER_BYTES || opus[0] != EDGE_NATIVE_FIVE_TOC) {')
    source = change(source, r',\"block_observed\":%u}\n",',
                    r',\"block_observed\":%u,\"report_period_us\":%u}\n",')
    source = change(source, 'atomic_load_explicit(&d->block_observed, memory_order_relaxed));',
                    'atomic_load_explicit(&d->block_observed, memory_order_relaxed), '
                    'EDGE_NATIVE_FIVE_PERIOD_US);')
    source = change(source, 'if (gap > 16000)', 'if (gap > EDGE_NATIVE_FIVE_PERIOD_US * 3 / 2)')
    startup = 'int main(int argc, char **argv) {'
    if closed:
        source = change(source, startup, startup + '\n    return 79; // Fake writer only.')
    else:
        tune = '    read_tuning(d.tuning_path, &tuning);'
        source = change(source, tune, tune + '\n    if (tuning.frames != 256 || tuning.low_delay != 1) return 79;')
    return source


def fixture():
    source = (SHORT / 'probe.c').read_text()
    return change(source, '    assert(opus[0] == (OPUS_FRAME == 240 ? 0xef : 0xf4));',
                  '''    assert(opus[0] == EDGE_NATIVE_FIVE_TOC && (opus[0] & 3) == 0);
    assert(opus_packet_get_nb_frames(opus, 200) == 1);''')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    original = args.source.read_bytes()
    for name, payload in (('candidate.c', generate(original, True)),
                          ('trial.c', generate(original, False)), ('probe.c', fixture())):
        with (args.directory / name).open('x') as output:
            output.write(payload)


if __name__ == '__main__':
    main()
