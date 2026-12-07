// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jihong Min <hurryman2212@gmail.com>

#include <algorithm>
#include <array>
#include <cctype>
#include <cerrno>
#include <chrono>
#include <cstddef>
#include <cstdio>
#include <cstring>
#include <optional>
#include <limits>
#include <new>
#include <stdexcept>
#include <string>
#include <utility>

#include <bluetooth/bluetooth.h>
#include <bluetooth/l2cap.h>

#include <fcntl.h>
#include <sys/socket.h>
#include <unistd.h>

#include "unique_fd.hh"
#include "vds_bt.hh"
#include "vds_io.hh"
#include "vds_protocol.hh"

namespace vds {

namespace {

constexpr int kBtProtocolL2cap = 0;
constexpr std::uint16_t kHidControlPsm = 0x0011;
constexpr std::uint16_t kHidInterruptPsm = 0x0013;
constexpr std::size_t kBtReadBufferSize = 1024;
constexpr int kBtWritePollTimeoutMs = 1000;
constexpr std::uint64_t kTxExpiryNs = 10'000'000'000ULL;
constexpr std::uint64_t kClockToleranceNs = 10'000'000ULL;

std::int64_t realtime_ns() {
  return std::chrono::duration_cast<std::chrono::nanoseconds>(
      std::chrono::system_clock::now().time_since_epoch()).count();
}
std::uint64_t monotonic_ns() {
  return static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::nanoseconds>(
      std::chrono::steady_clock::now().time_since_epoch()).count());
}

void close_if_open(int &fd) {
  if (fd >= 0) {
    ::close(fd);
    fd = -1;
  }
}

std::string psm_name(std::uint16_t psm) {
  char buffer[7]{};
  std::snprintf(buffer, sizeof(buffer), "0x%04x", psm);
  return buffer;
}

std::string psm_error(std::uint16_t psm, int error) {
  return "Bluetooth L2CAP PSM " + psm_name(psm) + ": " + std::strerror(error);
}

bool try_write_packet(int fd, std::span<const std::uint8_t> bytes) {
  while (true) {
    const ssize_t written =
        ::send(fd, bytes.data(), bytes.size(), MSG_DONTWAIT);
    if (written == static_cast<ssize_t>(bytes.size())) {
      return true;
    }
    if (written < 0) {
      if (errno == EINTR) {
        continue;
      }
      if (errno == EAGAIN || errno == EWOULDBLOCK) {
        return false;
      }
      throw std::runtime_error("Bluetooth L2CAP write failed: " +
                               std::string(std::strerror(errno)));
    }
    throw std::runtime_error("Bluetooth L2CAP short packet write");
  }
}

int open_l2cap_socket() {
  int fd =
      ::socket(AF_BLUETOOTH, SOCK_SEQPACKET | SOCK_CLOEXEC, kBtProtocolL2cap);
  if (fd < 0 && errno == EINVAL) {
    fd = ::socket(AF_BLUETOOTH, SOCK_SEQPACKET, kBtProtocolL2cap);
    if (fd >= 0) {
      vds::UniqueFd unique_fd(fd);
      if (::fcntl(unique_fd.get(), F_SETFD, FD_CLOEXEC) < 0) {
        throw std::runtime_error("failed to set socket close-on-exec: " +
                                 std::string(std::strerror(errno)));
      }
      return unique_fd.release();
    }
  }
  if (fd < 0) {
    throw std::runtime_error("failed to open Bluetooth L2CAP socket: " +
                             std::string(std::strerror(errno)));
  }
  return fd;
}

void fill_l2cap_sockaddr(sockaddr_l2 &sockaddr, std::uint16_t psm,
                         std::span<const std::uint8_t, 6> address) {
  sockaddr.l2_family = AF_BLUETOOTH;
  sockaddr.l2_psm = htobs(psm);
  bdaddr_t bdaddr{};
  std::copy(address.begin(), address.end(), bdaddr.b);
  ::bacpy(&sockaddr.l2_bdaddr, &bdaddr);
}

std::string bluetooth_address_string(const bdaddr_t &address) {
  char buffer[18]{};
  if (::ba2str(&address, buffer) < 0) {
    throw std::runtime_error("failed to format Bluetooth address");
  }
  std::string text = buffer;
  std::transform(text.begin(), text.end(), text.begin(), [](char ch) {
    return static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
  });
  return text;
}

UniqueFd listen_l2cap_psm(std::uint16_t psm) {
  UniqueFd fd(open_l2cap_socket());
  set_nonblocking(fd.get(), "socket");

  const int reuse = 1;
  if (::setsockopt(fd.get(), SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof(reuse)) <
      0) {
    throw std::runtime_error("failed to set " + psm_name(psm) +
                             " listener reuse: " + std::strerror(errno));
  }

  const std::array<std::uint8_t, 6> any_address{};
  sockaddr_l2 sockaddr{};
  fill_l2cap_sockaddr(sockaddr, psm, any_address);
  if (::bind(fd.get(), reinterpret_cast<const struct sockaddr *>(&sockaddr),
             sizeof(sockaddr)) < 0) {
    const int error = errno;
    throw std::runtime_error("failed to bind incoming " +
                             psm_error(psm, error));
  }
  if (::listen(fd.get(), 1) < 0) {
    const int error = errno;
    throw std::runtime_error("failed to listen on incoming " +
                             psm_error(psm, error));
  }
  return fd;
}

std::optional<BtAcceptedChannel> accept_l2cap_psm(int listener_fd,
                                                  std::uint16_t psm) {
  sockaddr_l2 peer{};
  socklen_t peer_size = sizeof(peer);
  UniqueFd fd(::accept(listener_fd, reinterpret_cast<struct sockaddr *>(&peer),
                       &peer_size));
  if (!fd) {
    const int error = errno;
    if (error == EAGAIN || error == EWOULDBLOCK || error == EINTR) {
      return {};
    }
    throw std::runtime_error("failed to accept incoming " +
                             psm_error(psm, error));
  }

  if (peer_size < sizeof(peer)) {
    return {};
  }
  if (::fcntl(fd.get(), F_SETFD, FD_CLOEXEC) < 0) {
    throw std::runtime_error("failed to set accepted " + psm_name(psm) +
                             " close-on-exec: " + std::strerror(errno));
  }
  set_nonblocking(fd.get(), "socket");
  return BtAcceptedChannel{
      .address = bluetooth_address_string(peer.l2_bdaddr),
      .fd = std::move(fd),
  };
}

} // namespace

BtL2capAcceptor::BtL2capAcceptor()
    : control_listener_fd_(listen_l2cap_psm(kHidControlPsm)),
      interrupt_listener_fd_(listen_l2cap_psm(kHidInterruptPsm)) {}

std::optional<BtAcceptedChannel> BtL2capAcceptor::accept_control() {
  return accept_l2cap_psm(control_listener_fd_.get(), kHidControlPsm);
}

std::optional<BtAcceptedChannel> BtL2capAcceptor::accept_interrupt() {
  return accept_l2cap_psm(interrupt_listener_fd_.get(), kHidInterruptPsm);
}

BtL2capBackend::BtL2capBackend(std::string address, UniqueFd control_fd,
                               UniqueFd interrupt_fd)
    : address_(std::move(address)), control_fd_(control_fd.release()),
      interrupt_fd_(interrupt_fd.release()) {}

BtL2capBackend::~BtL2capBackend() {
  close_if_open(interrupt_fd_);
  close_if_open(control_fd_);
}

BtL2capBackend::BtL2capBackend(BtL2capBackend &&other) noexcept
    : address_(std::move(other.address_)), control_fd_(other.control_fd_),
      interrupt_fd_(other.interrupt_fd_), tx_tracker_(std::move(other.tx_tracker_)),
      tx_timing_stats_(other.tx_timing_stats_) {
  other.control_fd_ = -1;
  other.interrupt_fd_ = -1;
  other.tx_tracker_.reset();
}

BtL2capBackend &BtL2capBackend::operator=(BtL2capBackend &&other) noexcept {
  if (this == &other) {
    return *this;
  }

  close_if_open(interrupt_fd_);
  close_if_open(control_fd_);
  address_ = std::move(other.address_);
  control_fd_ = other.control_fd_;
  interrupt_fd_ = other.interrupt_fd_;
  tx_tracker_ = std::move(other.tx_tracker_);
  tx_timing_stats_ = other.tx_timing_stats_;
  other.control_fd_ = -1;
  other.interrupt_fd_ = -1;
  other.tx_tracker_.reset();
  return *this;
}

void BtL2capBackend::send_output_report(std::span<const std::uint8_t> report) {
  if (interrupt_fd_ < 0) {
    return;
  }
  // The startup-only blocking path is not instrumented packet-by-packet.
  // Refuse it after opt-in rather than silently desynchronize timestamp IDs.
  if (tx_tracker_)
    throw std::runtime_error("Bluetooth L2CAP blocking write after timestamp opt-in");
  const auto packet = hidp_output_packet(report);
  write_full(interrupt_fd_, packet, "Bluetooth L2CAP", kBtWritePollTimeoutMs);
}

bool BtL2capBackend::try_send_output_report(
    std::span<const std::uint8_t> report) {
  if (interrupt_fd_ < 0) {
    return false;
  }
  const auto packet = hidp_output_packet(report);
  if (!tx_tracker_) return try_write_packet(interrupt_fd_, packet);
  expire_tx_timestamps();
  const auto real_start = realtime_ns();
  const auto mono_start = monotonic_ns();
  if (!try_write_packet(interrupt_fd_, packet)) {
    ++tx_timing_stats_.blocked;
    return false;
  }
  ++tx_timing_stats_.writes;
  const auto kind = !report.empty() && report[0] == 0x36 ? edge_timestamp::Kind::Audio :
                    !report.empty() && (report[0] == 0x31 || report[0] == 0x32)
                        ? edge_timestamp::Kind::Control : edge_timestamp::Kind::Other;
  try {
    (void)tx_tracker_->on_write_success(kind, real_start, mono_start);
  } catch (const std::bad_alloc &) {
    // The kernel ID was consumed even if local metadata allocation failed.
    ++tx_timing_stats_.tracking_allocation_failures;
  }
  return true;
}

bool BtL2capBackend::enable_tx_timestamps(int &error, int flags) {
  error = 0;
  if (tx_tracker_) return true;
  if (interrupt_fd_ < 0) { error = EBADF; return false; }
  constexpr int required = SOF_TIMESTAMPING_SOFTWARE | SOF_TIMESTAMPING_OPT_ID |
                           SOF_TIMESTAMPING_OPT_TSONLY;
  if ((flags & required) != required) { error = EINVAL; return false; }
  tx_tracker_.emplace(512);
  if (::setsockopt(interrupt_fd_, SOL_SOCKET, SO_TIMESTAMPING, &flags, sizeof(flags)) < 0) {
    error = errno;
    tx_tracker_.reset();
    return false;
  }
  tx_timing_stats_ = {};
  return true;
}

void BtL2capBackend::observe_tx_timestamp(const edge_timestamp::Event &event) {
  if (!tx_tracker_) return;
  ++tx_timing_stats_.events;
  edge_timestamp::Stage stage;
  if (event.type == SCM_TSTAMP_SND) stage = edge_timestamp::Stage::Driver;
  else if (event.type == SCM_TSTAMP_COMPLETION) stage = edge_timestamp::Stage::Completion;
  else { ++tx_timing_stats_.unknown; return; }
  constexpr auto ns_per_second = 1'000'000'000LL;
  constexpr auto max_seconds = std::numeric_limits<std::int64_t>::max() / ns_per_second;
  if (event.realtime.tv_sec < 0 || event.realtime.tv_sec > max_seconds ||
      event.realtime.tv_nsec < 0 || event.realtime.tv_nsec >= ns_per_second ||
      (event.realtime.tv_sec == max_seconds &&
       event.realtime.tv_nsec > std::numeric_limits<std::int64_t>::max() % ns_per_second)) {
    ++tx_timing_stats_.invalid;
    return;
  }
  const auto timestamp = static_cast<std::int64_t>(event.realtime.tv_sec) * ns_per_second +
                         event.realtime.tv_nsec;
  std::optional<edge_timestamp::Measurement> measurement;
  const auto update = tx_tracker_->on_timestamp(event.id, stage, timestamp, measurement);
  if (update == edge_timestamp::Update::Unknown) ++tx_timing_stats_.unknown;
  else if (update == edge_timestamp::Update::Duplicate) ++tx_timing_stats_.duplicate;
  else if (update == edge_timestamp::Update::InvalidTime) ++tx_timing_stats_.invalid;
  else if (update == edge_timestamp::Update::Complete) {
    const auto real_now = realtime_ns();
    const auto mono_now = monotonic_ns();
    if (real_now < measurement->completion_realtime_ns ||
        real_now < measurement->write_started_realtime_ns ||
        mono_now < measurement->write_started_monotonic_ns) {
      ++tx_timing_stats_.invalid;
      return;
    }
    const auto real_elapsed = static_cast<std::uint64_t>(real_now - measurement->write_started_realtime_ns);
    const auto mono_elapsed = mono_now - measurement->write_started_monotonic_ns;
    const auto clock_delta = real_elapsed > mono_elapsed ? real_elapsed - mono_elapsed : mono_elapsed - real_elapsed;
    if (clock_delta > kClockToleranceNs) { ++tx_timing_stats_.invalid; return; }
    ++tx_timing_stats_.completed;
    const auto host_queue_us = static_cast<std::uint64_t>(
        measurement->driver_realtime_ns - measurement->write_started_realtime_ns) / 1000;
    tx_timing_stats_.max_host_queue_us = std::max(tx_timing_stats_.max_host_queue_us, host_queue_us);
    if (measurement->kind == edge_timestamp::Kind::Audio) {
      ++tx_timing_stats_.completed_audio;
      tx_timing_stats_.max_audio_host_queue_us = std::max(tx_timing_stats_.max_audio_host_queue_us, host_queue_us);
    } else if (measurement->kind == edge_timestamp::Kind::Control) {
      ++tx_timing_stats_.completed_control;
    } else {
      ++tx_timing_stats_.completed_other;
    }
    tx_timing_stats_.max_controller_report_us = std::max(tx_timing_stats_.max_controller_report_us,
        static_cast<std::uint64_t>(measurement->completion_realtime_ns - measurement->driver_realtime_ns) / 1000);
  }
}

void BtL2capBackend::expire_tx_timestamps() {
  if (tx_tracker_) (void)tx_tracker_->expire(monotonic_ns(), kTxExpiryNs);
}

void BtL2capBackend::send_feature_get(std::uint8_t report_id) {
  if (control_fd_ < 0) {
    return;
  }
  const auto packet = feature_get_packet(report_id);
  write_full(control_fd_, packet, "Bluetooth L2CAP", kBtWritePollTimeoutMs);
}

void BtL2capBackend::send_feature_set(std::span<const std::uint8_t> report) {
  if (control_fd_ < 0) {
    return;
  }
  const auto packet = feature_set_packet(report);
  if (!packet.empty()) {
    write_full(control_fd_, packet, "Bluetooth L2CAP", kBtWritePollTimeoutMs);
  }
}

std::optional<std::vector<std::uint8_t>> BtL2capBackend::read_feature_report() {
  std::array<std::uint8_t, kBtReadBufferSize> buffer{};
  const ssize_t got = ::read(control_fd_, buffer.data(), buffer.size());
  if (got < 0) {
    if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR) {
      return std::nullopt;
    }
    throw std::runtime_error("Bluetooth L2CAP control read failed: " +
                             std::string(std::strerror(errno)));
  }
  if (got == 0) {
    throw std::runtime_error("Bluetooth L2CAP control channel closed");
  }
  return bt_feature_to_usb_feature_reply(
      std::span(buffer.data(), static_cast<std::size_t>(got)));
}

std::optional<std::vector<std::uint8_t>>
BtL2capBackend::read_interrupt_packet() {
  std::array<std::uint8_t, kBtReadBufferSize> buffer{};
  const ssize_t got = ::read(interrupt_fd_, buffer.data(), buffer.size());
  if (got < 0) {
    if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR) {
      return std::nullopt;
    }
    throw std::runtime_error("Bluetooth L2CAP read failed: " +
                             std::string(std::strerror(errno)));
  }
  if (got == 0) {
    throw std::runtime_error("Bluetooth L2CAP interrupt channel closed");
  }
  return std::vector<std::uint8_t>(
      buffer.begin(), buffer.begin() + static_cast<std::ptrdiff_t>(got));
}

} // namespace vds
