/* Device-free generated 10 ms microphone packet for the private PipeWire test. */
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <opus/opus.h>
#include <zlib.h>

int main(void) {
    int err;
    OpusEncoder *enc = opus_encoder_create(48000, 2, OPUS_APPLICATION_RESTRICTED_LOWDELAY, &err);
    assert(enc && err == OPUS_OK);
    assert(opus_encoder_ctl(enc, OPUS_SET_VBR(0)) == OPUS_OK);
    assert(opus_encoder_ctl(enc, OPUS_SET_BITRATE(56800)) == OPUS_OK);
    assert(opus_encoder_ctl(enc, OPUS_SET_BANDWIDTH(OPUS_BANDWIDTH_SUPERWIDEBAND)) == OPUS_OK);
    assert(opus_encoder_ctl(enc, OPUS_SET_FORCE_CHANNELS(2)) == OPUS_OK);
    float pcm[960];
    for (int i = 0; i < 480; ++i)
        pcm[2*i] = pcm[2*i+1] = 0.4 * sin(i * 2 * 3.141592653589793 * 1000 / 48000);
    for (unsigned n = 0; n < 100; ++n) {
        uint8_t report[78] = {0x31, (uint8_t)((n << 4) | 2), 0};
        assert(opus_encode_float(enc, pcm, 480, report + 3, 71) == 71 && report[3] == 0xd4);
        uint8_t prefix = 0xa1;
        uint32_t crc = crc32(crc32(0, &prefix, 1), report, 74);
        for (unsigned i = 0; i < 4; ++i) report[74+i] = (uint8_t)(crc >> (8*i));
        assert(fwrite(report, 1, 78, stdout) == 78);
    }
    opus_encoder_destroy(enc);
}
