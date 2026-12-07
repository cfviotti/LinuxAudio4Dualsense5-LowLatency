#include "fifo.h"
#include <assert.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#define N 12000u
struct test { struct fifo fifo; };
static void *producer(void *arg)
{
    struct test *t = arg;
    float data[SAMPLES];
    for (unsigned i=0; i<N; i++) {
        while (atomic_load_explicit(&t->fifo.written,memory_order_relaxed) -
               atomic_load_explicit(&t->fifo.read,memory_order_acquire) >= CAPACITY-1) sched_yield();
        for (unsigned j=0; j<SAMPLES; j++) data[j]=(float)(i+(j%8));
        uint64_t depth;
        assert(push(&t->fifo,data,i+1,&depth)==0);
    }
    return NULL;
}
static void *consumer(void *arg)
{
    struct test *t = arg;
    float data[SAMPLES];
    int started=0;
    for (unsigned i=0; i<N; i++) {
        while (atomic_load_explicit(&t->fifo.written,memory_order_acquire) -
               atomic_load_explicit(&t->fifo.read,memory_order_relaxed) < (started?1:PREFILL)) sched_yield();
        uint64_t depth, ordinal, captured;
        assert(pop(&t->fifo,data,&started,&ordinal,&captured,&depth)==0);
        assert(ordinal==i && captured==i+1);
        for (unsigned j=0; j<SAMPLES; j++) assert(data[j]==(float)(i+(j%8)));
    }
    return NULL;
}
int main(void)
{
    struct test *t=calloc(1,sizeof(*t)); assert(t);
    pthread_t p,c;
    assert(!pthread_create(&p,NULL,producer,t));
    assert(!pthread_create(&c,NULL,consumer,t));
    assert(!pthread_join(p,NULL)); assert(!pthread_join(c,NULL));
    assert(!atomic_load(&t->fifo.fault));
    assert(atomic_load(&t->fifo.written)==N && atomic_load(&t->fifo.read)==N);
    free(t);
    puts("PASS 12000 concurrent ordered complete blocks");
}
