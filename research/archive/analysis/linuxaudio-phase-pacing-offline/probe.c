/* Exercise the generated deadline clock and queue slot without any real devices. */
#define main closed_sender_main
#define write fake_write
#include "candidate.c"
#undef main
#include <assert.h>

static unsigned reports;

ssize_t fake_write(int fd, const void *value, size_t size) {
    const uint8_t *packet = value;
    assert(fd == -1 && size == 398 && packet[0] == 0x36 && packet[142] == 0x96);
    assert(packet[9] == 28 && packet[10] == reports);
    assert(opus_packet_get_nb_samples(packet + 144, 200, SRC_RATE) == 480);
    uint32_t crc = ds_crc(packet, size - 4);
    for (int i = 0; i < 4; i++)
        assert(packet[size - 4 + i] == ((crc >> (8 * i)) & 255));
    reports++;
    return (ssize_t)size;
}

static void timing_model(int ppm) {
    struct data sender = {.phase_margin_us = 400};
    uint64_t max_steady_age = 0;
    const uint64_t epoch = 70000;
    for (uint64_t i = 0; i < 60000; i++) {
        uint64_t ready = epoch + i * 32000000000ULL / (3 * (1000000 + ppm));
        ready += i % 2 ? 350 : 0;
        uint64_t now = ready > sender.packet_last_attempt_us ? ready : sender.packet_last_attempt_us;
        uint64_t target = phase_deadline(&sender, ready, now);
        if (i == 111) target += 20000;
        assert(target >= ready && (!i || target - sender.packet_last_attempt_us >= 9700));
        if (i > 760 && target - ready > max_steady_age) max_steady_age = target - ready;
        sender.packet_last_attempt_us = target;
    }
    assert(max_steady_age <= 800);
    uint64_t return_from_idle = sender.phase_last_ready + 100000;
    assert(phase_deadline(&sender, return_from_idle, return_from_idle) == return_from_idle + 400);
    assert(sender.phase_count == 1 && sender.phase_ordinal == 1);
    printf("%+d ppm after an inserted 20 ms stall: steady maximum %llu µs, idle reset checked\n",
           ppm, (unsigned long long)max_steady_age);
}

int main(void) {
    assert(closed_sender_main(0, NULL) == 79 && reports == 0);
    assert(INPUT_BLOCK == 512 && OPUS_FRAME == 480);
    timing_model(+100);
    timing_model(-100);
    struct data sender = {
        .phase_pacing = true, .phase_margin_us = 400, .hidraw_fd = -1,
        .research_audio_only = 1, .volume_only_state = 1,
    };
    sender.cfg.jack = 1;
    sender.headphone_volume = 64;
    research_control_slot = 28;
    assert(!pthread_mutex_init(&sender.lock, NULL) && init_encoders(&sender, 1));
    float stereo[INPUT_BLOCK * SINK_CH] = {0};
    for (unsigned i = 0; i < 3; i++) {
#ifdef EDGE_PHASE_REPRIME_TEST
        assert(!worker_push(&sender, stereo, 0));
#else
        assert(!worker_push(&sender, stereo));
#endif
        assert(sender.phase_slot_ready[i] > 0);
        sender.phase_ready = sender.phase_slot_ready[i];
        sender.queue_tail++;
        uint64_t last = sender.packet_last_attempt_us;
        send_block(&sender, sender.worker_slots[i]);
        if (i) assert(sender.packet_last_attempt_us - last >= 9700);
    }
    assert(reports == 3 && !sender.research_failed);
    destroy_encoders(&sender);
    pthread_mutex_destroy(&sender.lock);
    puts("Three 398-byte CRC-valid fake writes retained 480 Opus frames and ≥9.7 ms spacing");
    return 0;
}
