"""Build a closed, source-pinned candidate for a same-sink transmit pause."""

import argparse
import hashlib
from pathlib import Path


SOURCE_SHA256 = '239e74712d2a2d9e1efcb2c4c757acc2a31f77f4588a63fe16effee71f05cef1'


def change(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Expected one source anchor: {old}')
    return source.replace(old, new)


READ_COMMAND = r"""
/* Main-loop only. A command present when the sender starts is consumed. */
static void read_reprime_command(struct data *d, int current_fe, bool initial) {
    if (!d->reprime_path) return;
    int fd = open(d->reprime_path, O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOFOLLOW);
    if (fd < 0) return;
    struct stat info;
    char text[32];
    ssize_t length = -1;
    if (!fstat(fd, &info) && S_ISREG(info.st_mode) && info.st_uid == geteuid()
            && !(info.st_mode & 0077))
        length = read(fd, text, sizeof(text));
    close(fd);
    if (length < 4 || length >= sizeof(text) || text[length - 1] != '\n'
            || text[0] < '1' || text[0] > '9') return;
    text[length] = '\0';
    uint64_t nonce;
    unsigned fe;
    char extra;
    if (sscanf(text, "%19" SCNu64 " %3u %c", &nonce, &fe, &extra) != 2 || fe > 255)
        return;
    if (initial) {
        d->reprime_nonce = nonce;
    } else if (current_fe == (int)fe && nonce > d->reprime_nonce) {
        d->reprime_nonce = nonce;
        atomic_fetch_add_explicit(&d->reprime_requested, 1, memory_order_release);
    }
}
"""


WORKER_TICK = """
/* Only the writer changes the read index, encoder and fade state. */
static bool reprime_worker_tick(struct data *d, unsigned *generation, uint64_t *deadline) {
    unsigned requested = atomic_load_explicit(&d->reprime_requested, memory_order_acquire);
    if (requested != *generation) {
        uint64_t now = packet_clock_us();
        if (!now) goto failure;
        *generation = requested;
        *deadline = now + 60000;
        atomic_store_explicit(&d->reprime_started, requested, memory_order_release);
    }
    if (!*deadline) return false;
    unsigned head = atomic_load_explicit(&d->queue_head, memory_order_acquire);
    atomic_store_explicit(&d->queue_tail, head, memory_order_release);
    if (packet_clock_us() < *deadline) return true;
    switch_encoder(d);
    if (opus_encoder_ctl(d->enc, OPUS_RESET_STATE) != OPUS_OK) goto failure;
    d->fade_pos = 0;
    *deadline = 0;
    atomic_store_explicit(&d->reprime_resumed, *generation, memory_order_release);
    return false;
failure:
    atomic_store_explicit(&d->research_failed, 1, memory_order_release);
    close_output_gate(d);
    return true;
}
"""


def generate(source):
    main_signature = 'int main(int argc, char **argv) {'
    source = change(source, main_signature, main_signature + '''
    return 79; // Offline fixture: do not open a device or real graph.''')
    source = change(source, '    pthread_t worker;', '''    pthread_t worker;
    const char *reprime_path;
    uint64_t reprime_nonce;
    _Atomic unsigned reprime_requested, reprime_started, reprime_resumed;
    unsigned producer_generation;
    unsigned slot_generation[8];''')
    timer = 'static void reload_control_slot(void *data, uint64_t expirations) {'
    source = change(source, timer, READ_COMMAND + timer)
    slot_log = '        fprintf(stderr, "FE%d selected for upcoming audio reports\\n", value);'
    source = change(source, slot_log, slot_log + '\n    read_reprime_command(d, value, false);')
    source = change(source, '    char json[512], pending[PATH_MAX];', '    char json[768], pending[PATH_MAX];')
    source = change(source, r''',\"block_observed\":%u}\n",''', r''',\"block_observed\":%u"
        ",\"reprime_available\":%u,\"reprime_requested\":%u,\"reprime_started\":%u,\"reprime_resumed\":%u}\n",''')
    source = change(source, '        atomic_load_explicit(&d->block_observed, memory_order_relaxed));', '''
        atomic_load_explicit(&d->block_observed, memory_order_relaxed),
        (unsigned)(d->reprime_path != NULL),
        atomic_load_explicit(&d->reprime_requested, memory_order_acquire),
        atomic_load_explicit(&d->reprime_started, memory_order_acquire),
        atomic_load_explicit(&d->reprime_resumed, memory_order_acquire));'''.lstrip('\n'))
    source = change(source, 'static int worker_push(struct data *d, const float *block) {',
                    'static int worker_push(struct data *d, const float *block, unsigned generation) {')
    push = '    memcpy(d->worker_slots[h % 8], block, sizeof(d->worker_slots[0]));'
    source = change(source, push, push + '\n    d->slot_generation[h % 8] = generation;')
    worker = 'static void *worker_main(void *opaque) {'
    source = change(source, worker, WORKER_TICK + worker)
    sleep = '    struct timespec nap = {.tv_sec=0, .tv_nsec=1000000};'
    source = change(source, sleep, sleep + '\n    unsigned generation = 0;\n    uint64_t reprime_deadline = 0;')
    dequeue = '        unsigned t = atomic_load_explicit(&d->queue_tail, memory_order_relaxed);'
    source = change(source, dequeue, '''        if (reprime_worker_tick(d, &generation, &reprime_deadline)) {
            nanosleep(&nap, NULL);
            continue;
        }
''' + dequeue)
    slot_read = '        memcpy(block, d->worker_slots[t % 8], sizeof(block));'
    source = change(source, slot_read, '''        if (d->slot_generation[t % 8] != generation) {
            atomic_store_explicit(&d->queue_tail, t + 1, memory_order_release);
            continue;
        }
''' + slot_read)
    observed = '    if (n_frames) atomic_store_explicit(&d->block_observed, n_frames, memory_order_relaxed);'
    source = change(source, observed, observed + '''
#ifdef RESEARCH_WORKER
    unsigned generation = atomic_load_explicit(&d->reprime_requested, memory_order_acquire);
    if (generation != d->producer_generation) {
        d->producer_generation = generation;
        d->acc_frames = 0;
    }
    if (generation != atomic_load_explicit(&d->reprime_resumed, memory_order_acquire)) goto out;
#endif''')
    push_call = '            if (worker_push(d, d->acc)) {'
    source = change(source, push_call, '''            if (generation != atomic_load_explicit(&d->reprime_requested, memory_order_acquire)) {
                d->acc_frames = 0;
                goto out;
            }
            if (worker_push(d, d->acc, generation)) {
                if (generation != atomic_load_explicit(&d->reprime_requested, memory_order_acquire)) {
                    d->acc_frames = 0;
                    goto out;
                }''')
    init = '    atomic_init(&d.queue_head, 0);'
    source = change(source, init, '''    atomic_init(&d.reprime_requested, 0);
    atomic_init(&d.reprime_started, 0);
    atomic_init(&d.reprime_resumed, 0);
    if (!atomic_is_lock_free(&d.reprime_requested) || !atomic_is_lock_free(&d.reprime_started)
            || !atomic_is_lock_free(&d.reprime_resumed)) return 1;
''' + init)
    preset_path = '    d.preset_path = getenv("EDGE_RESEARCH_PRESET_FILE");'
    return change(source, preset_path, preset_path + '''
    d.reprime_path = getenv("EDGE_AUDIO_REPRIME_FILE");
    if (d.reprime_path && !*d.reprime_path) d.reprime_path = NULL;
    read_reprime_command(&d, 0, true);''')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    original = args.source.read_bytes()
    if hashlib.sha256(original).hexdigest() != SOURCE_SHA256:
        raise ValueError('Installed source differs from the reviewed pin.')
    args.destination.write_text(generate(original.decode()))


if __name__ == '__main__':
    main()
