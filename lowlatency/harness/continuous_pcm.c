/* Exact, repeating interleaved-S16 stereo source with bounded callback stamps. */
#define _GNU_SOURCE
#include <fcntl.h>
#include <inttypes.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <pipewire/pipewire.h>
#include <spa/node/io.h>
#include <spa/param/audio/format-utils.h>

enum { RATE = 48000, TRACE_CAP = 512, MAX_FRAMES = 1000000 };
#define LEAD_NS INT64_C(350000000)
#define TRACE_NS INT64_C(100000000)
#define MAX_SECONDS INT64_C(600)

struct trace_row {
    atomic_uint_fast64_t seq, first_frame, before_ns, after_ns, cycle_frames, chunk_frames, active_frames;
};
struct session {
    struct pw_main_loop *loop;
    struct pw_stream *stream;
    struct spa_source *trace_timer, *end_timer;
    _Atomic(struct spa_io_position *) position;
    _Atomic int64_t base;
    atomic_bool failed;
    bool running, repeat;
    int telemetry_fd;
    int16_t *pcm;
    uint64_t period_frames, next_frame, read_index;
    atomic_uint_fast64_t write_index;
    struct trace_row trace[TRACE_CAP];
};

static int64_t clock_ns(void) {
    struct timespec now;
    return clock_gettime(CLOCK_MONOTONIC, &now) == 0
        ? (int64_t)now.tv_sec * INT64_C(1000000000) + now.tv_nsec : 0;
}

static void process(void *userdata) {
    struct session *s = userdata;
    struct pw_buffer *buffer = pw_stream_dequeue_buffer(s->stream);
    if (!buffer) return;
    struct spa_buffer *spa = buffer->buffer;
    if (!spa || spa->n_datas != 1 || !spa->datas[0].data || !spa->datas[0].chunk) {
        atomic_store(&s->failed, true);
        pw_stream_queue_buffer(s->stream, buffer);
        return;
    }
    struct spa_data *data = &spa->datas[0];
    struct spa_io_position *position = atomic_load_explicit(&s->position, memory_order_relaxed);
    uint64_t cycle = position ? position->clock.duration : 0;
    uint32_t capacity = data->maxsize / 4;
    uint32_t frames = (uint32_t)SPA_MIN(capacity, buffer->requested ? buffer->requested : cycle);
    int16_t *dest = data->data;
    memset(dest, 0, frames * 4);
    data->chunk->offset = 0;
    data->chunk->stride = 4;
    data->chunk->size = frames * 4;
    buffer->size = frames;

    int64_t base = atomic_load_explicit(&s->base, memory_order_acquire);
    uint32_t active = 0;
    uint64_t first = s->next_frame;
    if (base > 0 && frames && clock_ns() >= base && (s->repeat || first < s->period_frames)) {
        active = s->repeat ? frames : (uint32_t)SPA_MIN(frames, s->period_frames - first);
        uint32_t copied = 0;
        while (copied < active) {
            uint64_t phase = (first + copied) % s->period_frames;
            uint32_t span = (uint32_t)SPA_MIN(active - copied, s->period_frames - phase);
            memcpy(dest + copied * 2, s->pcm + phase * 2, span * 4);
            copied += span;
        }
    }
    int64_t before = active ? clock_ns() : 0;
    if (pw_stream_queue_buffer(s->stream, buffer) < 0) {
        atomic_store(&s->failed, true);
        return;
    }
    if (active) {
        int64_t after = clock_ns();
        uint64_t index = atomic_load_explicit(&s->write_index, memory_order_relaxed);
        struct trace_row *row = &s->trace[index % TRACE_CAP];
        atomic_store_explicit(&row->first_frame, first, memory_order_relaxed);
        atomic_store_explicit(&row->before_ns, (uint64_t)before, memory_order_relaxed);
        atomic_store_explicit(&row->after_ns, (uint64_t)after, memory_order_relaxed);
        atomic_store_explicit(&row->cycle_frames, cycle, memory_order_relaxed);
        atomic_store_explicit(&row->chunk_frames, frames, memory_order_relaxed);
        atomic_store_explicit(&row->active_frames, active, memory_order_relaxed);
        atomic_store_explicit(&row->seq, index + 1, memory_order_release);
        atomic_store_explicit(&s->write_index, index + 1, memory_order_release);
        s->next_frame += active;
    }
}

static void state_changed(void *userdata, enum pw_stream_state old,
                          enum pw_stream_state state, const char *error) {
    (void)old; (void)error;
    struct session *s = userdata;
    if (state == PW_STREAM_STATE_ERROR ||
            (s->running && state != PW_STREAM_STATE_STREAMING && atomic_load(&s->base))) {
        atomic_store(&s->failed, true);
        pw_main_loop_quit(s->loop);
    }
    s->running = state == PW_STREAM_STATE_STREAMING;
}

static void io_changed(void *userdata, uint32_t id, void *area, uint32_t size) {
    struct session *s = userdata;
    if (id == SPA_IO_Position)
        atomic_store(&s->position, size >= sizeof(struct spa_io_position) ? area : NULL);
}

static const struct pw_stream_events events = {
    PW_VERSION_STREAM_EVENTS, .process = process, .state_changed = state_changed, .io_changed = io_changed,
};

static void cancel(void *userdata, int signum) {
    (void)signum;
    struct session *s = userdata;
    atomic_store(&s->failed, true);
    pw_main_loop_quit(s->loop);
}

static void expire(void *userdata, uint64_t count) {
    (void)count;
    cancel(userdata, 0);
}

static int set_timer(struct session *s, struct spa_source *timer, int64_t first, int64_t interval) {
    struct timespec at = {first / INT64_C(1000000000), first % INT64_C(1000000000)};
    struct timespec repeat = {interval / INT64_C(1000000000), interval % INT64_C(1000000000)};
    return pw_loop_update_timer(pw_main_loop_get_loop(s->loop), timer, &at,
                                interval ? &repeat : NULL, false);
}

static void drain(void *userdata, uint64_t count) {
    (void)count;
    struct session *s = userdata;
    uint64_t end = atomic_load_explicit(&s->write_index, memory_order_acquire);
    if (end - s->read_index > TRACE_CAP) { cancel(s, 0); return; }
    while (s->read_index < end) {
        uint64_t index = s->read_index;
        struct trace_row *row = &s->trace[index % TRACE_CAP];
        if (atomic_load_explicit(&row->seq, memory_order_acquire) != index + 1) {
            cancel(s, 0); return;
        }
        uint64_t frame = atomic_load_explicit(&row->first_frame, memory_order_relaxed);
        uint64_t before = atomic_load_explicit(&row->before_ns, memory_order_relaxed);
        uint64_t after = atomic_load_explicit(&row->after_ns, memory_order_relaxed);
        uint64_t cycle = atomic_load_explicit(&row->cycle_frames, memory_order_relaxed);
        uint64_t chunk = atomic_load_explicit(&row->chunk_frames, memory_order_relaxed);
        uint64_t active = atomic_load_explicit(&row->active_frames, memory_order_relaxed);
        if (atomic_load_explicit(&row->seq, memory_order_acquire) != index + 1 ||
                !before || after < before || !active || active > chunk ||
                dprintf(s->telemetry_fd,
                        "{\"first_frame\":%" PRIu64 ",\"active_frames\":%" PRIu64
                        ",\"before_ns\":%" PRIu64 ",\"after_ns\":%" PRIu64
                        ",\"cycle_frames\":%" PRIu64 ",\"chunk_frames\":%" PRIu64 "}\n",
                        frame, active, before, after, cycle, chunk) < 0) {
            cancel(s, 0); return;
        }
        ++s->read_index;
    }
}

static void arm(void *userdata, int signum) {
    (void)signum;
    struct session *s = userdata;
    int64_t now = clock_ns();
    if (now <= 0 || atomic_load(&s->base) || !s->running ||
            set_timer(s, s->end_timer, MAX_SECONDS * INT64_C(1000000000), 0) < 0) {
        cancel(s, 0); return;
    }
    int64_t base = now + LEAD_NS;
    atomic_store_explicit(&s->base, base, memory_order_release);
    if (dprintf(STDOUT_FILENO, "base_ns=%" PRId64 "\n", base) < 0)
        cancel(s, 0);
}

static bool token(const char *s) {
    return *s && strlen(s) < 64 && strspn(s, "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-") == strlen(s);
}

int main(int argc, char **argv) {
    if (argc != 6 || !token(argv[1]) || argv[2][0] != '/' || argv[3][0] != '/' ||
            (strcmp(argv[4], "loop") && strcmp(argv[4], "once")) ||
            (strcmp(argv[5], "256") && strcmp(argv[5], "512"))) return 79;
    int input = open(argv[2], O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    if (input < 0) return 79;
    struct stat st;
    if (fstat(input, &st) < 0 || !S_ISREG(st.st_mode) || st.st_size <= 0 ||
            st.st_size % 4 || st.st_size / 4 > MAX_FRAMES) { close(input); return 79; }
    uint64_t frames = (uint64_t)st.st_size / 4;
    int16_t *pcm = malloc((size_t)st.st_size);
    if (!pcm) { close(input); return 1; }
    size_t offset = 0;
    while (offset < (size_t)st.st_size) {
        ssize_t got = read(input, (char *)pcm + offset, (size_t)st.st_size - offset);
        if (got <= 0) { close(input); free(pcm); return 1; }
        offset += (size_t)got;
    }
    close(input);
    int fd = open(argv[3], O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) { free(pcm); return 79; }
    struct session s = {.pcm = pcm, .period_frames = frames, .telemetry_fd = fd,
                        .repeat = strcmp(argv[4], "loop") == 0};
    atomic_init(&s.base, 0);
    atomic_init(&s.failed, false);
    atomic_init(&s.write_index, 0);
    atomic_init(&s.position, NULL);
    pw_init(&argc, &argv);
    s.loop = pw_main_loop_new(NULL);
    if (!s.loop) { close(fd); free(pcm); return 1; }
    struct pw_loop *loop = pw_main_loop_get_loop(s.loop);
    s.trace_timer = pw_loop_add_timer(loop, drain, &s);
    s.end_timer = pw_loop_add_timer(loop, expire, &s);
    bool ready = s.trace_timer && s.end_timer &&
        pw_loop_add_signal(loop, SIGUSR1, arm, &s) &&
        pw_loop_add_signal(loop, SIGTERM, cancel, &s) &&
        pw_loop_add_signal(loop, SIGINT, cancel, &s) &&
        set_timer(&s, s.trace_timer, TRACE_NS, TRACE_NS) >= 0 &&
        set_timer(&s, s.end_timer, INT64_C(14000000000), 0) >= 0;
    if (ready) {
        struct pw_properties *props = pw_properties_new(PW_KEY_NODE_NAME, argv[1],
            PW_KEY_MEDIA_TYPE, "Audio", PW_KEY_MEDIA_CATEGORY, "Playback",
            PW_KEY_MEDIA_CLASS, "Stream/Output/Audio", PW_KEY_NODE_AUTOCONNECT, "false",
            PW_KEY_NODE_LATENCY, strcmp(argv[5], "256") == 0 ? "256/48000" : "512/48000", NULL);
        if (!props) ready = false;
        else {
            s.stream = pw_stream_new_simple(loop, argv[1], props, &events, &s);
            if (!s.stream) ready = false;
            else {
                uint8_t pod[1024];
                struct spa_pod_builder builder = SPA_POD_BUILDER_INIT(pod, sizeof(pod));
                const struct spa_pod *params[] = {spa_format_audio_raw_build(&builder, SPA_PARAM_EnumFormat,
                    &SPA_AUDIO_INFO_RAW_INIT(.format = SPA_AUDIO_FORMAT_S16_LE, .rate = RATE, .channels = 2,
                        .position = {SPA_AUDIO_CHANNEL_FL, SPA_AUDIO_CHANNEL_FR}))};
                ready = pw_stream_connect(s.stream, PW_DIRECTION_OUTPUT, PW_ID_ANY,
                    PW_STREAM_FLAG_MAP_BUFFERS | PW_STREAM_FLAG_RT_PROCESS, params, 1) >= 0;
            }
        }
    }
    if (ready) pw_main_loop_run(s.loop);
    atomic_store(&s.base, 0);
    drain(&s, 0);
    if (s.stream) pw_stream_destroy(s.stream);
    pw_main_loop_destroy(s.loop);
    pw_deinit();
    bool complete = ready && !atomic_load(&s.failed) && s.read_index > 0;
    if (close(fd) < 0) complete = false;
    free(pcm);
    return complete ? 0 : 1;
}
