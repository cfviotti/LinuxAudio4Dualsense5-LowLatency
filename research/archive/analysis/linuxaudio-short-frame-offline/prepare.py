"""Generate a closed LinuxAudio control or 5 ms candidate from a pinned local source."""

import argparse
import hashlib
from pathlib import Path


SOURCE_SHA256 = '239e74712d2a2d9e1efcb2c4c757acc2a31f77f4588a63fe16effee71f05cef1'


def change(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Expected one source anchor: {old}')
    return source.replace(old, new)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('mode', choices=('control', 'short'))
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    original = args.source.read_bytes()
    if hashlib.sha256(original).hexdigest() != SOURCE_SHA256:
        raise ValueError('Installed source differs from the reviewed pin.')
    source = original.decode()
    entry = 'int main(int argc, char **argv) {'
    source = change(source, entry, entry + '\n    return 79; // Offline candidate: never open a device.')
    if args.mode == 'short':
        source = change(source, '#define INPUT_BLOCK     512', '#define INPUT_BLOCK     256')
        source = change(source, '#define OPUS_FRAME      480', '#define OPUS_FRAME      240')
        source = change(source,
                        'int n = opus_encode_float(d->enc, out, OPUS_FRAME, opus, SPEAKER_BYTES);',
                        'int n = opus_encode_float(d->enc, out, OPUS_FRAME, opus, SPEAKER_BYTES);\n'
                        '    if (n == SPEAKER_BYTES / 2 && opus_packet_pad(opus, n, SPEAKER_BYTES) == OPUS_OK)\n'
                        '        n = SPEAKER_BYTES;')
        source = change(source, 'float mono = block512[i*SINK_CH + CH_MEMBRANE];',
                        'float mono = i < INPUT_BLOCK ? block512[i*SINK_CH + CH_MEMBRANE] : 0.f;')
    args.destination.write_text(source)


if __name__ == '__main__':
    main()
