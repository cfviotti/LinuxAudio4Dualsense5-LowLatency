"""Allow four explicit byte-8 values in the pinned higher-FE phase sender."""

import argparse
from hashlib import sha256
from pathlib import Path


PINS = {
    'candidate.c': '16aaf38f2d5dba9040bc0bd01984123bd300813d6a4ea446b70b286cd8bfd8fc',
    'sender.c': '8f062dffb0e390c1fbe0bc9804fd011a03988c7cef27e5f3151e16d1e7ed81d7',
    'probe.c': '5ed25e65f34001cde95445a550a7969a6bce8100dd6051c3535514889f428c98',
}
PREFIXES = (28, 32, 33, 34)


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'The pinned source anchor changed: {old}')
    return text.replace(old, new)


def pinned(path, expected):
    data = path.read_bytes()
    if path.is_symlink() or sha256(data).hexdigest() != expected:
        raise ValueError(f'The pinned source changed: {path.name}')
    return data.decode()


def checks(field):
    return '(' + ' && '.join(f'strcmp({field}, "{byte}")' for byte in PREFIXES) + ')'


def prepare(parent, output):
    for name, digest in PINS.items():
        source = pinned(parent / name, digest)
        if name == 'probe.c':
            old = ''.join(f'        exercise(codec, {fe}, 32, 250);\n' for fe in range(23, 29))
            new = ''.join(f'        exercise(codec, {fe}, {prefix}, 250);\n'
                          for fe in range(23, 29) for prefix in (32, 28, 33, 34))
            source = replace(source, old, new)
            source = replace(source, 'if (i != 9) assert', 'if (i != 8 && i != 9) assert')
            source = replace(source, '3,084 FE23–28 compact reports: byte 9',
                             '12,336 FE23–28 compact reports: bytes 8 and 9')
        else:
            source = replace(source, 'strcmp(prefix8, "32")', checks('prefix8'))
        if name == 'sender.c':
            source = replace(source, 'strcmp(product_prefix, "32")', checks('product_prefix'))
            source = replace(source, 'EDGE_AUDIO_FE23_28_PHASE_SCREEN', 'EDGE_AUDIO_FE23_28_BYTE8_SCREEN')
        with (output / name).open('x') as file:
            file.write(source)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('parent', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    prepare(args.parent, args.output)
