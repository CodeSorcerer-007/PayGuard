#pragma once

#include <stdint.h>

namespace pg2 {

enum class DeviceState : uint8_t {
  BOOT_CHECK = 0,
  UNPAIRED,
  READY,
  REVIEWING,
  SIGNED_AWAITING,
  REJECTED,
  EXPIRED,
  STOPPED,
  FAULT,
  RECOVERY,
};

inline const char* state_name(DeviceState s) {
  switch (s) {
    case DeviceState::BOOT_CHECK: return "boot";
    case DeviceState::UNPAIRED: return "unpaired";
    case DeviceState::READY: return "ready";
    case DeviceState::REVIEWING: return "reviewing";
    case DeviceState::SIGNED_AWAITING: return "signed_awaiting";
    case DeviceState::REJECTED: return "rejected";
    case DeviceState::EXPIRED: return "expired";
    case DeviceState::STOPPED: return "stopped";
    case DeviceState::FAULT: return "fault";
    case DeviceState::RECOVERY: return "recovery";
  }
  return "fault";
}

// Pure transition guards keeping hardware safety invariants explicit and testable.
inline bool can_present(DeviceState s, bool display_healthy, bool stopped) {
  if (stopped || !display_healthy) return false;
  return s == DeviceState::READY || s == DeviceState::REJECTED || s == DeviceState::EXPIRED;
}

inline bool can_approve(DeviceState s, bool display_healthy, bool stopped, uint8_t pages_viewed, uint8_t pages_total) {
  if (stopped || !display_healthy) return false;
  return s == DeviceState::REVIEWING && pages_viewed >= pages_total;
}

}  // namespace pg2
