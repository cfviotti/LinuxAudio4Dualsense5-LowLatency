// Isolated experiment: ordered, retryable microphone control for Linux vDS.
// A successful write means socket acceptance, not controller acknowledgment.
#pragma once

#include <optional>
#include "vds_protocol.hh"

namespace vds {

class MicTransition {
public:
  bool pending() const { return state_pending_ || gate_pending_; }

  // The newest desired state supersedes any unsent older state. If an earlier
  // gate update remains unsent, rebuild it too using the newest desired mode.
  void schedule(bool include_gate) {
    state_pending_ = true;
    gate_pending_ |= include_gate;
    state_report_.reset();
    state_snapshot_.reset();
    if (gate_pending_) gate_report_.reset();
  }

  // An unrelated state update may change the headset route while a mic state
  // packet is waiting. Rebuild that packet before the next send attempt.
  void invalidate_state(const DsState &current) {
    if (state_report_ && (!state_snapshot_ || *state_snapshot_ != current)) {
      state_report_.reset();
      state_snapshot_.reset();
    }
  }

  void clear() {
    state_pending_ = gate_pending_ = false;
    state_report_.reset();
    state_snapshot_.reset();
    gate_report_.reset();
  }

  template <class Sender>
  bool flush(DsOutputState &state, bool active, bool muted, Sender &sender) {
    if (state_pending_) {
      if (!state_report_) {
        state_report_ = state.build_bt_mic_state_report(active, muted);
        state_snapshot_ = state.state();
      }
      if (!sender.try_send_output_report(*state_report_)) return false;
      state_pending_ = false;
      state_report_.reset();
      state_snapshot_.reset();
    }
    if (gate_pending_) {
      if (!gate_report_) gate_report_ = state.build_bt_mic_report(active);
      if (!sender.try_send_output_report(*gate_report_)) return false;
      gate_pending_ = false;
      gate_report_.reset();
    }
    return true;
  }

private:
  bool state_pending_ = false;
  bool gate_pending_ = false;
  std::optional<BtStateReport> state_report_;
  std::optional<DsState> state_snapshot_;
  std::optional<BtInitReport> gate_report_;
};

} // namespace vds
