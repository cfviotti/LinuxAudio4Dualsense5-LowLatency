#define main closed_sender_main
#define write fake_write
#include "candidate.c"
#undef main
#include <assert.h>

enum { TOTAL = 257, SHORT_BYTES = 270, LONG_BYTES = 334 };
static uint8_t baseline[TOTAL][LONG_BYTES], setup_reference[78];
static unsigned reports, setups, active_fe;
static bool short_report;

ssize_t fake_write(int fd, const void *value, size_t size) {
    const uint8_t *packet = value;
    assert(fd == -1 && size >= 4);
    uint8_t prefix = 0xa2;
    uint32_t crc = crc32(crc32(0, &prefix, 1), packet, size - 4);
    for (unsigned i = 0; i < 4; ++i) assert(packet[size - 4 + i] == (uint8_t)(crc >> (8 * i)));
    if (packet[0] == 0x31) {
        assert(size == sizeof(setup_reference) && !reports && !setups);
        if (short_report) assert(!memcmp(setup_reference, packet, size));
        else memcpy(setup_reference, packet, size);
        ++setups;
        return (ssize_t)size;
    }
    assert(setups == 1 && reports < TOTAL);
    assert(size == (short_report ? SHORT_BYTES : LONG_BYTES) && packet[0] == (short_report ? 0x34 : 0x35));
    assert(packet[1] == (reports % 16) * 16 && packet[9] == active_fe && packet[10] == reports % 256);
    assert(packet[11] == 0x96 && packet[12] == 200 && opus_packet_get_nb_samples(packet + 13, 200, 48000) == 480);
    if (short_report) assert(!memcmp(baseline[reports] + 1, packet + 1, size - 5));
    else memcpy(baseline[reports], packet, size);
    for (unsigned i = 213; i < size - 4; ++i) assert(packet[i] == 0);
    ++reports;
    return (ssize_t)size;
}

static void exercise(unsigned codec, unsigned fe, bool compact) {
    active_fe = fe;
    short_report = compact;
    reports = setups = 0;
    struct data d = {.hidraw_fd = -1, .research_audio_only = 1, .cfg.jack = 1, .volume_only_state = 1,
                     .neo_headset = true, .neo34_headset = compact, .neo_headset_fe = fe};
    atomic_init(&d.headphone_volume, 92);
    atomic_init(&d.neo_headset_gain, 0);
    atomic_store_explicit(&research_control_slot, fe, memory_order_relaxed);
    assert(!pthread_mutex_init(&d.lock, NULL) && init_encoders(&d, codec) && !send_setup(&d));
    for (unsigned i = 0; i < TOTAL; ++i) {
        float block[INPUT_BLOCK * SINK_CH];
        for (unsigned j = 0; j < INPUT_BLOCK * SINK_CH; ++j) {
            float t = (i * INPUT_BLOCK + j / SINK_CH) / (float)SRC_RATE;
            block[j] = .15f * sinf(2.f * M_PI * (j & 1 ? 719.f : 357.f) * t);
        }
        send_block(&d, block);
        assert(!d.research_failed && reports == i + 1);
    }
    destroy_encoders(&d);
    pthread_mutex_destroy(&d.lock);
}

int main(void) {
    assert(closed_sender_main(0, NULL) == 79 && !reports && !setups);
    for (unsigned fe = 0; fe < 256; ++fe) {
        assert(neo34_nearby_fe(fe) == (fe == 29 || fe == 30 || fe == 31));
        assert(neo34_upper_fe(fe) == (fe == 33 || fe == 34 || fe == 35 || fe == 36));
    }
    for (unsigned fe = 28; fe <= 36; ++fe)
        for (unsigned codec = 0; codec <= 1; ++codec) {
            exercise(codec, fe, false);
            exercise(codec, fe, true);
        }
    puts("9,252 synthetic reports verified at FE28–36: identical setup and retained bytes, declared lengths, CRCs and counter wraps.");
    return 0;
}
