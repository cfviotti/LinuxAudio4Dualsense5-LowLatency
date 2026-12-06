"""Add local meter publication, music-reactive lights and live bass tuning."""
from pathlib import Path


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected one visual-feature anchor: {old[:80]}")
    return source.replace(old, new)


def apply(source):
    source = once(source, "    int   cfg_apply;", """    bool feature_analyser;
    const char *meter_path, *feature_tuning_path;
    uint64_t meter_at_ms, meter_published_ms;
    _Atomic unsigned bass_wanted, bass_applied;
    _Atomic bool led_touched;
    int   cfg_apply;""")
    source = once(source, "static void reload_control_slot(",
                  Path(__file__).with_name("visual_runtime.c").read_text() +
                  "\nstatic void reload_control_slot(")
    source = once(source, "    read_tuning(d->tuning_path, &settings);",
                  "    refresh_bass(d);\n    publish_meters(d);\n    read_tuning(d->tuning_path, &settings);")
    source = once(source, "if (!d->preset_path && !d->tuning_path) return 0;",
                  "if (!d->preset_path && !d->tuning_path && !d->feature_tuning_path && !d->meter_path) return 0;")
    source = once(source, "    d->cfg.gain = 1.0f;", """    int gain = bass_setting("EDGE_AUDIO_BASS_GAIN_TENTHS", 10, 0, 80);
    int leds = bass_setting("EDGE_AUDIO_LEDS", 0, 0, 1);
    int analyser = bass_setting("EDGE_AUDIO_ANALYSER", 0, 0, 1);
    if (gain < 0 || leds < 0 || analyser < 0) return false;
    if ((getenv("EDGE_AUDIO_LEDS") && strlen(getenv("EDGE_AUDIO_LEDS")) != 1) ||
        (getenv("EDGE_AUDIO_ANALYSER") && strlen(getenv("EDGE_AUDIO_ANALYSER")) != 1)) return false;
    d->cfg.gain = gain / 10.f;
    d->cfg.leds = leds;
    d->feature_analyser = analyser;
    d->meter_path = analyser ? getenv("EDGE_AUDIO_METER_FILE") : NULL;
    d->feature_tuning_path = getenv("EDGE_AUDIO_FEATURE_TUNING_FILE");
    unsigned initial = pack_bass(level, cutoff, gain);
    atomic_init(&d->bass_wanted, initial);
    atomic_init(&d->bass_applied, initial);
    atomic_init(&d->led_touched, false);
    refresh_bass(d);""")
    source = once(source, "    d.cfg.leds = 0;", "    if (d.feature_analyser || d.cfg.leds) analyser_init();")
    source = once(source, "    // Web-UI aenderte den Cutoff", "    apply_bass_settings(d);\n    // Web-UI aenderte den Cutoff")
    # For stereo, show the channel with higher energy in this block. An
    # arithmetic downmix would hide equal, opposite-phase left/right content.
    source = once(source, "    double msum = 0.0;", """    double energy[SINK_CH] = {0.};
    for (int i = 0; i < FFT_N; ++i) {
        for (int ch = 0; ch < (d->cfg.jack ? 2 : 1); ++ch) {
            double sample = block512[i * SINK_CH + ch];
            energy[ch] += sample * sample;
        }
    }
    int channel = energy[1] > energy[0] ? 1 : 0;
    double msum = d->cfg.jack ? (energy[0] + energy[1]) * .5 : energy[0];""")
    source = once(source, "float mono = block512[i*SINK_CH + CH_MEMBRANE];   // Spektrum vom Membran-Kanal\n        msum += (double)mono * mono;",
                  "float mono = block512[i*SINK_CH + channel];")
    source = once(source, "        int s = (int8_t)hap[i];", "        int s = hap ? (int8_t)hap[i] : 0;")
    source = once(source, "    d->ana_mem = mem; d->ana_hap = hap_lv;", """    struct timespec at;
    if (!clock_gettime(CLOCK_MONOTONIC, &at))
        d->meter_at_ms = (uint64_t)at.tv_sec * 1000 + at.tv_nsec / 1000000;
    d->ana_mem = mem; d->ana_hap = hap_lv;""")
    source = once(source, "static void send_led(struct data *d) {", "static bool send_led(struct data *d) {")
    source = once(source, "static void send_led_release(struct data *d) {", "static bool send_led_release(struct data *d) {")
    source = once(source, "p[0]=0x31; p[1]=(d->seq<<4)&0xF0; p[2]=0x10; p[4]=0x08;",
                  "p[0]=0x31; p[2]=0x10; p[4]=0x08;")
    assert source.count("if (write(d->hidraw_fd, p, 78) < 0) {}") == 2
    source = source.replace("if (write(d->hidraw_fd, p, 78) < 0) {}", "return write(d->hidraw_fd, p, sizeof(p)) == (ssize_t)sizeof(p);")
    start = source.index("    // Analyser rechnen, wenn ein Browser")
    end = source.index("\n}", start)
    source = once(source, source[start:end], """    if ((d->feature_analyser || d->cfg.leds) && ++d->led_ctr >= 5) {
        d->led_ctr = 0;
        analyser_compute(d, block512, pkt[0] == 0x36 ? pkt + 78 : NULL);
        if (d->cfg.leds && reserve_output(d)) {
            if (send_led(d)) {
                atomic_store_explicit(&d->led_touched, true, memory_order_release);
            } else {
                close_output_gate(d);
                d->research_failed = 1;
                pw_main_loop_quit(d->loop);
            }
            complete_output(d);
        }
    }""")
    # The orderly signal callback first closes admission to ordinary reports,
    # and may then reserve one release. A concurrent transport failure inhibits
    # release. A timeout never bypasses a writer that still owns the gate.
    source = once(source, "static void stop_loop(void *data, int signum) {",
                  """static bool send_led_release(struct data *d);
#define OUTPUT_LED_CLEANUP 16u
static void stop_loop(void *data, int signum) {""")
    source = once(source, "    struct data *d=data; (void)signum;\n    close_output_gate(d);", """    struct data *d=data; (void)signum;
    if (d->cfg.leds) {
        atomic_fetch_or_explicit(&d->output_gate, OUTPUT_LED_CLEANUP, memory_order_seq_cst);
        if (!wait_output_quiescent(d, 250) && atomic_load_explicit(&d->led_touched, memory_order_acquire)) {
            unsigned expected = OUTPUT_LED_CLEANUP;
            if (atomic_compare_exchange_strong(&d->output_gate, &expected, OUTPUT_LED_CLEANUP | OUTPUT_BUSY)) {
                if (!send_led_release(d)) d->research_failed = 1;
                close_output_gate(d);
                complete_output(d);
            }
        }
    }
    close_output_gate(d);""")
    source = once(source, "    char json[768], pending[PATH_MAX];", """    unsigned bass = atomic_load_explicit(&d->bass_applied, memory_order_relaxed);
    char json[1536], pending[PATH_MAX];""")
    source = once(source, r'        ",\"phase_pacing\":%u', r'''        ",\"feature_pid\":%ld,\"feature_route\":\"%s\",\"feature_bass\":%u,\"feature_leds\":%u"
        ",\"feature_mic\":%u,\"feature_analyser\":%u,\"feature_bass_level\":%u,\"feature_bass_cutoff_hz\":%u,\"feature_bass_gain_tenths\":%u"
        ",\"lab_gain\":%d"
        ",\"phase_pacing\":%u''')
    source = once(source, "        (unsigned)d->phase_pacing, d->phase_margin_us,",
                  """        (long)getpid(), d->speaker_route ? "speaker" : "jack", (unsigned)d->cfg.enabled, (unsigned)d->cfg.leds,
        (unsigned)d->cfg.microphone, (unsigned)d->feature_analyser, bass & 127, (bass >> 7) & 2047, bass >> 18,
        d->speaker_route ? -1 : (int)atomic_load_explicit(&d->neo_headset_gain, memory_order_relaxed),
        (unsigned)d->phase_pacing, d->phase_margin_us,""")
    return source
