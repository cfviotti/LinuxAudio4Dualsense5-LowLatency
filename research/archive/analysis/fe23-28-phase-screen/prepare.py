"""Extend the pinned trace-free matrix sender to FE23–28 with fixed byte 8."""

import argparse
import hashlib
from pathlib import Path


PINS = {
    'candidate.c': '65602b354a6fea73083b601cf513e75a89892499c20bd749dc1737b43cec94e4',
    'sender.c': '7b361f8f42d046809fb45f1302d6ed0015bd8d71c80368f1eee4e5db5d479d9b',
    'probe.c': '3b553cf7cad0a7e2a07c0da8344887c55064e955ec2d205bd2058fcce596bc16',
}
FES = tuple(range(23, 29))


def change(text, old, new):
    if text.count(old) != 1:
        raise ValueError('The pinned matrix source anchor changed.')
    return text.replace(old, new)


def read(parent, name):
    output = parent / name
    data = output.read_bytes()
    if output.is_symlink() or hashlib.sha256(data).hexdigest() != PINS[name]:
        raise ValueError(f'The pinned matrix source changed: {name}')
    return data.decode()


def prepare(parent, output):
    for name in ('candidate.c', 'sender.c'):
        text = read(parent, name)
        text = change(text, 'return fe == 20 || fe == 21;', 'return fe >= 23 && fe <= 28;')
        text = change(text, '(d.neo_headset_fe != 20 && d.neo_headset_fe != 21)',
                      '!neo34_nearby_fe(d.neo_headset_fe)')
        text = change(text, '(strcmp(prefix8, "28") && strcmp(prefix8, "32") && strcmp(prefix8, "33"))',
                      'strcmp(prefix8, "32")')
        if name == 'sender.c':
            text = change(text, 'EDGE_AUDIO_FE20_FE21_MATRIX', 'EDGE_AUDIO_FE23_28_PHASE_SCREEN')
            text = change(text, '(strcmp(product_prefix, "28") && strcmp(product_prefix, "32") && strcmp(product_prefix, "33"))',
                          'strcmp(product_prefix, "32")')
            admitted = ' && '.join(f'strcmp(product_slot, "{fe}")' for fe in FES)
            text = change(text, '(strcmp(product_slot, "20") && strcmp(product_slot, "21"))', f'({admitted})')
        with (output / name).open('x') as file:
            file.write(text)
    probe = read(parent, 'probe.c')
    probe = change(probe, 'reference_arm = fe == 21 && prefix8 == 32;', 'reference_arm = fe == 23;')
    probe = change(probe, 'if (i != 8 && i != 9) assert', 'if (i != 9) assert')
    old = ''.join(f'        exercise(codec, {fe}, {prefix}, 250);\n'
                  for fe in (21, 20) for prefix in (32, 28, 33))
    new = ''.join(f'        exercise(codec, {fe}, 32, 250);\n' for fe in FES)
    probe = change(probe, old, new)
    probe = change(probe, 'FE20/21 compact reports: bytes 8/9', 'FE23–28 compact reports: byte 9')
    with (output / 'probe.c').open('x') as file:
        file.write(probe)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('parent', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    prepare(args.parent, args.output)
