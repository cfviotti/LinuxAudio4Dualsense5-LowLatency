/* Exercise the real PCM accumulator and report builder with synthetic buffers. */
#define main closed_sender_main
#define write fake_write
#define pw_stream_dequeue_buffer fake_dequeue_buffer
#define pw_stream_queue_buffer fake_queue_buffer
#include "candidate.c"
#undef main
#include <assert.h>

static struct pw_buffer *injected;
static unsigned queued_buffers, reports;
static OpusDecoder *decoder;

struct pw_buffer *fake_dequeue_buffer(struct pw_stream *stream) {
    assert(stream == NULL);
    return injected;
}

int fake_queue_buffer(struct pw_stream *stream, struct pw_buffer *buffer) {
    assert(stream == NULL && buffer == injected);
    queued_buffers++;
    return 0;
}

ssize_t fake_write(int fd, const void *value, size_t size) {
    const uint8_t *packet = value;
    assert(fd == -1 && size == REPORT_SIZE && size == 398);
    assert(packet[0] == 0x36 && packet[1] == ((reports & 15) << 4));
    assert(packet[9] == 30 && packet[10] == (reports & 255));
    assert(packet[76] == 0x92 && packet[77] == 64);
    for (int byte = 78; byte < 142; byte++)
        assert(packet[byte] == 0);
    assert(packet[142] == 0x96 && packet[143] == 200);
    uint32_t crc = ds_crc(packet, size - 4);
    for (int byte = 0; byte < 4; byte++)
        assert(packet[size - 4 + byte] == ((crc >> (8 * byte)) & 255));

    const uint8_t *opus = packet + 144;
    assert(opus[0] == (OPUS_FRAME == 240 ? 0xef : 0xf4));
    assert(opus_packet_get_nb_samples(opus, 200, SRC_RATE) == OPUS_FRAME);
    assert(opus_packet_get_nb_channels(opus) == CHANNELS);
    float decoded[OPUS_FRAME * CHANNELS];
    assert(opus_decode_float(decoder, opus, 200, decoded, OPUS_FRAME, 0) == OPUS_FRAME);
    reports++;
    return (ssize_t)size;
}

int main(void) {
    assert(closed_sender_main(0, NULL) == 79 && reports == 0);
    struct data sender = {0};
    sender.hidraw_fd = -1;
    sender.research_audio_only = 1;
    sender.volume_only_state = 1;
    sender.cfg.jack = 1;
    sender.output_ready = 1;
    sender.headphone_volume = 64;
    sender.fade_pos = FADE_SAMPLES;
    research_control_slot = 30;
    assert(!pthread_mutex_init(&sender.lock, NULL));
    assert(init_encoders(&sender, 1));
    int error = 0;
    decoder = opus_decoder_create(SRC_RATE, CHANNELS, &error);
    assert(decoder && error == OPUS_OK);

    const unsigned chunk_sizes[] = {128, 256, 512};
    float input[512 * SINK_CH] = {0};
    struct spa_chunk chunk = {.stride = SINK_CH * sizeof(float)};
    struct spa_data data = {.data = input, .chunk = &chunk, .maxsize = sizeof(input)};
    struct spa_buffer buffer = {.n_datas = 1, .datas = &data};
    struct pw_buffer playback = {.buffer = &buffer};
    injected = &playback;
    unsigned input_frames = 0;
    for (unsigned i = 0; i < 384; i++) {
        unsigned frames = chunk_sizes[i % 3];
        for (unsigned frame = 0; frame < frames; frame++) {
            float time = (float)(input_frames + frame) / SRC_RATE;
            input[frame * SINK_CH] = .3f * sinf(2.f * M_PI * 523.f * time);
            input[frame * SINK_CH + 1] = .2f * sinf(2.f * M_PI * 659.f * time);
        }
        chunk.size = frames * chunk.stride;
        input_frames += frames;
        on_process(&sender);
        unsigned head = sender.queue_head;
        while (sender.queue_tail != head) {
            unsigned slot = sender.queue_tail % 8;
            send_block(&sender, sender.worker_slots[slot]);
            sender.queue_tail++;
        }
        assert(!sender.research_failed && reports == input_frames / INPUT_BLOCK);
        assert(queued_buffers == i + 1);
    }
    printf("%u input frames in %u callbacks → %u CRC-valid fixed-length reports, each %d decoded frames\n",
           input_frames, queued_buffers, reports, OPUS_FRAME);
    opus_decoder_destroy(decoder);
    destroy_encoders(&sender);
    pthread_mutex_destroy(&sender.lock);
    return 0;
}
