#pragma once

#include <algorithm>
#include <array>
#include <cerrno>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <fcntl.h>
#include <poll.h>
#include <stdexcept>
#include <sys/ioctl.h>
#include <unistd.h>

// Research-only, explicit opt-in policy for a pw-record PCM pipe.
// It cannot timestamp PipeWire source production or controller consumption.
namespace edge_feed {
using Clock = std::chrono::steady_clock;
using Time = Clock::time_point;
constexpr std::size_t kMaxStartupDrain = 256 * 1024;

inline bool flag(const char *value) {
  if (!value || !*value || std::strcmp(value, "0") == 0) return false;
  if (std::strcmp(value, "1") == 0) return true;
  throw std::runtime_error("unsupported feed experiment flag");
}

struct StartupDrain {
  std::size_t bytes = 0;
  int pipe_capacity = 0;
  int residual_bytes = 0;
};

// Call only before announcing READY, while the coordinator promises no
// stimulus. Drain all currently queued complete stereo frames. A bounded
// query/read loop catches bytes arriving while the first batch is removed.
// A partial frame, excessive backlog, failed query or deadline is an error;
// the caller must abort rather than transmit a partial old/new block.
inline StartupDrain drain_pre_ready(int fd) {
  StartupDrain result;
  result.pipe_capacity = ::fcntl(fd, F_GETPIPE_SZ);
  if (result.pipe_capacity <= 0 ||
      static_cast<std::size_t>(result.pipe_capacity) > kMaxStartupDrain)
    throw std::runtime_error("unbounded PCM pipe capacity");
  std::array<char, 2048> scratch{};
  const auto deadline = Clock::now() + std::chrono::milliseconds(100);
  for (;;) {
    int queued = -1;
    if (::ioctl(fd, FIONREAD, &queued) < 0 || queued < 0 || queued % 4 != 0)
      throw std::runtime_error("PCM pipe occupancy invalid");
    if (queued == 0) {
      result.residual_bytes = 0;
      return result;
    }
    if (Clock::now() >= deadline ||
        result.bytes + static_cast<std::size_t>(queued) > kMaxStartupDrain)
      throw std::runtime_error("pre-ready PCM drain did not converge");
    std::size_t remaining = static_cast<std::size_t>(queued);
    while (remaining) {
      const auto amount = std::min(remaining, scratch.size());
      pollfd p{fd, POLLIN, 0};
      const auto ready = ::poll(&p, 1, 5);
      if (ready < 0 && errno == EINTR) continue;
      if (ready <= 0 || !(p.revents & POLLIN))
        throw std::runtime_error("pre-ready PCM pipe stopped");
      const auto got = ::read(fd, scratch.data(), amount);
      if (got < 0 && errno == EINTR) continue;
      if (got <= 0) throw std::runtime_error("pre-ready PCM read failed");
      remaining -= static_cast<std::size_t>(got);
      result.bytes += static_cast<std::size_t>(got);
      if (Clock::now() >= deadline && remaining)
        throw std::runtime_error("pre-ready PCM drain timed out");
    }
  }
}

struct PaceDecision {
  Time next;
  bool compensated = false;
  bool reanchored = false;
};

// Preserve baseline timing when disabled. The opt-in phase policy compensates
// only small local overhead, never plans <10 ms after a successful write and
// never bursts after a >one-period stall. Blocked writes retain 2 ms retry.
inline PaceDecision next_deadline(Time prior, Time written_at,
                                  bool success, bool phase_enabled) {
  using namespace std::chrono;
  constexpr auto period = microseconds(10667);
  constexpr auto retry = microseconds(2000);
  constexpr auto minimum_gap = microseconds(10000);
  if (!success) return {written_at + retry, false, false};
  if (!phase_enabled || prior == Time{})
    return {written_at + period, false, false};
  if (written_at < prior || written_at - prior > period)
    return {written_at + period, false, true};
  const auto target = std::max(prior + period, written_at + minimum_gap);
  return {target, target < written_at + period, false};
}
}  // namespace edge_feed
