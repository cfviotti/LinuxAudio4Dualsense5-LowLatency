"""Add opt-in Edge voice input to the FE24 playback sibling."""
from pathlib import Path


HERE = Path(__file__).resolve().parent


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected one FE24 microphone anchor: {old[:80]}")
    return source.replace(old, new)


def apply(source):
    source = once(source, "    pthread_mutex_t mic_lock;", """    pthread_mutex_t mic_lock;
    OpusDecoder *mic_decoder;
    struct spa_source *mic_error_event;
    struct spa_hook mic_listener;
    bool mic_dirty, mic_streaming;
    _Atomic uint64_t mic_decoded, mic_last_ms;""")
    source = once(source, "static bool configure_output_route(", """static bool configure_microphone(struct data *d) {
    const char *value = getenv("EDGE_AUDIO_MIC");
    if (value && strcmp(value, "0") && strcmp(value, "1")) {
        fprintf(stderr, "EDGE_AUDIO_MIC must be 0 or 1.\\n");
        return false;
    }
    d->cfg.microphone = value && !strcmp(value, "1");
    return true;
}

static bool configure_output_route(""")
    source = once(source, "if (!configure_output_route(&d))",
                  "if (!configure_microphone(&d) || !configure_output_route(&d))")
    source = once(source, "d.cfg.web = 0; d.cfg.microphone = 0;", "d.cfg.web = 0;")
    source = once(source, "d->cfg.jack != !d->speaker_route || d->cfg.microphone ||",
                  "d->cfg.jack != !d->speaker_route ||")
    source = once(source, "d->neo_headset && !d->cfg.enabled) {",
                  "d->neo_headset && !d->cfg.enabled && !d->cfg.microphone) {")
    source = once(source, "(d->speaker_route ? 0x36u :",
                  "(d->cfg.microphone || d->speaker_route ? 0x36u :")
    start = source.index("            if (d->cfg.microphone) {")
    end = source.index("        pkt[76] =", start)
    source = source[:start] + """        }
        if (d->cfg.microphone) {
            /* Setup requested mic gain and unmute once. Leave subsequent
               hardware mute/volume changes to the controller and its driver. */
            pkt[13] &= ~0x40;
            pkt[14] &= ~0x02;
        }
""" + source[end:]
    source = once(source, "static int send_setup(struct data *d) {",
                  (HERE / "mic_control.c").read_text() + "\nstatic int send_setup(struct data *d) {")
    source = once(source, "    uint32_t crc = ds_crc(r, 74);\n    r[74]=crc",
                  """    if (d->cfg.microphone) {
        d->mic_dirty = true;
        r[2] = 0x10;
        r[3] |= 0x40;
        r[4] |= 0x02;
        r[9] = MIC_VOL;
        r[12] &= ~0x10;
    }
    uint32_t crc = ds_crc(r, 74);
    r[74]=crc""")
    source = once(source, "    return write(fd, r, 78) == 78 ? 0 : -1;",
                  """    if (write(fd, r, 78) != 78) return -1;
    return d->cfg.microphone ? mic_write_control(d, true) : 0;""")
    source = once(source, "static int feedback_input_ok(const uint8_t *report, size_t size) {",
                  "static int valid_input_subtype(const uint8_t *report, size_t size, unsigned subtype) {")
    source = once(source, "(report[1] & 0x0f) != 1)", "(report[1] & 0x0f) != subtype)")
    before = "/* The candidate byte is read only after"
    source = once(source, before, """static int feedback_input_ok(const uint8_t *report, size_t size) {
    return valid_input_subtype(report, size, 1);
}

""" + (HERE / "mic_receive.c").read_text() + "\n" + before)
    source = once(source, "    if (fd < 0) { d->feedback_reader_status = 1; return NULL; }",
                  "    if (fd < 0) { d->feedback_reader_status = 1; goto failed; }")
    source = once(source, """        d->feedback_reader_status = 2;
        close(fd);
        return NULL;""", """        d->feedback_reader_status = 2;
        goto done;""")
    source = once(source, "                if (!feedback_input_ok",
                  "                if (d->cfg.microphone) mic_decode_report(d, report, (size_t)size);\n"
                  "                if (!feedback_input_ok")
    source = once(source, "done:\n    close(fd);\n    return NULL;", """done:
    close(fd);
failed:
    if (d->cfg.microphone && d->feedback_reader_status)
        pw_loop_signal_event(pw_main_loop_get_loop(d->loop), d->mic_error_event);
    return NULL;""")
    start = source.index("// Liest hidraw, filtert")
    end = source.index("// PipeWire-Source-Callback:", start)
    source = source[:start] + source[end:]
    start = source.index("static const struct pw_stream_events src_stream_events = {")
    end = source.index("};", start) + 2
    source = source[:start] + (HERE / "mic_source.c").read_text() + source[end:]
    source = once(source, "    float *dst = buf->datas[0].data;", """    if (!buf || !buf->datas || !buf->n_datas || !buf->datas[0].chunk) {
        pw_stream_queue_buffer(d->src_stream, b);
        return;
    }
    buf->datas[0].chunk->size = 0;
    float *dst = buf->datas[0].data;""")
    source = once(source, "        if (req > 1024) req = 1024;             // Sicherheits-Cap gegen Ring-Leerung\n", "")
    source = once(source, "        buf->datas[0].chunk->offset = 0;", "        b->size = req;\n        buf->datas[0].chunk->offset = 0;")
    source = once(source, "    if (pthread_create(&d.feedback_thread, NULL, feedback_reader, &d)) {",
                  """    atomic_init(&d.mic_decoded, 0);
    atomic_init(&d.mic_last_ms, 0);
    if (!mic_start(&d, edge_core) ||
        pthread_create(&d.feedback_thread, NULL, feedback_reader, &d)) {
        mic_destroy(&d);""")
    source = once(source, "        if (pthread_join(d.feedback_thread,NULL)) _Exit(124);",
                  "        if (pthread_join(d.feedback_thread,NULL)) _Exit(124);\n        mic_destroy(&d);")
    source = once(source, "    edge_pull_stop(&d);\n    pw_loop_destroy_source", """    if (d.cfg.microphone) {
        int off = mic_end_duplex(&d);
        fprintf(stderr, "EDGE_MIC decoded=%" PRIu64 " off_write=%s\\n",
                atomic_load(&d.mic_decoded), !d.mic_dirty ? "unused" : off ? "failed" : "completed");
        if (off) d.research_failed = 1;
        mic_destroy(&d);
    }
    edge_pull_stop(&d);
    pw_loop_destroy_source""")
    source = once(source, '    fprintf(stderr, "Experimental audio-only sink active (no HID input reader).\\n");',
                  '    fprintf(stderr, "Edge sink active, microphone %s.\\n", d.cfg.microphone ? "on" : "off");')
    source = once(source, "static void publish_packet_stats(", """static int64_t mic_age(struct data *d, uint64_t now_ms);
static int mic_level(struct data *d);

static void publish_packet_stats(""")
    source = once(source, '        ",\\"max_write_us', r'''        ",\"mic_decoded\":%" PRIu64 ",\"mic_age_ms\":%" PRId64 ",\"mic_level\":%d"
        ",\"max_write_us''')
    return once(source, "failed, gap, write_time, late,",
                "failed, gap, atomic_load(&d->mic_decoded), mic_age(d, now_ms), mic_level(d), write_time, late,")
