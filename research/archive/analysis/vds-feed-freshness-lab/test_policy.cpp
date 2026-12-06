#include "feed_freshness.hh"
#include <cassert>
#include <chrono>
#include <cstring>
#include <iostream>
#include <stdexcept>

using namespace std::chrono_literals;

int main() {
  using edge_feed::Clock;
  const auto origin = Clock::time_point{} + 1s;
  assert(!edge_feed::flag(nullptr));
  assert(!edge_feed::flag("0"));
  assert(edge_feed::flag("1"));
  try { (void)edge_feed::flag("yes"); assert(false); }
  catch (const std::runtime_error&) {}

  int fds[2]{};
  assert(::pipe(fds) == 0);
  char stale[4096]{};
  std::memset(stale, 0x11, sizeof(stale));
  assert(::write(fds[1], stale, sizeof(stale)) == sizeof(stale));
  auto drained = edge_feed::drain_pre_ready(fds[0]);
  assert(drained.bytes == sizeof(stale));
  assert(drained.residual_bytes == 0);
  assert(drained.pipe_capacity >= 4096);
  char active[2048]{};
  std::memset(active, 0x22, sizeof(active));
  assert(::write(fds[1], active, sizeof(active)) == sizeof(active));
  char observed[2048]{};
  assert(::read(fds[0], observed, sizeof(observed)) == sizeof(observed));
  assert(std::memcmp(observed, active, sizeof(active)) == 0);
  ::close(fds[0]); ::close(fds[1]);

  const auto period = 10667us;
  auto previous = origin;
  std::size_t corrected = 0;
  for (int i = 0; i < 1000; ++i) {
    auto accepted = previous + 100us;
    auto choice = edge_feed::next_deadline(previous, accepted, true, true);
    assert(choice.next - accepted >= 10000us);
    assert(choice.next - accepted <= period);
    assert(choice.next == previous + period);
    corrected += choice.compensated;
    previous = choice.next;
  }
  assert(corrected == 1000);
  assert(previous == origin + 1000 * period);
  auto baseline = edge_feed::next_deadline(origin, origin + 100us, true, false);
  assert(baseline.next == origin + 100us + period);
  auto blocked = edge_feed::next_deadline(origin, origin + 100us, false, true);
  assert(blocked.next == origin + 2100us);
  auto late = edge_feed::next_deadline(origin, origin + 60ms, true, true);
  assert(late.reanchored && late.next == origin + 60ms + period);
  std::cout << "FAKE_FEED_POLICY_PASS drained=4096 phase_corrections=1000\n";
}
