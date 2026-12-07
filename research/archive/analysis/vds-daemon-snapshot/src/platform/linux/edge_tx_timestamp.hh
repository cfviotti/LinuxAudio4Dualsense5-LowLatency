// SPDX-License-Identifier: MIT
// Metadata-only Linux transmit timestamp parser. It does not open a device.
#pragma once

#include <cerrno>
#include <array>
#include <cstdint>
#include <cstring>
#include <optional>
#include <sys/socket.h>
#include <linux/errqueue.h>
#include <linux/net_tstamp.h>

namespace edge_timestamp {

enum class ParseStatus { Timestamp, OtherError, Ignored, Malformed };

struct Event {
  ParseStatus status = ParseStatus::Ignored;
  std::uint32_t id = 0;
  std::uint32_t type = 0;
  std::uint32_t error = 0;
  timespec realtime{};
};

// The caller selects the protocol error cmsg (SOL_BLUETOOTH/BT_SCM_ERROR for
// L2CAP). Timestamp payloads and controller data are never copied or returned.
inline Event parse(const msghdr &msg, int error_level, int error_type) {
  Event result{};
  if (msg.msg_flags & MSG_CTRUNC) {
    result.status = ParseStatus::Malformed;
    return result;
  }
  std::optional<scm_timestamping> timestamps;
  std::optional<sock_extended_err> extended;
  const auto *begin = static_cast<const unsigned char *>(msg.msg_control);
  if (!begin && msg.msg_controllen) {
    result.status = ParseStatus::Malformed;
    return result;
  }
  auto headers = msg; // libc's CMSG_NXTHDR takes a non-const header pointer.
  for (auto *cmsg = CMSG_FIRSTHDR(&headers); cmsg; cmsg = CMSG_NXTHDR(&headers, cmsg)) {
    const auto *where = reinterpret_cast<const unsigned char *>(cmsg);
    const auto remaining = msg.msg_controllen - static_cast<std::size_t>(where - begin);
    if (cmsg->cmsg_len < CMSG_LEN(0) || cmsg->cmsg_len > remaining) {
      result.status = ParseStatus::Malformed;
      return result;
    }
    if (cmsg->cmsg_level == SOL_SOCKET && cmsg->cmsg_type == SCM_TIMESTAMPING) {
      if (timestamps || cmsg->cmsg_len < CMSG_LEN(sizeof(scm_timestamping))) {
        result.status = ParseStatus::Malformed;
        return result;
      }
      scm_timestamping t{};
      std::memcpy(&t, CMSG_DATA(cmsg), sizeof(t));
      timestamps = t;
    } else if (cmsg->cmsg_level == error_level && cmsg->cmsg_type == error_type) {
      if (extended || cmsg->cmsg_len < CMSG_LEN(sizeof(sock_extended_err))) {
        result.status = ParseStatus::Malformed;
        return result;
      }
      sock_extended_err e{};
      std::memcpy(&e, CMSG_DATA(cmsg), sizeof(e));
      extended = e;
    }
  }
  if (!extended)
    return result;
  result.error = extended->ee_errno;
  if (extended->ee_origin != SO_EE_ORIGIN_TIMESTAMPING || extended->ee_errno != ENOMSG) {
    result.status = ParseStatus::OtherError;
    return result;
  }
  if (!timestamps || timestamps->ts[0].tv_sec < 0 || timestamps->ts[0].tv_nsec < 0 ||
      timestamps->ts[0].tv_nsec >= 1000000000L ||
      (timestamps->ts[0].tv_sec == 0 && timestamps->ts[0].tv_nsec == 0)) {
    result.status = ParseStatus::Malformed;
    return result;
  }
  result.status = ParseStatus::Timestamp;
  result.id = extended->ee_data;
  result.type = extended->ee_info;
  result.realtime = timestamps->ts[0];
  return result;
}

// OPT_TSONLY prevents the kernel from returning original packet data in the
// error queue. These flags are opt-in and apply only to the caller's socket.
inline int l2cap_flags() {
  return SOF_TIMESTAMPING_SOFTWARE | SOF_TIMESTAMPING_TX_SOFTWARE |
         SOF_TIMESTAMPING_TX_COMPLETION | SOF_TIMESTAMPING_OPT_ID |
         SOF_TIMESTAMPING_OPT_TSONLY;
}

enum class DrainState { Drained, BudgetExhausted, Error };
struct DrainResult {
  DrainState state = DrainState::Drained;
  int error = 0;
  unsigned timestamps = 0;
};

// Consume only metadata, with a bounded amount of work per event-loop wake.
// A real error must survive SO_ERROR being read (which clears it). The caller
// owns recovery and must never treat BudgetExhausted as an empty error queue.
template <typename OnTimestamp>
DrainResult drain(int fd, int error_level, int error_type, unsigned budget,
                  OnTimestamp on_timestamp) {
  DrainResult result{};
  if (!budget) return {DrainState::Error, EINVAL, 0};
  unsigned attempts = 0;
  bool empty = false;
  while (attempts++ < budget) {
    alignas(cmsghdr) std::array<unsigned char, 512> control{};
    iovec payload{nullptr, 0};
    msghdr msg{};
    msg.msg_iov = &payload;
    msg.msg_iovlen = 1;
    msg.msg_control = control.data();
    msg.msg_controllen = control.size();
    if (::recvmsg(fd, &msg, MSG_ERRQUEUE | MSG_DONTWAIT) < 0) {
      const int error = errno;
      if (error == EINTR) continue;
      if (error == EAGAIN || error == EWOULDBLOCK) { empty = true; break; }
      return {DrainState::Error, error, result.timestamps};
    }
    const auto event = parse(msg, error_level, error_type);
    if (event.status == ParseStatus::OtherError)
      return {DrainState::Error, static_cast<int>(event.error ? event.error : EIO), result.timestamps};
    if (event.status != ParseStatus::Timestamp)
      return {DrainState::Error, EPROTO, result.timestamps};
    on_timestamp(event);
    ++result.timestamps;
  }
  int socket_error = 0;
  socklen_t length = sizeof(socket_error);
  if (::getsockopt(fd, SOL_SOCKET, SO_ERROR, &socket_error, &length) < 0)
    return {DrainState::Error, errno, result.timestamps};
  if (length != sizeof(socket_error))
    return {DrainState::Error, EPROTO, result.timestamps};
  if (socket_error)
    return {DrainState::Error, socket_error, result.timestamps};
  result.state = empty ? DrainState::Drained : DrainState::BudgetExhausted;
  return result;
}

} // namespace edge_timestamp
