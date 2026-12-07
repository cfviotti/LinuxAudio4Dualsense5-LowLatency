// SPDX-License-Identifier: MIT
// Bounded, payload-free per-socket timestamp correlation experiment.
#pragma once

#include <cstdint>
#include <map>
#include <optional>
#include <stdexcept>

namespace edge_timestamp {

enum class Kind { Audio, Control, Other };
enum class Stage { Driver, Completion };
enum class Update { Pending, Complete, Unknown, Duplicate, InvalidTime };

struct Measurement {
  std::uint32_t id;
  Kind kind;
  std::int64_t write_started_realtime_ns;
  std::uint64_t write_started_monotonic_ns;
  std::int64_t driver_realtime_ns;
  std::int64_t completion_realtime_ns;
};

struct Entry {
  Kind kind;
  std::int64_t write_started_realtime_ns;
  std::uint64_t added_monotonic_ns;
  std::optional<std::int64_t> driver_realtime_ns;
  std::optional<std::int64_t> completion_realtime_ns;
};

// Single-owner: register EVERY successful timestamp-enabled socket write in
// call order, including control packets; never register failed sends. Enable
// timestamps before any write and make a new tracker on each socket session.
// A pair describes the kernel's timestamped fragment; for fragmented L2CAP
// datagrams it does not prove completion of the entire report or playback.
class Tracker {
 public:
  explicit Tracker(std::size_t capacity, std::uint32_t next_id = 0)
      : capacity_(capacity), next_id_(next_id) {
    if (!capacity)
      throw std::invalid_argument("zero tracker capacity");
  }

  // On overflow or ID collision, skip tracking but still advance the ID to
  // mirror the kernel's successful per-socket write counter. Missing IDs must
  // never be interpreted as evidence that the controller is idle.
  std::optional<std::uint32_t> on_write_success(Kind kind, std::int64_t realtime_ns,
                                                 std::uint64_t monotonic_ns) {
    const auto id = next_id_++;
    if (pending_.size() >= capacity_ || pending_.contains(id)) {
      ++untracked_;
      return std::nullopt;
    }
    pending_.emplace(id, Entry{kind, realtime_ns, monotonic_ns, {}, {}});
    return id;
  }

  Update on_timestamp(std::uint32_t id, Stage stage, std::int64_t realtime_ns,
                      std::optional<Measurement> &out) {
    out.reset();
    auto it = pending_.find(id);
    if (it == pending_.end())
      return Update::Unknown;
    auto &entry = it->second;
    auto &slot = stage == Stage::Driver ? entry.driver_realtime_ns
                                        : entry.completion_realtime_ns;
    if (slot)
      return Update::Duplicate;
    slot = realtime_ns;
    if (!entry.driver_realtime_ns || !entry.completion_realtime_ns)
      return Update::Pending;
    if (*entry.driver_realtime_ns < entry.write_started_realtime_ns ||
        *entry.completion_realtime_ns < *entry.driver_realtime_ns) {
      pending_.erase(it);
      return Update::InvalidTime; // could be a realtime clock adjustment
    }
    out = Measurement{id, entry.kind, entry.write_started_realtime_ns,
                      entry.added_monotonic_ns,
                      *entry.driver_realtime_ns, *entry.completion_realtime_ns};
    pending_.erase(it);
    return Update::Complete;
  }

  std::size_t expire(std::uint64_t now_monotonic_ns, std::uint64_t max_age_ns) {
    std::size_t count = 0;
    for (auto it = pending_.begin(); it != pending_.end();) {
      if (now_monotonic_ns >= it->second.added_monotonic_ns &&
          now_monotonic_ns - it->second.added_monotonic_ns >= max_age_ns) {
        it = pending_.erase(it);
        ++count;
      } else {
        ++it;
      }
    }
    expired_ += count;
    return count;
  }

  std::size_t pending() const { return pending_.size(); }
  std::uint64_t untracked() const { return untracked_; }
  std::uint64_t expired() const { return expired_; }

 private:
  std::size_t capacity_;
  std::uint32_t next_id_;
  std::map<std::uint32_t, Entry> pending_;
  std::uint64_t untracked_ = 0;
  std::uint64_t expired_ = 0;
};

} // namespace edge_timestamp
