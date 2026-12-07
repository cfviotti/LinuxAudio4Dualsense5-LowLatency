#define main vdsd_unused_main
#include VDSD_SOURCE
#undef main
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <deque>

static std::deque<bool> sends;
extern "C" ssize_t __real_send(int, const void *, size_t, int);
extern "C" ssize_t __wrap_send(int fd, const void *data, size_t n, int flags) {
  assert(!sends.empty());
  const bool allowed = sends.front(); sends.pop_front();
  if (!allowed) { errno = EAGAIN; return -1; }
  return __real_send(fd, data, n, flags);
}

int main(int argc, char **argv) {
  assert(argc == 3);
  const bool enabled = std::strcmp(argv[1], "on") == 0;
  assert(enabled || std::strcmp(argv[1], "off") == 0);
  assert(::setenv("VDS_EDGE_QUEUE_TIMING", enabled ? "1" : "0", 1) == 0);
  std::FILE *output = std::fopen(argv[2], "wb"); assert(output);
  int sock[2]; assert(::socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_NONBLOCK, 0, sock) == 0);
  vds::Logger log("/work/fixture.log");
  VirtualPort p; p.path = "synthetic";
  vds::BtL2capBackend backend("synthetic", vds::UniqueFd{}, vds::UniqueFd(sock[0]));
  // Each item owns its own age, so discards cannot shift metadata onto a newer item.
  for (int i=0; i<5; ++i) p.pending_audio_chunks.emplace_back(vds::AudioChunk{});
  p.pending_audio_chunks.front().enqueued = Clock::now() - std::chrono::seconds(5);
  p.pending_audio_chunks[1].enqueued = Clock::now() - std::chrono::milliseconds(12);
  sends.push_back(true);
  assert(flush_pending_audio_chunk(p, backend, 0, log));
  assert(p.pending_audio_chunks.size() == 3); // oldest trimmed at four-item freshness limit
  if (enabled) {
    assert(p.queue_timing.sends == 1 && p.queue_timing.max_age_us >= 12000);
    assert(p.queue_timing.max_age_us < 3000000); // sent item, not discarded item's timestamp
  } else assert(p.queue_timing.sends == 0);
  assert(p.trace_state.stale_audio_haptics_count == 1);
  std::array<std::uint8_t, 1024> buffer{};
  auto size = ::recv(sock[1], buffer.data(), buffer.size(), MSG_DONTWAIT);
  assert(size > 0); assert(std::fwrite(buffer.data(), 1, size, output) == static_cast<std::size_t>(size));
  p.next_haptics_send_time = {};
  sends.push_back(false);
  assert(!flush_pending_audio_chunk(p, backend, 0, log));
  assert(p.queue_timing.sends == (enabled ? 1u : 0u)); // rejected write is not a host acceptance
  assert(p.trace_state.blocked_audio_haptics_count == 1);
  p.next_haptics_send_time = {};
  sends.push_back(true);
  assert(flush_pending_audio_chunk(p, backend, 0, log));
  assert(p.queue_timing.sends == (enabled ? 2u : 0u));
  assert(p.queue_timing.gaps == (enabled ? 1u : 0u));
  size = ::recv(sock[1], buffer.data(), buffer.size(), MSG_DONTWAIT);
  assert(size > 0); assert(std::fwrite(buffer.data(), 1, size, output) == static_cast<std::size_t>(size));
  reset_virtual_port(p);
  assert(p.pending_audio_chunks.empty());
  assert(p.queue_timing.sends == 0 && p.queue_timing.previous_send == Clock::time_point{});
  // Exercise the real audio handler, rather than only a manually populated queue.
  std::vector<std::uint8_t> pcm(vds::kPcmWindowFrames * VDS_AUDIO_CHANNELS * 2);
  vds_frame_header header{}; header.type = VDS_FRAME_USB_AUDIO_OUT; header.length = pcm.size();
  handle_frame(header, pcm, &backend, 0, p, log);
  assert(p.pending_audio_chunks.size() == 1);
  assert((p.pending_audio_chunks.front().enqueued != Clock::time_point{}) == enabled);
  p.pending_audio_chunks.clear(); p.queue_timing = {};
  // The independent generated speaker-waveout enqueue path must use the same metadata.
  p.speaker_waveout_active = true;
  enqueue_speaker_waveout_chunk(p, 0, log);
  assert(p.pending_audio_chunks.size() == 1);
  assert((p.pending_audio_chunks.front().enqueued != Clock::time_point{}) == enabled);
  reset_virtual_port(p);
  assert(std::fclose(output) == 0);
  ::close(sock[1]);
  std::puts("PASS: queue ownership, trim, accepted-age, rejected-write and reset controls");
}
