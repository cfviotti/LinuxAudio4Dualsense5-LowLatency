// Offline libopus configuration control; no device or audio graph access.
#include <opus/opus.h>
#include <iostream>

static int lookahead(int app) {
  int err = OPUS_OK;
  OpusEncoder *enc = opus_encoder_create(48000, 2, app, &err);
  if (!enc || err != OPUS_OK) return -1;
  int delay = -1;
  if (opus_encoder_ctl(enc, OPUS_SET_VBR(0)) != OPUS_OK ||
      opus_encoder_ctl(enc, OPUS_SET_COMPLEXITY(0)) != OPUS_OK ||
      opus_encoder_ctl(enc, OPUS_SET_EXPERT_FRAME_DURATION(OPUS_FRAMESIZE_10_MS)) != OPUS_OK ||
      opus_encoder_ctl(enc, OPUS_SET_BITRATE(160000)) != OPUS_OK ||
      opus_encoder_ctl(enc, OPUS_GET_LOOKAHEAD(&delay)) != OPUS_OK) delay = -1;
  opus_encoder_destroy(enc);
  return delay;
}

int main() {
  const int audio = lookahead(OPUS_APPLICATION_AUDIO);
  const int low = lookahead(OPUS_APPLICATION_RESTRICTED_LOWDELAY);
  std::cout << "{\"audio_samples\":" << audio << ",\"lowdelay_samples\":" << low << "}\n";
  return audio >= 0 && low >= 0 && low < audio ? 0 : 1;
}
