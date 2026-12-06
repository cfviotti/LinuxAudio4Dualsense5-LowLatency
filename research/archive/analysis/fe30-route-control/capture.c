/* Fake writer captures generated setup and two audio reports; no HID access. */
#define main research_program_main
#define write capture_write
#define opus_encode_float fake_encode
#include "research.c"
#undef main

static unsigned char captured[3][398];
static size_t lengths[3];
static int calls;

ssize_t capture_write(int fd, const void *buf, size_t n) {
    (void)fd;
    if (calls >= 3 || n > sizeof(captured[0])) return -1;
    memcpy(captured[calls], buf, n);
    lengths[calls++] = n;
    return (ssize_t)n;
}

opus_int32 fake_encode(OpusEncoder *e, const float *p, int f,
                       unsigned char *out, opus_int32 n) {
    (void)e; (void)p; (void)f;
    memset(out, 0x45, n);
    return n;
}

int main(void) {
    if (research_control_slot_init()) return 7;
    struct data d = {0};
    d.research_audio_only = 1;
    d.volume_only_state = 1;
    d.headphone_volume = 64;
    d.cfg.jack = 1;
    d.fade_pos = FADE_SAMPLES;
    if (pthread_mutex_init(&d.lock, NULL)) return 1;
    atomic_init(&d.output_gate, 0);
    atomic_init(&d.research_failed, 0);
    if (send_setup(&d)) return 2;
    float pcm[INPUT_BLOCK * SINK_CH] = {0};
    send_block(&d, pcm);
    send_block(&d, pcm);
    if (calls != 3 || lengths[0] != 78 || lengths[1] != 398 ||
        lengths[2] != 398 || d.research_failed) return 3;
    for (int i = 0; i < calls; i++) {
        for (size_t j = 0; j < lengths[i]; j++) printf("%02x", captured[i][j]);
        putchar('\n');
    }
    return pthread_mutex_destroy(&d.lock) != 0;
}
