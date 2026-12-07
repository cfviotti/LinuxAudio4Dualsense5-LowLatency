#include "fifo.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>

int main(void)
{
    struct fifo *f = calloc(1, sizeof(*f));
    assert(f);
    float in[SAMPLES], out[SAMPLES];
    uint64_t depth, ordinal, captured;
    int started = 0;
    assert(pop(f,out,&started,&ordinal,&captured,&depth) == 1 && !started);
    for (unsigned i = 0; i < PREFILL; i++) {
        for (unsigned j = 0; j < SAMPLES; j++) in[j] = (float)(i * SAMPLES + j);
        assert(push(f,in,100+i,&depth) == 0);
    }
    for (unsigned i = 0; i < PREFILL; i++) {
        assert(pop(f,out,&started,&ordinal,&captured,&depth) == 0);
        assert(ordinal == i && captured == 100+i);
        for (unsigned j = 0; j < SAMPLES; j++) assert(out[j] == (float)(i*SAMPLES+j));
    }
    assert(pop(f,out,&started,&ordinal,&captured,&depth) == -1);
    assert(atomic_load(&f->fault) == UNDERRUN);
    assert(push(f,in,1,&depth) == -1);
    free(f);
    f = calloc(1,sizeof(*f)); assert(f);
    for (unsigned i = 0; i < CAPACITY; i++) assert(push(f,in,1,&depth) == 0);
    assert(push(f,in,1,&depth) == -1 && atomic_load(&f->fault) == OVERRUN);
    free(f);
    f = calloc(1,sizeof(*f)); assert(f); started = 0;
    for (unsigned i = 0; i < PREFILL; i++) assert(push(f,in,1,&depth) == 0);
    f->blocks[0].ordinal = 1;
    assert(pop(f,out,&started,&ordinal,&captured,&depth) == -1);
    assert(atomic_load(&f->fault) == SEQUENCE);
    free(f);
    puts("PASS FIFO prefill, exact data, fail-latched underflow/overflow/sequence");
}
