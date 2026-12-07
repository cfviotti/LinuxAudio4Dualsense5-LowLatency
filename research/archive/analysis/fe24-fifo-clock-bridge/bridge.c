/* Private diagnostic only: manual links, generated audio and separate drivers. */
#include "fifo.h"
#include <inttypes.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>
#include <fcntl.h>
#include <pipewire/pipewire.h>
#include <spa/param/audio/format-utils.h>

#define MAX_ROWS 16000u
struct row { uint64_t begin, end, ordinal, captured, depth; int result, queued; };
struct state;
struct endpoint { struct state *s; struct pw_stream *stream; struct spa_hook hook;
                  struct row rows[MAX_ROWS]; unsigned count; int capture, started; };
struct state { struct pw_main_loop *loop; struct pw_context *context; struct pw_core *core;
               struct spa_source *timer; struct endpoint in, out; struct fifo fifo;
               _Atomic int armed; uint64_t end_ns; int stopped, completed; const char *capture_group, *playback_group; };

static uint64_t now_ns(void)
{
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) return 0;
    return (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec;
}
static void process(void *arg)
{
    struct endpoint *e = arg;
    struct state *s = e->s;
    uint64_t begin = now_ns(), depth = 0, ordinal = UINT64_MAX, captured = 0;
    int result = -1, queued;
    struct pw_buffer *b = pw_stream_dequeue_buffer(e->stream);
    if (!begin) fail(&s->fifo,CLOCK_ERROR);
    if (!b) { fail(&s->fifo,BAD_BUFFER); return; }
    if (!b->buffer || b->buffer->n_datas != 1) { fail(&s->fifo,BAD_BUFFER); goto done; }
    struct spa_data *d = &b->buffer->datas[0];
    if (!d->data || !d->chunk || d->maxsize < SAMPLES*sizeof(float)) {
        fail(&s->fifo,BAD_BUFFER); goto done;
    }
    if (!atomic_load_explicit(&s->armed,memory_order_acquire)) {
        result = 2;
        if (!e->capture) {
            memset(d->data,0,SAMPLES*sizeof(float));
            *d->chunk = (struct spa_chunk){.offset=0,.size=SAMPLES*sizeof(float),
                                         .stride=CHANNELS*sizeof(float)};
            b->size=FRAMES;
        }
        goto done;
    }
    if (e->capture) {
        if (d->chunk->offset > d->maxsize || d->chunk->offset % sizeof(float) ||
            d->chunk->size != SAMPLES*sizeof(float) ||
            d->chunk->size > d->maxsize-d->chunk->offset ||
            (d->chunk->stride && d->chunk->stride != CHANNELS*sizeof(float))) {
            fail(&s->fifo,BAD_BUFFER); goto done;
        }
        ordinal = atomic_load_explicit(&s->fifo.written,memory_order_relaxed);
        result = push(&s->fifo,(const float *)((const char *)d->data+d->chunk->offset),begin,&depth);
        captured = begin;
    } else {
        struct pw_time t = {0};
        int time_status = pw_stream_get_time_n(e->stream,&t,sizeof(t));
        uint64_t frames = b->requested ? b->requested : (time_status >= 0 ? t.size : 0);
        if (frames != FRAMES) { fail(&s->fifo,BAD_BUFFER); goto empty; }
        result = pop(&s->fifo,d->data,&e->started,&ordinal,&captured,&depth);
        if (result < 0) goto empty;
        if (result == 1) memset(d->data,0,SAMPLES*sizeof(float));
        *d->chunk = (struct spa_chunk){.offset=0,.size=SAMPLES*sizeof(float),
                                     .stride=CHANNELS*sizeof(float)};
        b->size = FRAMES;
        goto done;
empty:
        *d->chunk = (struct spa_chunk){.offset=0,.size=0,.stride=CHANNELS*sizeof(float)};
        b->size = 0;
    }
done:
    queued = pw_stream_queue_buffer(e->stream,b);
    if (queued < 0) fail(&s->fifo,QUEUE_ERROR);
    uint64_t end = now_ns();
    if (!end || end < begin) fail(&s->fifo,CLOCK_ERROR);
    if (e->count >= MAX_ROWS) { fail(&s->fifo,LOG_OVERFLOW); return; }
    e->rows[e->count++] = (struct row){begin,end,ordinal,captured,depth,result,queued};
}
static const struct pw_stream_events events = { .version=PW_VERSION_STREAM_EVENTS, .process=process };
static void tick(void *arg, uint64_t expirations)
{
    (void)expirations;
    struct state *s = arg;
    uint64_t now = now_ns();
    if (!now) fail(&s->fifo,CLOCK_ERROR);
    if (!now || now >= s->end_ns || atomic_load_explicit(&s->fifo.fault,memory_order_acquire)) {
        s->completed = now >= s->end_ns && !atomic_load_explicit(&s->fifo.fault,memory_order_acquire);
        s->stopped = 1;
        pw_main_loop_quit(s->loop);
    }
}
static void arm(void *arg, int sig)
{
    (void)sig;
    struct state *s = arg;
    atomic_store_explicit(&s->armed,1,memory_order_release);
}
static void quit(void *arg, int sig)
{
    (void)sig;
    struct state *s = arg;
    s->stopped = 1;
    pw_main_loop_quit(s->loop);
}
static int connect_stream(struct state *s, struct endpoint *e)
{
    struct pw_properties *props = pw_properties_new(
        PW_KEY_NODE_NAME,e->capture ? "edge-fifo-capture" : "edge-fifo-playback",
        PW_KEY_MEDIA_CLASS,e->capture ? "Stream/Input/Audio" : "Stream/Output/Audio",
        PW_KEY_NODE_GROUP,e->capture ? s->capture_group : s->playback_group,
        PW_KEY_NODE_LATENCY,"512/48000", PW_KEY_NODE_AUTOCONNECT,"false",
        PW_KEY_NODE_DONT_RECONNECT,"true", NULL);
    e->stream = pw_stream_new(s->core,e->capture ? "FIFO capture" : "FIFO playback",props);
    if (!e->stream) return -1;
    pw_stream_add_listener(e->stream,&e->hook,&events,e);
    uint8_t storage[256];
    struct spa_pod_builder builder = SPA_POD_BUILDER_INIT(storage,sizeof(storage));
    struct spa_audio_info_raw format = {.format=SPA_AUDIO_FORMAT_F32,.rate=48000,.channels=2,
                                       .position={SPA_AUDIO_CHANNEL_FL,SPA_AUDIO_CHANNEL_FR}};
    const struct spa_pod *params[] = {spa_format_audio_raw_build(&builder,SPA_PARAM_EnumFormat,&format)};
    return pw_stream_connect(e->stream,e->capture ? PW_DIRECTION_INPUT : PW_DIRECTION_OUTPUT,
                             PW_ID_ANY,PW_STREAM_FLAG_MAP_BUFFERS|PW_STREAM_FLAG_RT_PROCESS,params,1);
}
static void rows(FILE *f, const char *side, struct endpoint *e)
{
    for (unsigned i=0; i<e->count; i++) {
        struct row *r=&e->rows[i];
        fprintf(f,"%s,%u,%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%d,%d\n",
                side,i,r->begin,r->end,r->ordinal,r->captured,r->depth,r->result,r->queued);
    }
}
int main(int argc, char **argv)
{
    /* Only the controlled, networkless test container is in scope. */
    if (argc != 5 || !getenv("EDGE_FIFO_PRIVATE_FIXTURE") ||
        strcmp(getenv("EDGE_FIFO_PRIVATE_FIXTURE"),"1") ||
        access("/run/.containerenv",F_OK) != 0) return 2;
    const char *runtime=getenv("PIPEWIRE_RUNTIME_DIR");
    const char *remote=getenv("PIPEWIRE_REMOTE");
    if (!runtime || strncmp(runtime,"/tmp/edge-pull-",15) ||
        !remote || strcmp(remote,"pipewire-0")) return 2;
    char *end; long seconds = strtol(argv[1],&end,10);
    if (*end || seconds < 1 || seconds > 120 || !*argv[3] || !*argv[4] ||
        strlen(argv[3]) > 128 || strlen(argv[4]) > 128 || !strcmp(argv[3],argv[4])) return 2;
    struct state *s = calloc(1,sizeof(*s));
    if (!s) return 1;
    s->in.s=s; s->in.capture=1; s->out.s=s;
    s->capture_group=argv[3]; s->playback_group=argv[4];
    pw_init(NULL,NULL);
    s->loop = pw_main_loop_new(NULL);
    if (!s->loop) return 1;
    s->context = pw_context_new(pw_main_loop_get_loop(s->loop),NULL,0);
    s->core = s->context ? pw_context_connect(s->context,NULL,0) : NULL;
    if (!s->core) return 1;
    pw_loop_add_signal(pw_main_loop_get_loop(s->loop),SIGUSR1,arm,s);
    pw_loop_add_signal(pw_main_loop_get_loop(s->loop),SIGTERM,quit,s);
    pw_loop_add_signal(pw_main_loop_get_loop(s->loop),SIGINT,quit,s);
    s->timer = pw_loop_add_timer(pw_main_loop_get_loop(s->loop),tick,s);
    if (!s->timer || connect_stream(s,&s->in) < 0 || connect_stream(s,&s->out) < 0) return 1;
    uint64_t start=now_ns();
    if (!start) return 1;
    s->end_ns=start+(uint64_t)seconds*1000000000u;
    struct timespec first={0,20000000}, interval={0,20000000};
    if (pw_loop_update_timer(pw_main_loop_get_loop(s->loop),s->timer,&first,&interval,false) < 0) return 1;
    int loop_result=pw_main_loop_run(s->loop);
    int input_close=pw_stream_disconnect(s->in.stream);
    int output_close=pw_stream_disconnect(s->out.stream);
    pw_stream_destroy(s->in.stream); pw_stream_destroy(s->out.stream);
    pw_core_disconnect(s->core); pw_context_destroy(s->context); pw_main_loop_destroy(s->loop); pw_deinit();
    int fd=open(argv[2],O_WRONLY|O_CREAT|O_EXCL|O_CLOEXEC|O_NOFOLLOW,0600);
    if (fd < 0) return 1;
    FILE *f=fdopen(fd,"w");
    if (!f) { close(fd); return 1; }
    fprintf(f,"side,index,begin_ns,end_ns,ordinal,captured_ns,depth_blocks,result,queue_status\n");
    rows(f,"capture",&s->in); rows(f,"playback",&s->out);
    fprintf(f,"# fault=%d written=%" PRIu64 " read=%" PRIu64 " stopped=%d loop=%d input_close=%d output_close=%d\n",
            atomic_load(&s->fifo.fault),atomic_load(&s->fifo.written),atomic_load(&s->fifo.read),
            s->stopped,loop_result,input_close,output_close);
    int bad=fclose(f) || atomic_load(&s->fifo.fault) || loop_result<0 || input_close<0 || output_close<0 ||
            !s->completed || !s->out.started || !atomic_load(&s->fifo.read) || !s->in.count || !s->out.count;
    memset(&s->fifo.blocks,0,sizeof(s->fifo.blocks));
    free(s);
    return bad ? 1 : 0;
}
