/* Simulated PipeWire producer, actual worker thread, and an in-memory HID writer. */
#define main closed_sender_main
#define write fake_write
#define pw_stream_dequeue_buffer fake_dequeue_buffer
#define pw_stream_queue_buffer fake_queue_buffer
#include "candidate.c"
#undef main
#include <assert.h>

static struct data sender;
static struct pw_buffer *injected;
static _Atomic unsigned reports;
static _Atomic bool release_first_report;
static uint64_t latest_write_us;
static unsigned returned_buffers;

static void pause_briefly(void) {
    struct timespec delay = {.tv_nsec = 500000};
    nanosleep(&delay, NULL);
}

static void wait_for(_Atomic unsigned *value, unsigned wanted) {
    uint64_t deadline = packet_clock_us() + 2000000;
    while (atomic_load_explicit(value, memory_order_acquire) != wanted) {
        assert(packet_clock_us() < deadline);
        pause_briefly();
    }
}

struct pw_buffer *fake_dequeue_buffer(struct pw_stream *stream) {
    assert(stream == NULL);
    return injected;
}

int fake_queue_buffer(struct pw_stream *stream, struct pw_buffer *buffer) {
    assert(stream == NULL && buffer == injected);
    returned_buffers++;
    return 0;
}

ssize_t fake_write(int fd, const void *value, size_t size) {
    const uint8_t *packet = value;
    unsigned index = atomic_load_explicit(&reports, memory_order_relaxed);
    assert(fd == -1 && size == REPORT_SIZE && index < 3);
    assert(packet[0] == 0x36 && packet[1] == (index << 4) && packet[10] == index);
    assert(packet[9] == (index ? 21 : 30) && packet[142] == 0x96);
    uint32_t crc = ds_crc(packet, size - 4);
    for (int i = 0; i < 4; i++)
        assert(packet[size - 4 + i] == ((crc >> (8 * i)) & 255));
    if (index) {
        assert(sender.fade_pos == OPUS_FRAME);
#ifdef EDGE_REPRIME_PHASE_TEST
        assert(sender.phase_ordinal == 1 && sender.phase_count == 1);
#endif
        latest_write_us = packet_clock_us();
    }
    atomic_store_explicit(&reports, index + 1, memory_order_release);
    if (!index) {
        uint64_t deadline = packet_clock_us() + 2000000;
        while (!atomic_load_explicit(&release_first_report, memory_order_acquire)) {
            assert(packet_clock_us() < deadline);
            pause_briefly();
        }
    }
    return (ssize_t)size;
}

static void produce(unsigned frames) {
    float stereo[INPUT_BLOCK * SINK_CH];
    for (unsigned i = 0; i < frames * SINK_CH; i++)
        stereo[i] = (i & 1) ? -.2f : .1f;
    struct spa_chunk chunk = {.size = frames * SINK_CH * sizeof(float),
                              .stride = SINK_CH * sizeof(float)};
    struct spa_data data = {.data = stereo, .chunk = &chunk, .maxsize = sizeof(stereo)};
    struct spa_buffer buffer = {.n_datas = 1, .datas = &data};
    struct pw_buffer playback = {.buffer = &buffer};
    injected = &playback;
    on_process(&sender);
    injected = NULL;
}

static void command(const char *path, const char *contents) {
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600);
    assert(fd >= 0 && dprintf(fd, "%s", contents) == strlen(contents));
    assert(!close(fd));
}

int main(int argc, char **argv) {
    assert(argc == 3 && closed_sender_main(0, NULL) == 79 && reports == 0);
    sender.hidraw_fd = -1;
    sender.research_audio_only = 1;
    sender.volume_only_state = 1;
    sender.cfg.jack = 1;
    sender.output_ready = 1;
    sender.headphone_volume = 64;
    sender.fade_pos = FADE_SAMPLES;
    sender.block_attempted = sender.block_requested = 512;
#ifdef EDGE_REPRIME_PHASE_TEST
    sender.phase_pacing = true;
    sender.phase_margin_us = 400;
#endif
    sender.preset_path = argv[1];
    sender.reprime_path = argv[2];
    research_control_slot = 30;
    assert(!pthread_mutex_init(&sender.lock, NULL));
    assert(init_encoders(&sender, 1));

    command(sender.preset_path, "30\n");
    command(sender.reprime_path, "10 30\n");
    read_reprime_command(&sender, 0, true);
    reload_control_slot(&sender, 0);
    assert(sender.reprime_requested == 0);
    command(sender.reprime_path, "11 21\n");
    reload_control_slot(&sender, 0);
    assert(sender.reprime_requested == 0);
    assert(!pthread_create(&sender.worker, NULL, worker_main, &sender));

    produce(INPUT_BLOCK);
    wait_for(&reports, 1);
    produce(INPUT_BLOCK);
    produce(INPUT_BLOCK);
    produce(INPUT_BLOCK / 2);
    assert(sender.queue_head - sender.queue_tail == 2 && sender.acc_frames == INPUT_BLOCK / 2);

    command(sender.preset_path, "21\n");
    reload_control_slot(&sender, 0);
    assert(sender.reprime_requested == 1);
    uint64_t released_at = packet_clock_us();
    atomic_store_explicit(&release_first_report, true, memory_order_release);
    wait_for(&sender.reprime_started, 1);
    for (unsigned i = 0; i < 12; i++) {
        assert(sender.reprime_resumed == 0);
        produce(INPUT_BLOCK);
    }
    assert(sender.acc_frames == 0 && reports == 1);
    wait_for(&sender.reprime_resumed, 1);
    assert(sender.queue_head == sender.queue_tail && reports == 1);
    reload_control_slot(&sender, 0);
    assert(sender.reprime_requested == 1);
    produce(INPUT_BLOCK / 2);
    assert(sender.queue_head == sender.queue_tail && reports == 1);
    produce(INPUT_BLOCK / 2);
    wait_for(&reports, 2);
    uint64_t first_pause = latest_write_us - released_at;
    assert(first_pause >= 60000);

    command(sender.reprime_path, "12 21\n");
    uint64_t second_requested_at = packet_clock_us();
    reload_control_slot(&sender, 0);
    assert(sender.reprime_requested == 2);
    wait_for(&sender.reprime_resumed, 2);
    produce(INPUT_BLOCK);
    wait_for(&reports, 3);
    assert(latest_write_us - second_requested_at >= 60000);

    close_output_gate(&sender);
    assert(!wait_worker_done(&sender, 250));
    assert(!pthread_join(sender.worker, NULL));
    assert(sender.seq == 3 && sender.counter == 3 && sender.research_failed == 0);
    assert(returned_buffers == 19);
    printf("60 ms hold, two stale queued blocks and partial PCM discarded; "
           "%u callbacks returned; FE30/#0 → FE21/#1 after %.1f ms → FE21/#2 after %.1f ms\n",
           returned_buffers, first_pause / 1000.0, (latest_write_us - second_requested_at) / 1000.0);
    destroy_encoders(&sender);
    pthread_mutex_destroy(&sender.lock);
    return 0;
}
