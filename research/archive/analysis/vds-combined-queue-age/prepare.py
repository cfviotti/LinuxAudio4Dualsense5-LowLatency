#!/usr/bin/env python3
"""Prepare an uninstalled metadata-only vDS queue timing candidate."""
import hashlib
import sys
from pathlib import Path

raw = Path(sys.argv[1]).read_bytes()
if hashlib.sha256(raw).hexdigest() != 'f2bb54ca264c5ccc2be9d52752c5537e11d67532fbf5f211ef34661dc025fdc0':
    raise SystemExit('unexpected combined baseline vdsd.cc; no candidate generated')
s = raw.decode()

def replace_once(old, new):
    global s
    if s.count(old) != 1:
        raise SystemExit('expected source boundary is absent or ambiguous')
    s = s.replace(old, new, 1)

replace_once('struct VirtualPort {', '''// Metadata only; enabled explicitly and never includes PCM or device identity.
bool queue_timing_enabled() {
  static const bool enabled = [] {
    const char *value = std::getenv("VDS_EDGE_QUEUE_TIMING");
    return value && std::strcmp(value, "1") == 0;
  }();
  return enabled;
}

struct TimedAudioChunk {
  vds::AudioChunk value;
  Clock::time_point enqueued{};
  TimedAudioChunk(const vds::AudioChunk &chunk)
      : value(chunk), enqueued(queue_timing_enabled() ? Clock::now() : Clock::time_point{}) {}
};

struct QueueTiming {
  std::uint64_t sends = 0, total_age_us = 0, max_age_us = 0;
  std::uint64_t gaps = 0, max_gap_us = 0;
  Clock::time_point previous_send{};
};

struct VirtualPort {''')
replace_once('  std::deque<vds::AudioChunk> pending_audio_chunks;',
             '  std::deque<TimedAudioChunk> pending_audio_chunks;\n  QueueTiming queue_timing;')
if s.count('port.pending_audio_chunks.clear();') != 4:
    raise SystemExit('unexpected queue reset sites')
s = s.replace('port.pending_audio_chunks.clear();',
              'port.pending_audio_chunks.clear(); port.queue_timing = {};')
replace_once('  const auto &chunk = port.pending_audio_chunks.front();\n  const auto packet =',
             '  const auto &timed_chunk = port.pending_audio_chunks.front();\n  const auto &chunk = timed_chunk.value;\n  const auto packet =')
replace_once('  const auto send_duration = send_completed - send_start;\n  port.pending_audio_chunks.pop_front();', '''  const auto accepted = send_completed;
  const auto send_duration = send_completed - send_start;
  if (queue_timing_enabled() && timed_chunk.enqueued != Clock::time_point{}) {
    auto &stats = port.queue_timing;
    const auto age_us = duration_us(accepted - timed_chunk.enqueued);
    ++stats.sends;
    stats.total_age_us += age_us;
    stats.max_age_us = std::max(stats.max_age_us, age_us);
    if (stats.previous_send != Clock::time_point{}) {
      ++stats.gaps;
      stats.max_gap_us = std::max(stats.max_gap_us, duration_us(accepted - stats.previous_send));
    }
    stats.previous_send = accepted;
    if (stats.sends == 1 || stats.sends % 250 == 0) {
      logger.log(vds::LogScope::Output, vds::LogLevel::Info,
          "queue timing samples=" + std::to_string(stats.sends) +
          " mean_enqueue_to_accept_us=" + std::to_string(stats.total_age_us / stats.sends) +
          " max_enqueue_to_accept_us=" + std::to_string(stats.max_age_us) +
          " max_accepted_gap_us=" + std::to_string(stats.max_gap_us));
    }
  }
  port.pending_audio_chunks.pop_front();''')
Path(sys.argv[2]).write_text(s)
