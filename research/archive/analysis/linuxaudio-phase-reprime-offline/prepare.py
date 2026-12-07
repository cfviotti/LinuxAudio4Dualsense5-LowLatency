"""Compose the phase pacer and same-sink re-prime in one closed sender."""

import argparse
import hashlib
from pathlib import Path
from runpy import run_path


ANALYSIS = Path(__file__).resolve().parents[1]
GUARD = '    return 79; // Offline fixture: do not open a device or real graph.'


def generate(original):
    phase = run_path(str(ANALYSIS / 'linuxaudio-phase-pacing-offline/prepare.py'))
    reprime = run_path(str(ANALYSIS / 'linuxaudio-reprime-offline/prepare.py'))
    digest = hashlib.sha256(original).hexdigest()
    if digest != phase['SOURCE_SHA256'] or digest != reprime['SOURCE_SHA256']:
        raise ValueError('Source does not match both reviewed pins.')
    generated = reprime['generate'](original.decode())
    generated = phase['generate'](generated, close_entry=False, telemetry=False)
    change = phase['change']
    generated = change(generated, r''',\"reprime_resumed\":%u}\n",''',
                       r''',\"reprime_resumed\":%u"
        ",\"phase_pacing\":%u,\"phase_margin_us\":%u}\n",''')
    generated = change(generated, '        atomic_load_explicit(&d->reprime_resumed, memory_order_acquire));',
                       '''        atomic_load_explicit(&d->reprime_resumed, memory_order_acquire),
        (unsigned)d->phase_pacing, d->phase_margin_us);''')
    generated = change(generated, '    *deadline = 0;\n    atomic_store_explicit(&d->reprime_resumed',
                       '    if (d->phase_pacing) d->phase_last_ready = 0;\n'
                       '    *deadline = 0;\n    atomic_store_explicit(&d->reprime_resumed')
    if generated.count(GUARD) != 1:
        raise ValueError('The combined candidate must have exactly one offline entry guard.')
    return generated


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    args.destination.write_text(generate(args.source.read_bytes()))


if __name__ == '__main__':
    main()
