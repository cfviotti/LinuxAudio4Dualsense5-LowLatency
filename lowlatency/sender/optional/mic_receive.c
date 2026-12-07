static void mic_decode_report(struct data *d, const uint8_t *report, size_t size) {
    if (!d->mic_decoder || size != 78 || report[3] != MIC_TOC ||
        !valid_input_subtype(report, size, 2)) return;
    int16_t pcm[MIC_FRAME];
    if (opus_decode(d->mic_decoder, report + 3, 71, pcm, MIC_FRAME, 0) != MIC_FRAME) return;
    double squares = 0.0;
    pthread_mutex_lock(&d->mic_lock);
    for (unsigned i = 0; i < MIC_FRAME; ++i) {
        float f = pcm[i] / 32768.f;
        squares += (double)f * f;
        if (d->mic_streaming) {
            d->mic_ring[d->mic_w] = f;
            d->mic_w = (d->mic_w + 1) % MIC_RING_FRAMES;
            if (d->mic_w == d->mic_r) d->mic_r = (d->mic_r + 1) % MIC_RING_FRAMES;
        }
    }
    pthread_mutex_unlock(&d->mic_lock);
    pthread_mutex_lock(&d->lock);
    d->ana_mic = db_to_level((float)sqrt(squares / MIC_FRAME), -70.f);
    pthread_mutex_unlock(&d->lock);
    atomic_fetch_add_explicit(&d->mic_decoded, 1, memory_order_relaxed);
    atomic_store_explicit(&d->mic_last_ms, packet_clock_us() / 1000, memory_order_release);
}

static int64_t mic_age(struct data *d, uint64_t now_ms) {
    uint64_t last = atomic_load_explicit(&d->mic_last_ms, memory_order_acquire);
    return last ? (int64_t)(now_ms >= last ? now_ms - last : 0) : -1;
}

static int mic_level(struct data *d) {
    if (!d->cfg.microphone) return -1;
    pthread_mutex_lock(&d->lock);
    int level = d->ana_mic;
    pthread_mutex_unlock(&d->lock);
    return level;
}

static void mic_input_failed(void *userdata, uint64_t count) {
    (void)count;
    struct data *d = userdata;
    close_output_gate(d);
    d->research_failed = 1;
    pw_main_loop_quit(d->loop);
}
