// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jihong Min <hurryman2212@gmail.com>
#pragma once

#include <cstdint>
#include <optional>
#include <span>
#include <string>
#include <vector>

#include "edge_tx_timestamp.hh"
#include "edge_tx_tracker.hh"
#include "unique_fd.hh"

namespace vds {

struct TxTimingStats {
  // "completed" below means paired timestamps, potentially for only the first
  // ACL fragment. It is not a complete-report or receiver acknowledgment.
  std::uint64_t writes = 0;
  std::uint64_t blocked = 0;
  std::uint64_t tracking_allocation_failures = 0;
  std::uint64_t events = 0;
  std::uint64_t completed = 0;
  std::uint64_t completed_audio = 0;
  std::uint64_t completed_control = 0;
  std::uint64_t completed_other = 0;
  std::uint64_t unknown = 0;
  std::uint64_t duplicate = 0;
  std::uint64_t invalid = 0;
  std::uint64_t max_host_queue_us = 0;
  std::uint64_t max_audio_host_queue_us = 0;
  std::uint64_t max_controller_report_us = 0;
};

struct BtAcceptedChannel {
  std::string address;
  UniqueFd fd;
};

class BtL2capAcceptor {
public:
  BtL2capAcceptor();

  BtL2capAcceptor(const BtL2capAcceptor &) = delete;
  BtL2capAcceptor &operator=(const BtL2capAcceptor &) = delete;
  BtL2capAcceptor(BtL2capAcceptor &&other) noexcept = default;
  BtL2capAcceptor &operator=(BtL2capAcceptor &&other) noexcept = default;

  int control_listener_fd() const { return control_listener_fd_.get(); }
  int interrupt_listener_fd() const { return interrupt_listener_fd_.get(); }
  std::optional<BtAcceptedChannel> accept_control();
  std::optional<BtAcceptedChannel> accept_interrupt();

private:
  UniqueFd control_listener_fd_;
  UniqueFd interrupt_listener_fd_;
};

class BtL2capBackend {
public:
  BtL2capBackend(std::string address, UniqueFd control_fd,
                 UniqueFd interrupt_fd);
  ~BtL2capBackend();

  BtL2capBackend(const BtL2capBackend &) = delete;
  BtL2capBackend &operator=(const BtL2capBackend &) = delete;
  BtL2capBackend(BtL2capBackend &&other) noexcept;
  BtL2capBackend &operator=(BtL2capBackend &&other) noexcept;

  int control_fd() const { return control_fd_; }
  int interrupt_fd() const { return interrupt_fd_; }
  void send_output_report(std::span<const std::uint8_t> report);
  bool try_send_output_report(std::span<const std::uint8_t> report);
  bool enable_tx_timestamps(int &error, int flags = edge_timestamp::l2cap_flags());
  bool tx_timestamps_enabled() const { return tx_tracker_.has_value(); }
  void observe_tx_timestamp(const edge_timestamp::Event &event);
  const TxTimingStats &tx_timing_stats() const { return tx_timing_stats_; }
  std::uint64_t tx_untracked() const { return tx_tracker_ ? tx_tracker_->untracked() : 0; }
  std::uint64_t tx_expired() const { return tx_tracker_ ? tx_tracker_->expired() : 0; }
  std::size_t tx_pending() const { return tx_tracker_ ? tx_tracker_->pending() : 0; }
  void expire_tx_timestamps();
  void send_feature_get(std::uint8_t report_id);
  void send_feature_set(std::span<const std::uint8_t> report);
  std::optional<std::vector<std::uint8_t>> read_feature_report();
  std::optional<std::vector<std::uint8_t>> read_interrupt_packet();

private:
  std::string address_;
  int control_fd_ = -1;
  int interrupt_fd_ = -1;
  std::optional<edge_timestamp::Tracker> tx_tracker_;
  TxTimingStats tx_timing_stats_;
};

} // namespace vds
