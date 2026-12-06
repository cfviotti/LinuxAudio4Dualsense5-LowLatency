static void mic_source_state(void *userdata, enum pw_stream_state old,
                             enum pw_stream_state state, const char *error) {
    (void)old;
    (void)error;
    struct data *d = userdata;
    pthread_mutex_lock(&d->mic_lock);
    d->mic_streaming = state == PW_STREAM_STATE_STREAMING;
    d->mic_r = d->mic_w = d->mic_ready = 0;
    pthread_mutex_unlock(&d->mic_lock);
    if (state == PW_STREAM_STATE_ERROR) mic_input_failed(d, 1);
}

static const struct pw_stream_events src_stream_events = {
    .version = PW_VERSION_STREAM_EVENTS,
    .state_changed = mic_source_state,
    .process = on_process_src,
};

static bool mic_start(struct data *d, struct pw_core *core) {
    if (!d->cfg.microphone) return true;
    int err;
    d->mic_decoder = opus_decoder_create(MIC_RATE, 1, &err);
    if (!d->mic_decoder || err != OPUS_OK) return false;
    struct pw_loop *loop = pw_main_loop_get_loop(d->loop);
    d->mic_error_event = pw_loop_add_event(loop, mic_input_failed, d);
    if (!d->mic_error_event) return false;
    struct pw_properties *properties = pw_properties_new(
            PW_KEY_MEDIA_TYPE, "Audio", PW_KEY_MEDIA_CATEGORY, "Capture",
            PW_KEY_MEDIA_CLASS, "Audio/Source", PW_KEY_NODE_NAME, "ds5_edge_mic_lab",
            PW_KEY_NODE_DESCRIPTION, "DualSense Edge microphone (BT lab)",
            "priority.session", "0", PW_KEY_NODE_LATENCY, "512/48000", NULL);
    if (!properties) return false;
    d->src_stream = pw_stream_new(core, "DualSense Edge microphone (BT lab)", properties);
    if (!d->src_stream) return false;
    pw_stream_add_listener(d->src_stream, &d->mic_listener, &src_stream_events, d);
    uint8_t storage[512];
    struct spa_pod_builder builder = SPA_POD_BUILDER_INIT(storage, sizeof(storage));
    struct spa_audio_info_raw info = {
        .format = SPA_AUDIO_FORMAT_F32, .rate = MIC_RATE, .channels = 1,
        .position = { SPA_AUDIO_CHANNEL_MONO },
    };
    const struct spa_pod *param = spa_format_audio_raw_build(&builder, SPA_PARAM_EnumFormat, &info);
    return param && pw_stream_connect(d->src_stream, PW_DIRECTION_OUTPUT, PW_ID_ANY,
                                      PW_STREAM_FLAG_MAP_BUFFERS, &param, 1) >= 0;
}

static void mic_destroy(struct data *d) {
    if (d->src_stream) pw_stream_destroy(d->src_stream);
    if (d->mic_error_event)
        pw_loop_destroy_source(pw_main_loop_get_loop(d->loop), d->mic_error_event);
    if (d->mic_decoder) opus_decoder_destroy(d->mic_decoder);
}
