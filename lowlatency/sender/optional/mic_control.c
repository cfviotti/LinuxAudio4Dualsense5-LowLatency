/* DSZ build_audio_control: keep ordinary input enabled in both directions. */
static int mic_write_control(struct data *d, bool enable) {
    uint8_t packet[142] = {0x32, (uint8_t)(d->seq << 4), 0x91, 0x01,
                           enable ? 0x03 : 0x02};
    uint32_t crc = ds_crc(packet, sizeof(packet) - 4);
    for (unsigned i = 0; i < 4; ++i) packet[138 + i] = crc >> (8 * i);
    d->seq = (d->seq + 1) & 15;
    return write(d->hidraw_fd, packet, sizeof(packet)) == sizeof(packet) ? 0 : -1;
}

/* Called after the normal writer has stopped. A short write is ambiguous. */
static int mic_end_duplex(struct data *d) {
    if (!d->mic_dirty) return 0;
    int rc = mic_write_control(d, false);
    uint8_t state[78] = {0x31, (uint8_t)(d->seq << 4), 0x10, 0x40, 0x02};
    state[12] = 0x10; /* power_save_control.MIC_MUTE */
    uint32_t crc = ds_crc(state, 74);
    for (unsigned i = 0; i < 4; ++i) state[74 + i] = crc >> (8 * i);
    ssize_t wrote = write(d->hidraw_fd, state, sizeof(state));
    return rc == 0 && wrote == sizeof(state) ? 0 : -1;
}
