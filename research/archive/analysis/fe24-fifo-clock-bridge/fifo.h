#ifndef EDGE_FIFO_H
#define EDGE_FIFO_H
#include <stdatomic.h>
#include <stdint.h>
#include <string.h>

#define FRAMES 512u
#define CHANNELS 2u
#define CAPACITY 8u
#define PREFILL 4u
#define SAMPLES (FRAMES * CHANNELS)

enum fault { OK, OVERRUN, UNDERRUN, SEQUENCE, BAD_BUFFER, CLOCK_ERROR, LOG_OVERFLOW, QUEUE_ERROR };
struct block { float samples[SAMPLES]; uint64_t ordinal, captured_ns; };
struct fifo {
    struct block blocks[CAPACITY];
    _Atomic uint64_t written, read;
    _Atomic int fault;
};
static inline void fail(struct fifo *f, enum fault fault)
{
    int expected = OK;
    atomic_compare_exchange_strong_explicit(&f->fault, &expected, fault,
                                            memory_order_release, memory_order_relaxed);
}
static inline int push(struct fifo *f, const float *data, uint64_t timestamp, uint64_t *depth)
{
    if (atomic_load_explicit(&f->fault, memory_order_acquire)) return -1;
    uint64_t w = atomic_load_explicit(&f->written, memory_order_relaxed);
    uint64_t r = atomic_load_explicit(&f->read, memory_order_acquire);
    if (w < r || w - r >= CAPACITY) { fail(f, OVERRUN); return -1; }
    struct block *b = &f->blocks[w % CAPACITY];
    memcpy(b->samples, data, sizeof(b->samples));
    b->ordinal = w;
    b->captured_ns = timestamp;
    atomic_store_explicit(&f->written, w + 1, memory_order_release);
    *depth = w + 1 - r;
    return 0;
}
/* Return 1 for explicit prefill; 0 for a block; -1 on fault. */
static inline int pop(struct fifo *f, float *data, int *started, uint64_t *ordinal,
                      uint64_t *captured_ns, uint64_t *depth)
{
    if (atomic_load_explicit(&f->fault, memory_order_acquire)) return -1;
    uint64_t r = atomic_load_explicit(&f->read, memory_order_relaxed);
    uint64_t w = atomic_load_explicit(&f->written, memory_order_acquire);
    if (w < r || w - r > CAPACITY) { fail(f, SEQUENCE); return -1; }
    if (!*started && w - r < PREFILL) { *depth = w-r; return 1; }
    *started = 1;
    if (w == r) { fail(f, UNDERRUN); return -1; }
    struct block *b = &f->blocks[r % CAPACITY];
    if (b->ordinal != r) { fail(f, SEQUENCE); return -1; }
    memcpy(data, b->samples, sizeof(b->samples));
    *ordinal = b->ordinal;
    *captured_ns = b->captured_ns;
    atomic_store_explicit(&f->read, r + 1, memory_order_release);
    *depth = w-r-1;
    return 0;
}
#endif
