#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include "splice.h"
int main(void) {
    float original[1024], block[1024], old[2] = {-0.7f, 0.6f};
    for (size_t i=0;i<512;i++) { original[2*i]=0.8f;original[2*i+1]=-0.9f; }
    memcpy(block,original,sizeof(block)); edge_splice(block,512,old,96);
    assert(block[0]==old[0] && block[1]==old[1]);
    assert(block[190]==original[190] && block[191]==original[191]);
    for (size_t i=96;i<512;i++) { assert(block[2*i]==original[2*i]); assert(block[2*i+1]==original[2*i+1]); }
    for (size_t i=0;i<96;i++) { assert(block[2*i]>=old[0] && block[2*i]<=original[0]); assert(block[2*i+1]<=old[1] && block[2*i+1]>=original[1]); }
    /* A real transient is intentionally altered: no claim of transparent recovery. */
    float attack[1024]={0}, quiet[2]={0,0}; attack[0]=1.0f; attack[1]=-1.0f;
    edge_splice(attack,512,quiet,96); assert(attack[0]==0 && attack[1]==0);
    /* Invalid lengths do not change the buffer; one stereo channel is not the other. */
    memcpy(block,original,sizeof(block));edge_splice(block,512,old,513);assert(memcmp(block,original,sizeof(block))==0);
    edge_splice(block,512,old,1);assert(memcmp(block,original,sizeof(block))==0);
    edge_splice(NULL,512,old,96);edge_splice(block,512,NULL,96);
    puts("PASS generated stereo splice boundaries and invalid lengths");
}
