#pragma once

#include <stdint.h>

namespace pg2 {

enum class ButtonId : uint8_t {
  APPROVE = 0,
  REJECT = 1,
  STOP = 2,
  DETAILS = 3,
};

enum class ButtonEvent : uint8_t {
  NONE = 0,
  STOP_PRESSED,
  REJECT_PRESSED,
  DETAILS_PRESSED,
  DETAILS_HELD_2S,
  APPROVE_PRESSED,
};

// Non-blocking 30ms debouncer with press-after-release gating, boot/prompt-arrival
// hold rejection, chord safety (ambiguous presses never approve), and priority:
// STOP > REJECT > DETAILS_HELD_2S > DETAILS > APPROVE.
class ButtonController {
 public:
  explicit ButtonController(uint32_t debounce_ms = 30, uint32_t hold_recover_ms = 2000)
      : debounce_ms_(debounce_ms), hold_recover_ms_(hold_recover_ms) {
    for (int i = 0; i < 4; ++i) {
      raw_down_[i] = false;
      stable_down_[i] = false;
      last_edge_ms_[i] = 0;
      armed_for_fresh_press_[i] = false;
      down_since_ms_[i] = 0;
      hold_emitted_[i] = false;
    }
  }

  // Call at boot with current raw pin readings (true = pressed/LOW). Any held button
  // must be released before its next press can fire.
  void init_boot(const bool pressed[4], uint32_t now_ms) {
    for (int i = 0; i < 4; ++i) {
      raw_down_[i] = pressed[i];
      stable_down_[i] = pressed[i];
      last_edge_ms_[i] = now_ms;
      armed_for_fresh_press_[i] = !pressed[i];
      down_since_ms_[i] = pressed[i] ? now_ms : 0;
      hold_emitted_[i] = pressed[i];  // never fire recovery hold inherited from boot
    }
  }

  // Call whenever a new signing or recovery screen arrives so inherited holds cannot act.
  void disarm_approve_and_hold() {
    armed_for_fresh_press_[static_cast<int>(ButtonId::APPROVE)] = !stable_down_[static_cast<int>(ButtonId::APPROVE)];
    hold_emitted_[static_cast<int>(ButtonId::DETAILS)] = stable_down_[static_cast<int>(ButtonId::DETAILS)];
  }

  ButtonEvent update(const bool pressed[4], uint32_t now_ms) {
    bool rising_edge[4] = {false, false, false, false};

    for (int i = 0; i < 4; ++i) {
      if (pressed[i] != raw_down_[i]) {
        raw_down_[i] = pressed[i];
        last_edge_ms_[i] = now_ms;
      }
      if ((now_ms - last_edge_ms_[i]) >= debounce_ms_ && stable_down_[i] != raw_down_[i]) {
        stable_down_[i] = raw_down_[i];
        if (stable_down_[i]) {
          down_since_ms_[i] = now_ms;
          hold_emitted_[i] = false;
          if (armed_for_fresh_press_[i]) {
            rising_edge[i] = true;
          }
        } else {
          // Released: arm for a fresh future press.
          armed_for_fresh_press_[i] = true;
          hold_emitted_[i] = false;
        }
      }
    }

    int down_count = 0;
    for (int i = 0; i < 4; ++i) {
      if (stable_down_[i]) ++down_count;
    }

    // Priority 1: Stop always fires immediately, even in a chord.
    if (rising_edge[static_cast<int>(ButtonId::STOP)]) {
      armed_for_fresh_press_[static_cast<int>(ButtonId::STOP)] = false;
      return ButtonEvent::STOP_PRESSED;
    }
    // Priority 2: Reject always beats Approve/Details.
    if (rising_edge[static_cast<int>(ButtonId::REJECT)]) {
      armed_for_fresh_press_[static_cast<int>(ButtonId::REJECT)] = false;
      return ButtonEvent::REJECT_PRESSED;
    }
    // Ambiguous simultaneous press never approves.
    if (down_count > 1) {
      return ButtonEvent::NONE;
    }
    // Priority 3: 2-second fresh Details hold for recovery.
    const int d_idx = static_cast<int>(ButtonId::DETAILS);
    if (stable_down_[d_idx] && armed_for_fresh_press_[d_idx] && !hold_emitted_[d_idx]) {
      if ((now_ms - down_since_ms_[d_idx]) >= hold_recover_ms_) {
        hold_emitted_[d_idx] = true;
        return ButtonEvent::DETAILS_HELD_2S;
      }
    }
    if (rising_edge[d_idx]) {
      return ButtonEvent::DETAILS_PRESSED;
    }
    // Priority 4: Approve only when alone, freshly pressed after release.
    const int a_idx = static_cast<int>(ButtonId::APPROVE);
    if (rising_edge[a_idx] && down_count == 1) {
      armed_for_fresh_press_[a_idx] = false;
      return ButtonEvent::APPROVE_PRESSED;
    }
    return ButtonEvent::NONE;
  }

 private:
  uint32_t debounce_ms_;
  uint32_t hold_recover_ms_;
  bool raw_down_[4];
  bool stable_down_[4];
  uint32_t last_edge_ms_[4];
  bool armed_for_fresh_press_[4];
  uint32_t down_since_ms_[4];
  bool hold_emitted_[4];
};

}  // namespace pg2
