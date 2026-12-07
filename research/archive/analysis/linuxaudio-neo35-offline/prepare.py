"""Stage Neo's headset-only report and route on the pinned LinuxAudio sender."""

import argparse
from pathlib import Path
from runpy import run_path


ANALYSIS = Path(__file__).resolve().parents[1]
GUARD = '    return 79; // Offline fixture: do not open a device or real graph.'


def change(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Expected one source anchor: {old}')
    return source.replace(old, new)


def generate(original):
    combined = run_path(str(ANALYSIS / 'linuxaudio-phase-reprime-offline/prepare.py'))
    source = combined['generate'](original)
    member = '    OpusEncoder *encoders[2];'
    source = change(source, member, member + '''
    bool neo_headset;
    unsigned neo_headset_fe;
    _Atomic unsigned neo_headset_gain;''')
    block = 'static void send_block(struct data *d, const float *block512) {'
    source = change(source, block, '''static bool neo_headset_supported_fe(unsigned fe, bool exploratory) {
    return exploratory ? fe == 28 : fe == 32 || fe == 48 || fe == 255;
}

''' + block + '''
    if (d->neo_headset && (!d->cfg.jack || d->cfg.microphone ||
            atomic_load_explicit(&d->headphone_volume, memory_order_relaxed) !=
                atomic_load_explicit(&d->neo_headset_gain, memory_order_relaxed)
#ifdef EDGE_RESEARCH_MATCHED_SLOT
            || atomic_load_explicit(&research_control_slot, memory_order_relaxed) != (int)d->neo_headset_fe
#endif
            )) {
        close_output_gate(d);
        d->research_failed = 1;
        pw_main_loop_quit(d->loop);
        return;
    }''')
    start = '    pkt[0] = 0x36;'
    finish = '    uint32_t crc = ds_crc(pkt, REPORT_SIZE - 4);'
    stock = source[source.index(start):source.index(finish)]
    variant = '''    size_t size = REPORT_SIZE;
    if (d->neo_headset) {
        size = 334;
        pkt[0] = 0x35;
        pkt[1] = (d->seq & 0x0f) << 4;
        pkt[2] = 0x91;
        pkt[3] = 7;
        pkt[4] = 0xfe;
        pkt[9] = d->neo_headset_fe;
        pkt[10] = d->counter;
        pkt[11] = 0x96;
        pkt[12] = SPEAKER_BYTES;
        memcpy(pkt + 13, opus, SPEAKER_BYTES);
    } else {
'''
    stock_indented = ''.join(line if line.startswith('#') else '    ' + line for line in stock.splitlines(keepends=True))
    source = change(source, stock + finish, variant + stock_indented + '''    }
    uint32_t crc = ds_crc(pkt, size - 4);''')
    source = change(source, '    pkt[394]=crc&0xFF; pkt[395]=(crc>>8)&0xFF; pkt[396]=(crc>>16)&0xFF; pkt[397]=(crc>>24)&0xFF;',
                    '    for (size_t i = 0; i < 4; ++i) pkt[size - 4 + i] = (uint8_t)(crc >> (8 * i));')
    source = change(source, 'write(d->hidraw_fd, pkt, REPORT_SIZE);', 'write(d->hidraw_fd, pkt, size);')
    source = change(source, 'result == REPORT_SIZE);', 'result == (ssize_t)size);')
    source = change(source, 'if (result != REPORT_SIZE) {', 'if (result != (ssize_t)size) {')
    analyser = '    if (d->web_clients > 0 || d->cfg.leds) analyser_compute(d, block512, pkt + 78);'
    source = change(source, analyser, '    if (!d->neo_headset && (d->web_clients > 0 || d->cfg.leds))\n'
                                     '        analyser_compute(d, block512, pkt + 78);')

    setup_end = '''    uint32_t crc = ds_crc(r, 74);'''
    source = change(source, setup_end, '''    if (d->neo_headset) {
        unsigned gain = atomic_load_explicit(&d->headphone_volume, memory_order_relaxed);
        atomic_store_explicit(&d->neo_headset_gain, gain, memory_order_relaxed);
        // Invert Neo's floor(volume * 127 / 255) to preserve the requested jack gain.
        unsigned volume = (gain * 255 + 126) / 127;
        memset(r, 0, sizeof(r));
        r[0] = 0x31;
        r[2] = 0x10;
        r[3] = 0xf0;
        r[4] = 0x82;
        r[7] = gain;
        r[8] = volume * 100 / 255;
        r[12] = 0x10;
    }
''' + setup_end)
    startup = '    struct data d; memset(&d, 0, sizeof(d));'
    source = change(source, startup, startup + '''
    atomic_init(&d.neo_headset_gain, 0);
    const char *report = getenv("EDGE_AUDIO_HEADSET_REPORT");
    const char *fe28 = getenv("EDGE_AUDIO_NEO35_EXPLORATORY_FE28");
    if (fe28 && (!report || strcmp(fe28, "1"))) {
        fprintf(stderr, "Exploratory FE28 requires neo35 and the explicit value 1.\\n");
        return 2;
    }
    if (report) {
#ifdef EDGE_RESEARCH_MATCHED_SLOT
        unsigned fe = atomic_load_explicit(&research_control_slot, memory_order_relaxed);
        if (!strcmp(report, "neo35") && neo_headset_supported_fe(fe, fe28 != NULL)) {
            d.neo_headset = true;
            d.neo_headset_fe = fe;
        } else
#endif
        {
            fprintf(stderr, "The Neo report supports FE32, FE48 or FE255, or explicit exploratory FE28.\\n");
            return 2;
        }
    }''')
    source = change(source, r',\"phase_margin_us\":%u}\n",',
                    r',\"phase_margin_us\":%u,\"headset_report_id\":%u}\n",')
    source = change(source, '        (unsigned)d->phase_pacing, d->phase_margin_us);',
                    '        (unsigned)d->phase_pacing, d->phase_margin_us, d->neo_headset ? 0x35u : 0x36u);')
    if source.count(GUARD) != 1:
        raise ValueError('The candidate must have exactly one closed entry guard.')
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    args.destination.write_text(generate(args.source.read_bytes()))


if __name__ == '__main__':
    main()
