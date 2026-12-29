// Standalone C++ host unit tests for pg2_core (protocol, format, buttons, state).
// Compile & run on any host with g++/clang++ or PlatformIO native test.

#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "../lib/pg2_core/pg2_buttons.h"
#include "../lib/pg2_core/pg2_format.h"
#include "../lib/pg2_core/pg2_protocol.h"
#include "../lib/pg2_core/pg2_state.h"

int main() {
  using namespace pg2;

  // 1. Official PG2 LIMIT vector from brief
  const char* vec =
      "PG2|LIMIT|demo|d7a079419cca1d7f56840c57c0a45a7c6b9ec7417866b75f2356a468908ec8c2|"
      "owner01|agent01|f1a960e7a64b4af79b3214e3fe157932|22d43d58d1fbf4239ea28e5d646d191b|"
      "1|BUS|redbus_demo|abc_v1|CHE|BLR|20261230|1|INR|79999|1|-|1798536600|1798536660|1798536900";
  Payload p;
  assert(parse_payload(vec, &p));
  assert(p.mode == ConsentMode::LIMIT);
  assert(p.amount_paise == 79999);
  assert(p.uses == 1);
  assert(strcmp(p.seller, "redbus_demo") == 0);

  // Format check: INR 799.99 and Indian grouping
  char amt[32];
  format_inr_ascii(79999, amt, sizeof(amt));
  assert(strcmp(amt, "INR 799.99") == 0);
  format_inr_ascii(1000000, amt, sizeof(amt));
  assert(strcmp(amt, "INR 10,000.00") == 0);
  format_inr_ascii(123456789, amt, sizeof(amt));
  assert(strcmp(amt, "INR 12,34,567.89") == 0);

  // IST time check (1798536900 = 2026-12-29 15:05 IST)
  char ist[28];
  format_ist_short(1798536900, ist, sizeof(ist));
  assert(strcmp(ist, "2026-12-29 15:05 IST") == 0);

  // Reject malformed payloads (whitespace, wrong field count, leading zero, bad mode)
  assert(!parse_payload("PG2|LIMIT|bad", &p));
  assert(!parse_payload("PG2|LIMIT|demo|d7a079419cca1d7f56840c57c0a45a7c6b9ec7417866b75f2356a468908ec8c2|owner01|agent01|id1|nc1|01|BUS|redbus_demo|abc_v1|CHE|BLR|20261230|1|INR|79999|1|-|1798536600|1798536660|1798536900", &p));

  // 2. Button debounce, hold-at-boot, chord safety, and Stop priority
  ButtonController bc(30, 2000);
  bool held_approve[4] = {true, false, false, false};
  bc.init_boot(held_approve, 0);
  assert(bc.update(held_approve, 50) == ButtonEvent::NONE);  // ignored while held at boot

  bool none[4] = {false, false, false, false};
  assert(bc.update(none, 100) == ButtonEvent::NONE);
  assert(bc.update(none, 150) == ButtonEvent::NONE);  // released & debounced

  // Chord Approve + Reject -> Reject wins
  bool chord[4] = {true, true, false, false};
  bc.update(chord, 200);
  assert(bc.update(chord, 240) == ButtonEvent::REJECT_PRESSED);

  // Stop always wins
  bool stop_chord[4] = {true, false, true, false};
  bc.update(stop_chord, 300);
  assert(bc.update(stop_chord, 340) == ButtonEvent::STOP_PRESSED);

  // Clean Approve works after release
  bc.update(none, 400);
  bc.update(none, 450);
  bool only_app[4] = {true, false, false, false};
  bc.update(only_app, 500);
  assert(bc.update(only_app, 540) == ButtonEvent::APPROVE_PRESSED);

  // 3. State guard checks
  assert(!can_approve(DeviceState::REVIEWING, true, false, 1, 3));
  assert(can_approve(DeviceState::REVIEWING, true, false, 3, 3));
  assert(!can_approve(DeviceState::REVIEWING, false, false, 3, 3));
  assert(!can_approve(DeviceState::REVIEWING, true, true, 3, 3));

  printf("pg2_core host tests PASSED\n");
  return 0;
}
