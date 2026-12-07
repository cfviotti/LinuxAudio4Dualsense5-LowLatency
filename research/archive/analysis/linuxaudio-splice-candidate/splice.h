/* Experimental, opt-in source-side de-click; use only on generated data. */
#ifndef EDGE_SPLICE_H
#define EDGE_SPLICE_H
#include <stddef.h>
/* Hold the previous stereo endpoint then fade toward new PCM, without
 * lookahead. A convex blend avoids exceeding either finite input endpoint.
 * This changes audio after a gap and is not transparent to transients. */
static void edge_splice(float *interleaved, size_t frames, const float previous[2], size_t ramp) {
    if (!interleaved || !previous || ramp < 2 || ramp > frames) return;
    for (size_t i = 0; i < ramp; ++i) {
        float a = (float)i / (float)(ramp - 1);
        for (size_t c = 0; c < 2; ++c)
            interleaved[2*i+c] = previous[c] * (1.0f - a) + interleaved[2*i+c] * a;
    }
}
#endif
