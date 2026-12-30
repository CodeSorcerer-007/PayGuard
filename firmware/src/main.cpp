// PayGuard ESP32 Shared Firmware (diagnostics | terminal | identity_test)
// Classic ESP32 DevKit V1 pin map:
//   OLED SDA=21, SCL=22, BTN_APPROVE=18, BTN_REJECT=19, BTN_STOP=25, BTN_DETAILS=26 (active LOW)

#include <Arduino.h>
#include <Ed25519.h>
#include <SHA256.h>
#include <esp_system.h>
#include <stdio.h>
#include <string.h>

#include "keystore.h"
#include "display_driver.h"
#include "pg2_buttons.h"
#include "pg2_format.h"
#include "pg2_protocol.h"
#include "pg2_state.h"

using namespace pg2;

static KeyStore g_keystore;
static ButtonController g_buttons(30, 2000);
static LineReassembler g_reassembler;
static char g_line_buf[MAX_FRAME_LEN + 1];
static char g_boot_id[16];
static bool g_stopped = false;
static uint32_t g_stop_gen = 0;
static char g_stop_event_id[36] = {0};
static bool g_key_ok = false;
static bool g_hello_done = false;
static uint32_t g_last_ready_ms = 0;
static uint32_t g_last_stop_tx_ms = 0;

static DeviceState g_state = DeviceState::BOOT_CHECK;
static bool g_has_pending = false;
static Payload g_pending;
static char g_pending_digest[65] = {0};
static uint8_t g_page_idx = 0;
static uint8_t g_pages_viewed = 0;
static uint32_t g_pending_deadline_ms = 0;

static bool g_has_recovery = false;
static char g_recovery_nonce[33] = {0};
static uint32_t g_recovery_gen = 0;

#if defined(PG_ROLE_DIAGNOSTICS) || defined(PG_ROLE_TERMINAL)
static DisplayDriver g_display;
static bool g_display_alive = false;
static uint32_t g_last_i2c_probe_ms = 0;
static uint8_t g_diag_step = 0;
static uint32_t g_diag_switch_ms = 0;
#endif

static void read_buttons(bool pressed[4]) {
#if defined(PG_ROLE_IDENTITY_TEST)
  for (int i = 0; i < 4; ++i) pressed[i] = false;
#else
  pressed[0] = (digitalRead(PG_PIN_BTN_APPROVE) == LOW);
  pressed[1] = (digitalRead(PG_PIN_BTN_REJECT) == LOW);
  pressed[2] = (digitalRead(PG_PIN_BTN_STOP) == LOW);
  pressed[3] = (digitalRead(PG_PIN_BTN_DETAILS) == LOW);
#endif
}

static const char* current_role_str() {
#if defined(PG_ROLE_DIAGNOSTICS)
  return "diagnostics";
#elif defined(PG_ROLE_IDENTITY_TEST)
  return "identity_test";
#else
  return "terminal";
#endif
}

static const char* current_display_str() {
#if defined(PG_ROLE_IDENTITY_TEST)
  return "none";
#elif defined(PG_ROLE_DIAGNOSTICS)
  return g_display_alive ? "diag" : "fault";
#else
  if (!g_display_alive) return "fault";
#if PG_DISPLAY_CONFIRMED == 1
  return "ok";
#else
  return "unverified";
#endif
#endif
}

static bool display_allows_signing() {
#if defined(PG_ROLE_TERMINAL) && (PG_DISPLAY_CONFIRMED == 1)
  return g_display_alive && g_display.healthy();
#else
  return false;
#endif
}

static void sha256_hex_of(const char* ascii, char out_hex[65]) {
  SHA256 sha;
  uint8_t digest[32];
  sha.reset();
  sha.update(ascii, strlen(ascii));
  sha.finalize(digest, sizeof(digest));
  bytes_to_lower_hex(digest, sizeof(digest), out_hex);
}

static void send_ready() {
  Serial.printf(
      "PG2 READY proto=PG2 role=%s fw=%s pubkey=%s fp=%s stopped=%d display=%s boot=%s\n",
      current_role_str(),
      PG_FW_VERSION,
      g_keystore.pubkey_hex(),
      g_keystore.fingerprint_hex(),
      g_stopped ? 1 : 0,
      current_display_str(),
      g_boot_id);
}

static void send_stopped(const char* source) {
  Serial.printf("PG2 STOPPED event_id=%s gen=%lu latched=1 source=%s\n",
                g_stop_event_id[0] ? g_stop_event_id : "stp_boot",
                static_cast<unsigned long>(g_stop_gen),
                source);
}

static void show_idle_screen() {
#if defined(PG_ROLE_TERMINAL)
  if (!g_display_alive) return;
  char fp_short[26];
  snprintf(fp_short, sizeof(fp_short), "FP:%.16s", g_keystore.fingerprint_hex());
  if (g_stopped) {
    g_display.render_lines("STOPPED - LOCKED", "Spending disabled", fp_short, "Recovery via owner");
  } else if (!display_allows_signing()) {
    g_display.render_lines("DISPLAY UNVERIFIED", "Signing disabled", fp_short, "Run diagnostics");
  } else if (!g_hello_done) {
    g_display.render_lines("PAYGUARD KEY READY", "Awaiting Pi HELLO", fp_short, "PG2 v" PG_FW_VERSION);
  } else {
    g_display.render_lines("PAYGUARD READY", "No pending prompt", fp_short, "BTN4=ID BTN3=STOP");
  }
#endif
}

static void show_pending_page() {
#if defined(PG_ROLE_TERMINAL)
  if (!g_display_alive || !g_has_pending) return;
  char lines[4][26];
  format_review_page(g_pending, g_page_idx, lines);
  g_display.render_lines(lines[0], lines[1], lines[2], lines[3]);
#endif
}

static void latch_stop(uint32_t gen, const char* event_id, const char* source) {
  g_stopped = true;
  if (gen > g_stop_gen) g_stop_gen = gen;
  if (event_id && event_id[0]) {
    strncpy(g_stop_event_id, event_id, sizeof(g_stop_event_id) - 1);
    g_stop_event_id[sizeof(g_stop_event_id) - 1] = '\0';
  } else {
    snprintf(g_stop_event_id, sizeof(g_stop_event_id), "stp_%08lx", static_cast<unsigned long>(esp_random()));
  }
  g_keystore.persist_stop(true, g_stop_gen, g_stop_event_id);
  g_has_pending = false;
  g_has_recovery = false;
  g_state = DeviceState::STOPPED;
  send_stopped(source);
  g_last_stop_tx_ms = millis();
  show_idle_screen();
}

static void handle_hello(const char* line) {
  char challenge[40];
  char server_time_s[24];
  if (!extract_kv(line, "challenge", challenge, sizeof(challenge)) || !is_lower_hex(challenge, 32)) {
    Serial.println("PG2 ERR code=BAD_HELLO detail=challenge");
    return;
  }
  extract_kv(line, "server_time", server_time_s, sizeof(server_time_s));

  char record[220];
  snprintf(record, sizeof(record), "PG2_ID|%s|%s|%s|%d|%s|%s|%s",
           current_role_str(),
           PG_FW_VERSION,
           g_keystore.fingerprint_hex(),
           g_stopped ? 1 : 0,
           current_display_str(),
           g_boot_id,
           challenge);
  uint8_t sig[64];
  Ed25519::sign(sig, g_keystore.private_key(), g_keystore.public_key(), record, strlen(record));
  char sig_hex[129];
  bytes_to_lower_hex(sig, sizeof(sig), sig_hex);

  g_hello_done = true;
  Serial.printf(
      "PG2 IDENTITY challenge=%s role=%s fw=%s fp=%s stopped=%d display=%s boot=%s sig=%s\n",
      challenge,
      current_role_str(),
      PG_FW_VERSION,
      g_keystore.fingerprint_hex(),
      g_stopped ? 1 : 0,
      current_display_str(),
      g_boot_id,
      sig_hex);
  if (!g_stopped && !g_has_pending && g_state == DeviceState::BOOT_CHECK) {
    g_state = DeviceState::READY;
  }
  show_idle_screen();
}

static void handle_present(const char* line) {
  // Format: PG2 PRESENT <23-field-payload>
  const char* payload_ptr = line + strlen("PG2 PRESENT ");
  Payload p;
  if (!parse_payload(payload_ptr, &p)) {
    Serial.println("PG2 ERR code=INVALID_PAYLOAD detail=parse_failed");
    return;
  }
  char digest[65];
  sha256_hex_of(p.raw, digest);

#if defined(PG_ROLE_IDENTITY_TEST) || defined(PG_ROLE_DIAGNOSTICS)
  Serial.printf("PG2 REJECTED id=%s digest=%s reason=KEY_MISMATCH\n", p.id, digest);
  return;
#else
  if (g_stopped) {
    Serial.printf("PG2 REJECTED id=%s digest=%s reason=STOPPED\n", p.id, digest);
    return;
  }
  if (!display_allows_signing()) {
    Serial.printf("PG2 REJECTED id=%s digest=%s reason=UNVERIFIED_DISPLAY\n", p.id, digest);
    return;
  }
  if (strcmp(p.key_fingerprint, g_keystore.fingerprint_hex()) != 0) {
    Serial.printf("PG2 REJECTED id=%s digest=%s reason=KEY_MISMATCH\n", p.id, digest);
    return;
  }
  if (g_has_pending) {
    Serial.printf("PG2 REJECTED id=%s digest=%s reason=BUSY\n", p.id, digest);
    return;
  }
  g_pending = p;
  memcpy(g_pending_digest, digest, 65);
  g_has_pending = true;
  g_page_idx = 0;
  g_pages_viewed = 1;
  uint32_t review_window_s = (p.review_by > p.issued_at) ? static_cast<uint32_t>(p.review_by - p.issued_at) : 30;
  if (review_window_s > 300) review_window_s = 300;
  g_pending_deadline_ms = millis() + review_window_s * 1000UL;
  g_state = DeviceState::REVIEWING;
  g_buttons.disarm_approve_and_hold();
  show_pending_page();
  Serial.printf("PG2 DISPLAYED id=%s digest=%s pages=3 pages_viewed=1\n", g_pending.id, g_pending_digest);
#endif
}

static void handle_frame(const char* line) {
  if (strncmp(line, "PG2 ", 4) != 0) return;  // ignore non-PG2 text
  if (strncmp(line, "PG2 HELLO ", 10) == 0) {
    handle_hello(line);
  } else if (strncmp(line, "PG2 PRESENT ", 12) == 0) {
    handle_present(line);
  } else if (strncmp(line, "PG2 CANCEL ", 11) == 0) {
    char id[68];
    if (g_has_pending && extract_kv(line, "id", id, sizeof(id)) && strcmp(id, g_pending.id) == 0) {
      g_has_pending = false;
      g_state = g_stopped ? DeviceState::STOPPED : DeviceState::READY;
      show_idle_screen();
    }
  } else if (strncmp(line, "PG2 RESULT ", 11) == 0) {
#if defined(PG_ROLE_TERMINAL)
    char outcome[24] = {0}, debit_s[24] = {0}, reason[40] = {0}, tx_id[40] = {0};
    extract_kv(line, "outcome", outcome, sizeof(outcome));
    extract_kv(line, "debit_paise", debit_s, sizeof(debit_s));
    extract_kv(line, "reason", reason, sizeof(reason));
    extract_kv(line, "tx_id", tx_id, sizeof(tx_id));
    uint64_t debit_p = 0;
    parse_uint64_strict(debit_s, &debit_p);
    char amt[32];
    format_inr_ascii(debit_p, amt, sizeof(amt));
    char l0[26];
    snprintf(l0, sizeof(l0), "RESULT: %s", outcome);
    if (g_display_alive) {
      g_display.render_lines(l0, amt, reason, tx_id);
    }
    if (!g_stopped && !g_has_pending) g_state = DeviceState::READY;
#endif
  } else if (strncmp(line, "PG2 STATUS ", 11) == 0) {
#if defined(PG_ROLE_TERMINAL)
    // Non-authorising idle status display (Time Lock / Cooling / Recovery / Permission Expired).
    if (!g_stopped && !g_has_pending && !g_has_recovery && g_display_alive) {
      char mode[24] = {0}, l1[28] = {0}, l2[28] = {0};
      extract_kv(line, "mode", mode, sizeof(mode));
      extract_kv(line, "l1", l1, sizeof(l1));
      extract_kv(line, "l2", l2, sizeof(l2));
      for (size_t i = 0; l1[i]; ++i) if (l1[i] == '_') l1[i] = ' ';
      for (size_t i = 0; l2[i]; ++i) if (l2[i] == '_') l2[i] = ' ';
      const char* l3 = (strcmp(mode, "COOLING") == 0 || strcmp(mode, "BLOCKED_EXPIRED") == 0)
                           ? "Payment blocked"
                           : "Pi clock authority";
      g_display.render_lines(l1[0] ? l1 : mode, l2, l3, "BTN3=STOP BTN4=ID");
    }
#endif
  } else if (strncmp(line, "PG2 STOP ", 9) == 0) {
    char ev_id[36] = {0}, gen_s[16] = {0};
    extract_kv(line, "event_id", ev_id, sizeof(ev_id));
    extract_kv(line, "gen", gen_s, sizeof(gen_s));
    uint64_t gen = 0;
    parse_uint64_strict(gen_s, &gen);
    latch_stop(static_cast<uint32_t>(gen), ev_id, "host");
  } else if (strncmp(line, "PG2 STOP_ACK ", 13) == 0) {
    g_last_stop_tx_ms = UINT32_MAX;  // stop retransmission
  } else if (strncmp(line, "PG2 RECOVER ", 12) == 0) {
#if defined(PG_ROLE_TERMINAL)
    if (g_has_pending) {
      Serial.println("PG2 ERR code=SIGNER_BUSY detail=pending_prompt");
      return;
    }
    char nonce[40] = {0}, gen_s[16] = {0};
    if (!extract_kv(line, "nonce", nonce, sizeof(nonce)) || !is_lower_hex(nonce, 32)) {
      Serial.println("PG2 ERR code=BAD_RECOVER detail=nonce");
      return;
    }
    uint64_t gen = 0;
    if (!extract_kv(line, "gen", gen_s, sizeof(gen_s)) || !parse_uint64_strict(gen_s, &gen) || gen < 1) {
      Serial.println("PG2 ERR code=BAD_RECOVER detail=gen");
      return;
    }
    strncpy(g_recovery_nonce, nonce, 32);
    g_recovery_nonce[32] = '\0';
    g_recovery_gen = static_cast<uint32_t>(gen);
    g_has_recovery = true;
    g_state = DeviceState::RECOVERY;
    g_buttons.disarm_approve_and_hold();
    if (g_display_alive) {
      g_display.render_lines("RECOVERY REQUEST", "Hold BTN4 (2 sec)", "to clear STOP lock", "Past grants stay OFF");
    }
#else
    Serial.println("PG2 ERR code=KEY_MISMATCH detail=role");
#endif
  } else if (strncmp(line, "PG2 PING ", 9) == 0) {
    char seq[16] = "0";
    extract_kv(line, "seq", seq, sizeof(seq));
    Serial.printf("PG2 PONG seq=%s stopped=%d display=%s state=%s\n",
                  seq, g_stopped ? 1 : 0, current_display_str(), state_name(g_state));
  } else {
    Serial.println("PG2 ERR code=UNKNOWN_VERB detail=ignored");
  }
}

#if defined(PG_ROLE_DIAGNOSTICS)
static void run_i2c_scan() {
  Wire.begin(PG_PIN_SDA, PG_PIN_SCL);
  Wire.setClock(100000);
  Serial.println("[DIAG] Scanning I2C bus at 100 kHz (SDA=21, SCL=22)...");
  uint8_t found = 0;
  uint8_t first_addr = PG_OLED_ADDR_7BIT;
  for (uint8_t addr = 1; addr < 127; ++addr) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) {
      Serial.printf("[DIAG] I2C device found at 7-bit address: 0x%02X\n", addr);
      if (found == 0) first_addr = addr;
      ++found;
    }
  }
  if (found == 0) {
    Serial.println("[DIAG] No I2C OLED detected! Check 3V3/GND/SDA=21/SCL=22 wiring.");
    g_display_alive = false;
  } else {
    g_display_alive = g_display.begin_and_probe(first_addr);
    Serial.printf("[DIAG] OLED initialized at 0x%02X (8-bit U8g2=0x%02X) alive=%d\n",
                  first_addr, static_cast<unsigned>(first_addr << 1), g_display_alive ? 1 : 0);
    g_display.render_diagnostic_pattern(first_addr, 0);
  }
}
#endif

void setup() {
  Serial.begin(115200);
  delay(200);

  snprintf(g_boot_id, sizeof(g_boot_id), "b%06lx", static_cast<unsigned long>(esp_random() & 0xFFFFFF));

#if !defined(PG_ROLE_IDENTITY_TEST)
  pinMode(PG_PIN_BTN_APPROVE, INPUT_PULLUP);
  pinMode(PG_PIN_BTN_REJECT, INPUT_PULLUP);
  pinMode(PG_PIN_BTN_STOP, INPUT_PULLUP);
  pinMode(PG_PIN_BTN_DETAILS, INPUT_PULLUP);
#endif
  bool boot_pressed[4];
  read_buttons(boot_pressed);
  g_buttons.init_boot(boot_pressed, millis());

  bool nvs_stopped = false;
  g_keystore.begin_and_load(&g_key_ok, &nvs_stopped, &g_stop_gen, g_stop_event_id);
  if (!g_key_ok) {
    g_stopped = true;
    g_state = DeviceState::FAULT;
    Serial.println("PG2 ERR code=KEYSTORE_FAULT detail=locked");
  } else {
    g_stopped = nvs_stopped;
    g_state = g_stopped ? DeviceState::STOPPED : DeviceState::READY;
  }

#if defined(PG_ROLE_DIAGNOSTICS)
  Serial.println("[DIAG] PayGuard Diagnostics (NO SIGNING ENABLED)");
  run_i2c_scan();
  g_diag_switch_ms = millis();
#elif defined(PG_ROLE_TERMINAL)
  g_display_alive = g_display.begin_and_probe(PG_OLED_ADDR_7BIT);
  show_idle_screen();
#endif

  send_ready();
  g_last_ready_ms = millis();
}

void loop() {
  uint32_t now_ms = millis();

  // 1. Drain serial bytes non-blockingly.
  while (Serial.available() > 0) {
    uint8_t b = static_cast<uint8_t>(Serial.read());
    size_t line_len = 0;
    bool oversized = false;
    if (g_reassembler.feed(b, g_line_buf, sizeof(g_line_buf), &line_len, &oversized)) {
      handle_frame(g_line_buf);
    } else if (oversized) {
      Serial.println("PG2 ERR code=FRAME_INVALID detail=oversized_or_ctrl");
    }
  }

  // 2. Periodic READY announcement until HELLO completes.
  if (!g_hello_done && (now_ms - g_last_ready_ms) >= 1000) {
    g_last_ready_ms = now_ms;
    send_ready();
  }

  // 3. Periodic STOPPED retransmit until host sends STOP_ACK.
  if (g_stopped && g_last_stop_tx_ms != UINT32_MAX && (now_ms - g_last_stop_tx_ms) >= 2000) {
    g_last_stop_tx_ms = now_ms;
    send_stopped("device");
  }

#if defined(PG_ROLE_DIAGNOSTICS)
  if ((now_ms - g_diag_switch_ms) >= 4000 && g_display_alive) {
    g_diag_switch_ms = now_ms;
    ++g_diag_step;
    g_display.render_diagnostic_pattern(g_display.address_7bit(), g_diag_step);
  }
#endif

#if defined(PG_ROLE_TERMINAL)
  // 4. Periodic I2C display health check (Stop remains active even on display fault!).
  if ((now_ms - g_last_i2c_probe_ms) >= 1500) {
    g_last_i2c_probe_ms = now_ms;
    bool was_alive = g_display_alive;
    g_display_alive = g_display.check_i2c_alive();
    if (was_alive && !g_display_alive) {
      g_has_pending = false;
      if (!g_stopped) g_state = DeviceState::FAULT;
      Serial.println("PG2 ERR code=DISPLAY_FAULT detail=i2c_lost");
    }
  }

  // 5. Local monotonic review deadline check.
  if (g_has_pending && static_cast<int32_t>(now_ms - g_pending_deadline_ms) >= 0) {
    g_has_pending = false;
    g_state = g_stopped ? DeviceState::STOPPED : DeviceState::READY;
    Serial.printf("PG2 EXPIRED id=%s digest=%s\n", g_pending.id, g_pending_digest);
    show_idle_screen();
  }
#endif

  // 6. Button handling (Stop > Reject > Details Hold > Details > Approve).
  bool pressed[4];
  read_buttons(pressed);
  ButtonEvent ev = g_buttons.update(pressed, now_ms);

#if defined(PG_ROLE_DIAGNOSTICS)
  if (ev == ButtonEvent::STOP_PRESSED) Serial.println("[DIAG] BTN3 STOP (GPIO25) pressed");
  if (ev == ButtonEvent::REJECT_PRESSED) Serial.println("[DIAG] BTN2 REJECT (GPIO19) pressed");
  if (ev == ButtonEvent::DETAILS_PRESSED) {
    Serial.println("[DIAG] BTN4 DETAILS (GPIO26) pressed");
    ++g_diag_step;
    if (g_display_alive) g_display.render_diagnostic_pattern(g_display.address_7bit(), g_diag_step);
  }
  if (ev == ButtonEvent::APPROVE_PRESSED) Serial.println("[DIAG] BTN1 APPROVE (GPIO18) pressed (no signing in diag)");
#elif defined(PG_ROLE_TERMINAL)
  if (ev == ButtonEvent::STOP_PRESSED) {
    latch_stop(g_stop_gen + 1, nullptr, "device");
  } else if (ev == ButtonEvent::REJECT_PRESSED && g_has_pending) {
    char id[68];
    memcpy(id, g_pending.id, sizeof(id));
    g_has_pending = false;
    g_state = g_stopped ? DeviceState::STOPPED : DeviceState::READY;
    Serial.printf("PG2 REJECTED id=%s digest=%s reason=USER_REJECT\n", id, g_pending_digest);
    show_idle_screen();
  } else if (ev == ButtonEvent::DETAILS_HELD_2S && g_has_recovery && g_stopped) {
    char rec[160];
    snprintf(rec, sizeof(rec), "PG2_REC|%s|%lu|%s",
             g_keystore.fingerprint_hex(),
             static_cast<unsigned long>(g_recovery_gen),
             g_recovery_nonce);
    uint8_t sig[64];
    Ed25519::sign(sig, g_keystore.private_key(), g_keystore.public_key(), rec, strlen(rec));
    char sig_hex[129];
    bytes_to_lower_hex(sig, sizeof(sig), sig_hex);
    g_has_recovery = false;
    g_stopped = false;
    g_last_stop_tx_ms = UINT32_MAX;
    g_keystore.persist_stop(false, g_stop_gen, "");
    g_state = DeviceState::READY;
    Serial.printf("PG2 RECOVERED nonce=%s gen=%lu fp=%s sig=%s\n",
                  g_recovery_nonce, static_cast<unsigned long>(g_recovery_gen),
                  g_keystore.fingerprint_hex(), sig_hex);
    show_idle_screen();
  } else if (ev == ButtonEvent::DETAILS_PRESSED) {
    if (g_has_pending) {
      g_page_idx = static_cast<uint8_t>((g_page_idx + 1) % 3);
      if (g_pages_viewed < 3 && g_page_idx + 1 > g_pages_viewed) {
        g_pages_viewed = g_page_idx + 1;
      }
      show_pending_page();
      Serial.printf("PG2 DISPLAYED id=%s digest=%s pages=3 pages_viewed=%u\n",
                    g_pending.id, g_pending_digest, g_pages_viewed);
    } else if (g_display_alive) {
      char fp1[26], fp2[26];
      snprintf(fp1, sizeof(fp1), "FP:%.20s", g_keystore.fingerprint_hex());
      snprintf(fp2, sizeof(fp2), "..%.20s", g_keystore.fingerprint_hex() + 20);
      g_display.render_lines("DEVICE IDENTITY", current_role_str(), fp1, fp2);
    }
  } else if (ev == ButtonEvent::APPROVE_PRESSED && g_has_pending) {
    bool expired = static_cast<int32_t>(now_ms - g_pending_deadline_ms) >= 0;
    if (expired) {
      g_has_pending = false;
      g_state = DeviceState::READY;
      Serial.printf("PG2 EXPIRED id=%s digest=%s\n", g_pending.id, g_pending_digest);
      show_idle_screen();
    } else if (can_approve(g_state, display_allows_signing(), g_stopped, g_pages_viewed, 3)) {
      uint8_t sig[64];
      Ed25519::sign(sig, g_keystore.private_key(), g_keystore.public_key(), g_pending.raw, g_pending.raw_len);
      char sig_hex[129];
      bytes_to_lower_hex(sig, sizeof(sig), sig_hex);
      char id[68];
      memcpy(id, g_pending.id, sizeof(id));
      g_has_pending = false;
      g_state = DeviceState::SIGNED_AWAITING;
      if (g_display_alive) {
        g_display.render_lines("Signed · checking", "Awaiting Pi ledger", "Do not unplug USB", id);
      }
      Serial.printf("PG2 SIGNED id=%s digest=%s sig=%s\n", id, g_pending_digest, sig_hex);
    }
  }
#endif
}
