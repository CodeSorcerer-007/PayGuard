// PayGuard ESP32 A Standalone Sketch (payguard_esp32_a.ino)
// Target: Classic ESP32 DevKit V1 (Single-side wiring layout)
//   OLED:  VCC=3V3, GND=GND, SDA=GPIO21 (D21), SCL=GPIO22 (D22)
//   BTNs:  APPROVE=GPIO18 (D18), REJECT=GPIO19 (D19),
//          STOP=GPIO23 (D23), DETAILS=GPIO4 (D4)  [all active LOW -> GND]

#include <Arduino.h>
#include <Ed25519.h>
#include <Preferences.h>
#include <SHA256.h>
#include <U8g2lib.h>
#include <Wire.h>
#include <bootloader_random.h>
#include <esp_system.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

// ===================== USER CONFIG (ESP32 A) =====================
#define PG_FW_VERSION         "0.1.0"

// Step 1: keep PG_MODE_DIAGNOSTICS=1 and PG_DISPLAY_CONFIRMED=0.
// Step 2: after visual OLED + 4-button check passes, set:
//         PG_MODE_DIAGNOSTICS=0, PG_DISPLAY_CONFIRMED=1
#define PG_MODE_DIAGNOSTICS   0
#define PG_DISPLAY_CONFIRMED  1

// OLED controller: 1=SSD1306_128X64, 2=SH1106_128X64, 3=SSD1309_128X64
#define PG_OLED_CONTROLLER    1
// 7-bit I2C address printed by diagnostics scan (usually 0x3C or 0x3D)
#define PG_OLED_ADDR_7BIT     0x3C

// Single-side header pin map
#define PG_PIN_SDA            21   // D21
#define PG_PIN_SCL            22   // D22
#define PG_PIN_BTN_APPROVE    18   // D18
#define PG_PIN_BTN_REJECT     19   // D19
#define PG_PIN_BTN_STOP       23   // D23 (remapped from GPIO25)
#define PG_PIN_BTN_DETAILS    4    // D4  (remapped from GPIO26)
// =================================================================

namespace pg2 {

constexpr size_t MAX_FRAME_LEN = 1024;
constexpr size_t MAX_FIELD_LEN = 96;
constexpr size_t FIELD_COUNT = 23;

enum class ConsentMode : uint8_t { LIMIT = 0, EXACT = 1 };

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

enum class ButtonId : uint8_t { APPROVE = 0, REJECT = 1, STOP = 2, DETAILS = 3 };

enum class ButtonEvent : uint8_t {
  NONE = 0,
  STOP_PRESSED,
  REJECT_PRESSED,
  DETAILS_PRESSED,
  DETAILS_HELD_2S,
  APPROVE_PRESSED,
};

struct Payload {
  ConsentMode mode;
  char environment[20];
  char key_fingerprint[65];
  char owner[36];
  char agent[36];
  char id[68];
  char nonce[68];
  uint32_t generation;
  char purpose[20];
  char seller[68];
  char destination_ref[68];
  char origin[12];
  char destination[12];
  char travel_date[10];
  uint32_t passengers;
  char currency[6];
  uint64_t amount_paise;
  uint32_t uses;
  char quote_sha256[65];
  uint64_t issued_at;
  uint64_t review_by;
  uint64_t expires_at;
  char raw[MAX_FRAME_LEN + 1];
  size_t raw_len;
};

static const char* state_name(DeviceState s) {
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

static bool can_approve(DeviceState s, bool display_healthy, bool stopped, uint8_t pages_viewed, uint8_t pages_total) {
  if (stopped || !display_healthy) return false;
  return s == DeviceState::REVIEWING && pages_viewed >= pages_total;
}

static bool is_alpha_upper(char c) { return c >= 'A' && c <= 'Z'; }
static bool is_digit(char c) { return c >= '0' && c <= '9'; }
static bool is_alnum_ascii(char c) {
  return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9');
}

static bool is_lower_hex(const char* s, size_t expected_len) {
  if (!s) return false;
  size_t n = strlen(s);
  if (n != expected_len) return false;
  for (size_t i = 0; i < n; ++i) {
    char c = s[i];
    if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
  }
  return true;
}

static bool is_canonical_uint(const char* s) {
  if (!s || s[0] == '\0') return false;
  if (s[0] == '0' && s[1] != '\0') return false;
  for (size_t i = 0; s[i] != '\0'; ++i) {
    if (!is_digit(s[i])) return false;
  }
  return true;
}

static bool parse_uint64_strict(const char* s, uint64_t* out) {
  if (!is_canonical_uint(s) || !out) return false;
  uint64_t val = 0;
  for (size_t i = 0; s[i] != '\0'; ++i) {
    uint64_t d = static_cast<uint64_t>(s[i] - '0');
    if (val > (UINT64_MAX - d) / 10) return false;
    val = val * 10 + d;
  }
  *out = val;
  return true;
}

static bool is_valid_id(const char* s, size_t max_len) {
  if (!s) return false;
  size_t n = strlen(s);
  if (n == 0 || n > max_len) return false;
  for (size_t i = 0; i < n; ++i) {
    char c = s[i];
    if (!(is_alnum_ascii(c) || c == '_' || c == '-')) return false;
  }
  return true;
}

static bool is_valid_env(const char* s) {
  if (!s) return false;
  size_t n = strlen(s);
  if (n == 0 || n > 16) return false;
  for (size_t i = 0; i < n; ++i) {
    char c = s[i];
    if (!((c >= 'a' && c <= 'z') || is_digit(c) || c == '_' || c == '-')) return false;
  }
  return true;
}

static bool is_valid_upper_code(const char* s, size_t min_len, size_t max_len) {
  if (!s) return false;
  size_t n = strlen(s);
  if (n < min_len || n > max_len) return false;
  for (size_t i = 0; i < n; ++i) {
    char c = s[i];
    if (!(is_alpha_upper(c) || is_digit(c) || c == '_')) return false;
  }
  return true;
}

static bool is_valid_station(const char* s) {
  if (!s) return false;
  size_t n = strlen(s);
  if (n < 2 || n > 8) return false;
  for (size_t i = 0; i < n; ++i) {
    if (!is_alpha_upper(s[i])) return false;
  }
  return true;
}

static bool is_leap_year(int y) {
  return (y % 4 == 0 && y % 100 != 0) || (y % 400 == 0);
}

static bool is_valid_date_yyyymmdd(const char* s) {
  if (!s || strlen(s) != 8) return false;
  for (int i = 0; i < 8; ++i) {
    if (!is_digit(s[i])) return false;
  }
  int y = (s[0] - '0') * 1000 + (s[1] - '0') * 100 + (s[2] - '0') * 10 + (s[3] - '0');
  int m = (s[4] - '0') * 10 + (s[5] - '0');
  int d = (s[6] - '0') * 10 + (s[7] - '0');
  if (y < 2000 || y > 2100 || m < 1 || m > 12 || d < 1) return false;
  static const int days[12] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
  int max_d = days[m - 1];
  if (m == 2 && is_leap_year(y)) max_d = 29;
  return d <= max_d;
}

static bool is_printable_ascii_no_space(const char* s) {
  if (!s) return false;
  for (size_t i = 0; s[i] != '\0'; ++i) {
    unsigned char c = static_cast<unsigned char>(s[i]);
    if (c < 0x21 || c > 0x7E) return false;
  }
  return true;
}

static bool copy_str(char* dst, size_t cap, const char* src) {
  size_t n = strlen(src);
  if (n >= cap) return false;
  memcpy(dst, src, n + 1);
  return true;
}

static bool parse_payload(const char* ascii, Payload* out) {
  if (!ascii || !out) return false;
  size_t len = strlen(ascii);
  if (len == 0 || len > MAX_FRAME_LEN) return false;
  if (!is_printable_ascii_no_space(ascii)) return false;

  memset(out, 0, sizeof(Payload));
  memcpy(out->raw, ascii, len + 1);
  out->raw_len = len;

  const char* starts[FIELD_COUNT];
  size_t lens[FIELD_COUNT];
  size_t count = 0;
  const char* p = ascii;
  const char* start = ascii;
  while (true) {
    if (*p == '|' || *p == '\0') {
      if (count >= FIELD_COUNT) return false;
      starts[count] = start;
      lens[count] = static_cast<size_t>(p - start);
      if (lens[count] >= MAX_FIELD_LEN) return false;
      ++count;
      if (*p == '\0') break;
      start = p + 1;
    }
    ++p;
  }
  if (count != FIELD_COUNT) return false;

  char fields[FIELD_COUNT][MAX_FIELD_LEN];
  for (size_t i = 0; i < FIELD_COUNT; ++i) {
    memcpy(fields[i], starts[i], lens[i]);
    fields[i][lens[i]] = '\0';
  }

  if (strcmp(fields[0], "PG2") != 0) return false;
  if (strcmp(fields[1], "LIMIT") == 0) {
    out->mode = ConsentMode::LIMIT;
  } else if (strcmp(fields[1], "EXACT") == 0) {
    out->mode = ConsentMode::EXACT;
  } else {
    return false;
  }
  if (!is_valid_env(fields[2])) return false;
  if (!is_lower_hex(fields[3], 64)) return false;
  if (!is_valid_id(fields[4], 32) || !is_valid_id(fields[5], 32)) return false;
  if (!is_valid_id(fields[6], 64) || !is_valid_id(fields[7], 64)) return false;

  uint64_t gen = 0, pax = 0, amt = 0, uses = 0, issued = 0, review = 0, expires = 0;
  if (!parse_uint64_strict(fields[8], &gen) || gen < 1 || gen > UINT32_MAX) return false;
  if (!is_valid_upper_code(fields[9], 2, 16)) return false;
  if (!is_valid_id(fields[10], 64) || !is_valid_id(fields[11], 64)) return false;
  if (!is_valid_station(fields[12]) || !is_valid_station(fields[13])) return false;
  if (!is_valid_date_yyyymmdd(fields[14])) return false;
  if (!parse_uint64_strict(fields[15], &pax) || pax < 1 || pax > 50) return false;
  if (strcmp(fields[16], "INR") != 0) return false;
  if (!parse_uint64_strict(fields[17], &amt) || amt < 1 || amt > 10000000000ULL) return false;
  if (!parse_uint64_strict(fields[18], &uses) || uses < 1 || uses > 100) return false;

  if (out->mode == ConsentMode::LIMIT) {
    if (strcmp(fields[19], "-") != 0) return false;
  } else {
    if (!is_lower_hex(fields[19], 64)) return false;
    if (uses != 1) return false;
  }

  if (!parse_uint64_strict(fields[20], &issued)) return false;
  if (!parse_uint64_strict(fields[21], &review)) return false;
  if (!parse_uint64_strict(fields[22], &expires)) return false;
  if (review < issued || expires < review) return false;

  out->generation = static_cast<uint32_t>(gen);
  out->passengers = static_cast<uint32_t>(pax);
  out->amount_paise = amt;
  out->uses = static_cast<uint32_t>(uses);
  out->issued_at = issued;
  out->review_by = review;
  out->expires_at = expires;

  return copy_str(out->environment, sizeof(out->environment), fields[2]) &&
         copy_str(out->key_fingerprint, sizeof(out->key_fingerprint), fields[3]) &&
         copy_str(out->owner, sizeof(out->owner), fields[4]) &&
         copy_str(out->agent, sizeof(out->agent), fields[5]) &&
         copy_str(out->id, sizeof(out->id), fields[6]) &&
         copy_str(out->nonce, sizeof(out->nonce), fields[7]) &&
         copy_str(out->purpose, sizeof(out->purpose), fields[9]) &&
         copy_str(out->seller, sizeof(out->seller), fields[10]) &&
         copy_str(out->destination_ref, sizeof(out->destination_ref), fields[11]) &&
         copy_str(out->origin, sizeof(out->origin), fields[12]) &&
         copy_str(out->destination, sizeof(out->destination), fields[13]) &&
         copy_str(out->travel_date, sizeof(out->travel_date), fields[14]) &&
         copy_str(out->currency, sizeof(out->currency), fields[16]) &&
         copy_str(out->quote_sha256, sizeof(out->quote_sha256), fields[19]);
}

static void bytes_to_lower_hex(const uint8_t* in, size_t len, char* out) {
  static const char* kHex = "0123456789abcdef";
  for (size_t i = 0; i < len; ++i) {
    out[i * 2] = kHex[(in[i] >> 4) & 0x0F];
    out[i * 2 + 1] = kHex[in[i] & 0x0F];
  }
  out[len * 2] = '\0';
}

static bool extract_kv(const char* line, const char* key, char* out, size_t out_cap) {
  if (!line || !key || !out || out_cap == 0) return false;
  size_t klen = strlen(key);
  const char* p = line;
  while (*p != '\0') {
    while (*p == ' ') ++p;
    if (*p == '\0') break;
    const char* tok_start = p;
    while (*p != ' ' && *p != '\0') ++p;
    size_t tok_len = static_cast<size_t>(p - tok_start);
    if (tok_len > klen + 1 && strncmp(tok_start, key, klen) == 0 && tok_start[klen] == '=') {
      size_t vlen = tok_len - klen - 1;
      if (vlen >= out_cap) return false;
      memcpy(out, tok_start + klen + 1, vlen);
      out[vlen] = '\0';
      return true;
    }
  }
  return false;
}

class LineReassembler {
 public:
  LineReassembler() : len_(0), discarding_(false) {}

  bool feed(uint8_t b, char* out_buf, size_t out_cap, size_t* out_len, bool* oversized_error) {
    if (oversized_error) *oversized_error = false;
    if (b == 0x0A) {
      if (discarding_) {
        discarding_ = false;
        len_ = 0;
        if (oversized_error) *oversized_error = true;
        return false;
      }
      size_t final_len = len_;
      if (final_len > 0 && buf_[final_len - 1] == '\r') --final_len;
      for (size_t i = 0; i < final_len; ++i) {
        if (buf_[i] == '\r' || buf_[i] == '\0') {
          len_ = 0;
          if (oversized_error) *oversized_error = true;
          return false;
        }
      }
      buf_[final_len] = '\0';
      len_ = 0;
      if (final_len + 1 > out_cap) {
        if (oversized_error) *oversized_error = true;
        return false;
      }
      memcpy(out_buf, buf_, final_len + 1);
      if (out_len) *out_len = final_len;
      return true;
    }
    if (discarding_) return false;
    if (len_ >= MAX_FRAME_LEN) {
      len_ = 0;
      discarding_ = true;
      return false;
    }
    buf_[len_++] = static_cast<char>(b);
    return false;
  }

 private:
  char buf_[MAX_FRAME_LEN + 1];
  size_t len_;
  bool discarding_;
};

static void format_inr_ascii(uint64_t paise, char* out, size_t out_cap) {
  uint64_t rupees = paise / 100ULL;
  uint64_t rem = paise % 100ULL;
  char raw[24];
  snprintf(raw, sizeof(raw), "%llu", static_cast<unsigned long long>(rupees));
  size_t len = strlen(raw);
  char grouped[36];
  size_t gi = 0;
  if (len <= 3) {
    memcpy(grouped, raw, len + 1);
  } else {
    size_t lead = len - 3;
    for (size_t i = 0; i < lead; ++i) {
      grouped[gi++] = raw[i];
      size_t left = lead - i - 1;
      if (left > 0 && left % 2 == 0) grouped[gi++] = ',';
    }
    grouped[gi++] = ',';
    memcpy(grouped + gi, raw + lead, 3);
    gi += 3;
    grouped[gi] = '\0';
  }
  snprintf(out, out_cap, "INR %s.%02llu", grouped, static_cast<unsigned long long>(rem));
}

static void format_ist_short(uint64_t utc_epoch, char* out, size_t out_cap) {
  uint64_t ist = utc_epoch + 19800ULL;  // UTC+05:30
  uint64_t secs_in_day = ist % 86400ULL;
  uint64_t days = ist / 86400ULL;
  unsigned hh = static_cast<unsigned>(secs_in_day / 3600ULL);
  unsigned mm = static_cast<unsigned>((secs_in_day % 3600ULL) / 60ULL);
  int64_t z = static_cast<int64_t>(days) + 719468;
  int64_t era = (z >= 0 ? z : z - 146096) / 146097;
  uint64_t doe = static_cast<uint64_t>(z - era * 146097);
  uint64_t yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
  int64_t y = static_cast<int64_t>(yoe) + era * 400;
  uint64_t doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
  uint64_t mp = (5 * doy + 2) / 153;
  uint64_t d = doy - (153 * mp + 2) / 5 + 1;
  uint64_t m = mp < 10 ? mp + 3 : mp - 9;
  y += (m <= 2);
  snprintf(out, out_cap, "%04lld-%02llu-%02llu %02u:%02u IST",
           static_cast<long long>(y), static_cast<unsigned long long>(m),
           static_cast<unsigned long long>(d), hh, mm);
}

static void format_review_page(const Payload& p, uint8_t page_index, char lines[4][26]) {
  for (int i = 0; i < 4; ++i) lines[i][0] = '\0';
  const char* mode_s = (p.mode == ConsentMode::LIMIT) ? "LIMIT" : "EXACT";
  char amt[32];
  format_inr_ascii(p.amount_paise, amt, sizeof(amt));
  char exp[28];
  format_ist_short(p.expires_at, exp, sizeof(exp));

  if (page_index == 0) {
    snprintf(lines[0], 26, "%s 1/3 %s", mode_s, p.purpose);
    snprintf(lines[1], 26, "%s", amt);
    snprintf(lines[2], 26, "TO:%s", p.seller);
    snprintf(lines[3], 26, "%s->%s", p.origin, p.destination);
  } else if (page_index == 1) {
    snprintf(lines[0], 26, "%s 2/3 DETAILS", mode_s);
    snprintf(lines[1], 26, "DATE:%s", p.travel_date);
    snprintf(lines[2], 26, "PAX:%u USES:%u", p.passengers, p.uses);
    snprintf(lines[3], 26, "%.21s", exp);
  } else {
    snprintf(lines[0], 26, "%s 3/3 VERIFY", mode_s);
    snprintf(lines[1], 26, "AGT:%s G%u", p.agent, p.generation);
    if (p.mode == ConsentMode::EXACT) {
      snprintf(lines[2], 26, "QH:%.12s", p.quote_sha256);
    } else {
      snprintf(lines[2], 26, "DEST:%s", p.destination_ref);
    }
    snprintf(lines[3], 26, "ID:%.8s FP:%.6s", p.id, p.key_fingerprint);
  }
}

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

  void init_boot(const bool pressed[4], uint32_t now_ms) {
    for (int i = 0; i < 4; ++i) {
      raw_down_[i] = pressed[i];
      stable_down_[i] = pressed[i];
      last_edge_ms_[i] = now_ms;
      armed_for_fresh_press_[i] = !pressed[i];
      down_since_ms_[i] = pressed[i] ? now_ms : 0;
      hold_emitted_[i] = pressed[i];
    }
  }

  void disarm_approve_and_hold() {
    armed_for_fresh_press_[static_cast<int>(ButtonId::APPROVE)] =
        !stable_down_[static_cast<int>(ButtonId::APPROVE)];
    hold_emitted_[static_cast<int>(ButtonId::DETAILS)] =
        stable_down_[static_cast<int>(ButtonId::DETAILS)];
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
          if (armed_for_fresh_press_[i]) rising_edge[i] = true;
        } else {
          armed_for_fresh_press_[i] = true;
          hold_emitted_[i] = false;
        }
      }
    }

    int down_count = 0;
    for (int i = 0; i < 4; ++i) {
      if (stable_down_[i]) ++down_count;
    }
    if (rising_edge[static_cast<int>(ButtonId::STOP)]) {
      armed_for_fresh_press_[static_cast<int>(ButtonId::STOP)] = false;
      return ButtonEvent::STOP_PRESSED;
    }
    if (rising_edge[static_cast<int>(ButtonId::REJECT)]) {
      armed_for_fresh_press_[static_cast<int>(ButtonId::REJECT)] = false;
      return ButtonEvent::REJECT_PRESSED;
    }
    if (down_count > 1) return ButtonEvent::NONE;

    const int d_idx = static_cast<int>(ButtonId::DETAILS);
    if (stable_down_[d_idx] && armed_for_fresh_press_[d_idx] && !hold_emitted_[d_idx]) {
      if ((now_ms - down_since_ms_[d_idx]) >= hold_recover_ms_) {
        hold_emitted_[d_idx] = true;
        return ButtonEvent::DETAILS_HELD_2S;
      }
    }
    if (rising_edge[d_idx]) return ButtonEvent::DETAILS_PRESSED;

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

class KeyStore {
 public:
  bool begin_and_load(bool* key_ok_out, bool* stopped_out, uint32_t* stop_gen_out, char stop_event_id_out[36]) {
    ready_ = false;
    *key_ok_out = false;
    *stopped_out = true;
    *stop_gen_out = 0;
    stop_event_id_out[0] = '\0';

    if (!prefs_.begin("payguard_pg2", false)) return false;

    size_t existing_len = prefs_.getBytesLength("ed25519_seed");
    if (existing_len == sizeof(sk_)) {
      if (prefs_.getBytes("ed25519_seed", sk_, sizeof(sk_)) != sizeof(sk_)) return false;
    } else if (existing_len == 0) {
      bootloader_random_enable();
      esp_fill_random(sk_, sizeof(sk_));
      bootloader_random_disable();
      uint8_t acc = 0;
      for (size_t i = 0; i < sizeof(sk_); ++i) acc |= sk_[i];
      if (acc == 0) return false;
      if (prefs_.putBytes("ed25519_seed", sk_, sizeof(sk_)) != sizeof(sk_)) return false;
    } else {
      return false;
    }

    Ed25519::derivePublicKey(pk_, sk_);
    bytes_to_lower_hex(pk_, sizeof(pk_), pk_hex_);

    SHA256 sha;
    uint8_t digest[32];
    sha.reset();
    sha.update(pk_, sizeof(pk_));
    sha.finalize(digest, sizeof(digest));
    bytes_to_lower_hex(digest, sizeof(digest), fp_hex_);

    *stopped_out = prefs_.getBool("stopped", false);
    *stop_gen_out = prefs_.getUInt("stop_gen", 0);
    String ev = prefs_.getString("stop_ev_id", "");
    strncpy(stop_event_id_out, ev.c_str(), 35);
    stop_event_id_out[35] = '\0';

    ready_ = true;
    *key_ok_out = true;
    return true;
  }

  bool persist_stop(bool stopped, uint32_t gen, const char* event_id) {
    if (!ready_) return false;
    prefs_.putBool("stopped", stopped);
    prefs_.putUInt("stop_gen", gen);
    prefs_.putString("stop_ev_id", event_id ? event_id : "");
    return prefs_.getBool("stopped", !stopped) == stopped;
  }

  const uint8_t* private_key() const { return sk_; }
  const uint8_t* public_key() const { return pk_; }
  const char* pubkey_hex() const { return pk_hex_; }
  const char* fingerprint_hex() const { return fp_hex_; }

 private:
  bool ready_ = false;
  uint8_t sk_[32] = {0};
  uint8_t pk_[32] = {0};
  char pk_hex_[65] = {0};
  char fp_hex_[65] = {0};
  Preferences prefs_;
};

class DisplayDriver {
 public:
  DisplayDriver() : u8g2_(U8G2_R0, U8X8_PIN_NONE) {}

  bool begin_and_probe(uint8_t addr_7bit) {
    addr7_ = addr_7bit;
    Wire.begin(PG_PIN_SDA, PG_PIN_SCL);
    Wire.setClock(100000);
    alive_ = check_i2c_alive();
    if (!alive_) return false;
    u8g2_.setI2CAddress(static_cast<uint8_t>(addr7_ << 1));
    u8g2_.begin();
    u8g2_.setFont(u8g2_font_6x12_tf);
    return true;
  }

  bool check_i2c_alive() {
    Wire.beginTransmission(addr7_);
    alive_ = (Wire.endTransmission() == 0);
    return alive_;
  }

  void render_lines(const char* l0, const char* l1, const char* l2, const char* l3) {
    if (!alive_) return;
    auto pick_font = [&](const char* s) {
      if (s && strlen(s) > 20) u8g2_.setFont(u8g2_font_5x8_tf);
      else u8g2_.setFont(u8g2_font_6x12_tf);
    };
    u8g2_.clearBuffer();
    pick_font(l0);
    u8g2_.drawStr(1, 12, l0 ? l0 : "");
    u8g2_.drawHLine(0, 15, 128);
    pick_font(l1);
    u8g2_.drawStr(1, 30, l1 ? l1 : "");
    pick_font(l2);
    u8g2_.drawStr(1, 45, l2 ? l2 : "");
    pick_font(l3);
    u8g2_.drawStr(1, 60, l3 ? l3 : "");
    u8g2_.sendBuffer();
  }

  void render_diagnostic_pattern(uint8_t addr_7bit, uint8_t step) {
    if (!alive_) return;
    u8g2_.clearBuffer();
    u8g2_.setFont(u8g2_font_5x8_tf);
    if (step % 3 == 0) {
      u8g2_.drawFrame(0, 0, 128, 64);
      u8g2_.drawStr(3, 9, "TL");
      u8g2_.drawStr(114, 9, "TR");
      u8g2_.drawStr(3, 61, "BL");
      u8g2_.drawStr(114, 61, "BR");
      char hdr[28];
      snprintf(hdr, sizeof(hdr), "OLED 0x%02X OK?", addr_7bit);
      u8g2_.drawStr(26, 26, hdr);
      u8g2_.drawStr(26, 38, "INR 799.99");
      u8g2_.drawStr(12, 50, "redbus_demo_long_id");
    } else if (step % 3 == 1) {
      for (int y = 0; y < 64; y += 2) u8g2_.drawHLine(0, y, 128);
      u8g2_.setDrawColor(0);
      u8g2_.drawBox(18, 22, 92, 20);
      u8g2_.setDrawColor(1);
      u8g2_.drawStr(24, 35, "ALT ROWS CHECK");
    } else {
      u8g2_.drawFrame(0, 0, 128, 64);
      u8g2_.drawStr(6, 16, "BUTTON TEST MODE");
      u8g2_.drawStr(6, 30, "NO SIGNING ENABLED");
      u8g2_.drawStr(6, 44, "G18=OK G19=NO");
      u8g2_.drawStr(6, 56, "G23=STOP G4=DTL");
    }
    u8g2_.sendBuffer();
  }

  bool healthy() const { return alive_; }
  uint8_t address_7bit() const { return addr7_; }

 private:
  uint8_t addr7_ = PG_OLED_ADDR_7BIT;
  bool alive_ = false;
#if PG_OLED_CONTROLLER == 2
  U8G2_SH1106_128X64_NONAME_F_HW_I2C u8g2_;
#elif PG_OLED_CONTROLLER == 3
  U8G2_SSD1309_128X64_NONAME0_F_HW_I2C u8g2_;
#else
  U8G2_SSD1306_128X64_NONAME_F_HW_I2C u8g2_;
#endif
};

// ---------------- Global State (ESP32 A) ----------------
static KeyStore g_keystore;
static ButtonController g_buttons(30, 2000);
static LineReassembler g_reassembler;
static DisplayDriver g_display;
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

static bool g_display_alive = false;
static uint32_t g_last_i2c_probe_ms = 0;
static uint8_t g_diag_step = 0;
static uint32_t g_diag_switch_ms = 0;

static void read_buttons(bool pressed[4]) {
  pressed[0] = (digitalRead(PG_PIN_BTN_APPROVE) == LOW);
  pressed[1] = (digitalRead(PG_PIN_BTN_REJECT) == LOW);
  pressed[2] = (digitalRead(PG_PIN_BTN_STOP) == LOW);
  pressed[3] = (digitalRead(PG_PIN_BTN_DETAILS) == LOW);
}

static const char* current_role_str() {
#if PG_MODE_DIAGNOSTICS == 1
  return "diagnostics";
#else
  return "terminal";
#endif
}

static const char* current_display_str() {
#if PG_MODE_DIAGNOSTICS == 1
  return g_display_alive ? "diag" : "fault";
#else
  if (!g_display_alive) return "fault";
  return (PG_DISPLAY_CONFIRMED == 1) ? "ok" : "unverified";
#endif
}

static bool display_allows_signing() {
#if (PG_MODE_DIAGNOSTICS == 0) && (PG_DISPLAY_CONFIRMED == 1)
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
      current_role_str(), PG_FW_VERSION, g_keystore.pubkey_hex(),
      g_keystore.fingerprint_hex(), g_stopped ? 1 : 0, current_display_str(), g_boot_id);
}

static void send_stopped(const char* source) {
  Serial.printf("PG2 STOPPED event_id=%s gen=%lu latched=1 source=%s\n",
                g_stop_event_id[0] ? g_stop_event_id : "stp_boot",
                static_cast<unsigned long>(g_stop_gen), source);
}

static void show_idle_screen() {
#if PG_MODE_DIAGNOSTICS == 0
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
#if PG_MODE_DIAGNOSTICS == 0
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
    snprintf(g_stop_event_id, sizeof(g_stop_event_id), "stp_%08lx",
             static_cast<unsigned long>(esp_random()));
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
           current_role_str(), PG_FW_VERSION, g_keystore.fingerprint_hex(),
           g_stopped ? 1 : 0, current_display_str(), g_boot_id, challenge);
  uint8_t sig[64];
  Ed25519::sign(sig, g_keystore.private_key(), g_keystore.public_key(), record, strlen(record));
  char sig_hex[129];
  bytes_to_lower_hex(sig, sizeof(sig), sig_hex);

  g_hello_done = true;
  Serial.printf(
      "PG2 IDENTITY challenge=%s role=%s fw=%s fp=%s stopped=%d display=%s boot=%s sig=%s\n",
      challenge, current_role_str(), PG_FW_VERSION, g_keystore.fingerprint_hex(),
      g_stopped ? 1 : 0, current_display_str(), g_boot_id, sig_hex);
  if (!g_stopped && !g_has_pending && g_state == DeviceState::BOOT_CHECK) {
    g_state = DeviceState::READY;
  }
  show_idle_screen();
}

static void handle_present(const char* line) {
  const char* payload_ptr = line + strlen("PG2 PRESENT ");
  Payload p;
  if (!parse_payload(payload_ptr, &p)) {
    Serial.println("PG2 ERR code=INVALID_PAYLOAD detail=parse_failed");
    return;
  }
  char digest[65];
  sha256_hex_of(p.raw, digest);

#if PG_MODE_DIAGNOSTICS == 1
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
  if (strncmp(line, "PG2 ", 4) != 0) return;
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
#if PG_MODE_DIAGNOSTICS == 0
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
    if (g_display_alive) g_display.render_lines(l0, amt, reason, tx_id);
    if (!g_stopped && !g_has_pending) g_state = DeviceState::READY;
#endif
  } else if (strncmp(line, "PG2 STATUS ", 11) == 0) {
#if PG_MODE_DIAGNOSTICS == 0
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
    g_last_stop_tx_ms = UINT32_MAX;
  } else if (strncmp(line, "PG2 RECOVER ", 12) == 0) {
#if PG_MODE_DIAGNOSTICS == 0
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

#if PG_MODE_DIAGNOSTICS == 1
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

}  // namespace pg2

void setup() {
  using namespace pg2;
  Serial.begin(115200);
  delay(200);

  snprintf(g_boot_id, sizeof(g_boot_id), "b%06lx",
           static_cast<unsigned long>(esp_random() & 0xFFFFFF));

  pinMode(PG_PIN_BTN_APPROVE, INPUT_PULLUP);
  pinMode(PG_PIN_BTN_REJECT, INPUT_PULLUP);
  pinMode(PG_PIN_BTN_STOP, INPUT_PULLUP);
  pinMode(PG_PIN_BTN_DETAILS, INPUT_PULLUP);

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

#if PG_MODE_DIAGNOSTICS == 1
  Serial.println("[DIAG] PayGuard Diagnostics (NO SIGNING ENABLED)");
  run_i2c_scan();
  g_diag_switch_ms = millis();
#else
  g_display_alive = g_display.begin_and_probe(PG_OLED_ADDR_7BIT);
  show_idle_screen();
#endif

  send_ready();
  g_last_ready_ms = millis();
}

void loop() {
  using namespace pg2;
  uint32_t now_ms = millis();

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

  if (!g_hello_done && (now_ms - g_last_ready_ms) >= 1000) {
    g_last_ready_ms = now_ms;
    send_ready();
  }

  if (g_stopped && g_last_stop_tx_ms != UINT32_MAX && (now_ms - g_last_stop_tx_ms) >= 2000) {
    g_last_stop_tx_ms = now_ms;
    send_stopped("device");
  }

#if PG_MODE_DIAGNOSTICS == 1
  if ((now_ms - g_diag_switch_ms) >= 4000 && g_display_alive) {
    g_diag_switch_ms = now_ms;
    ++g_diag_step;
    g_display.render_diagnostic_pattern(g_display.address_7bit(), g_diag_step);
  }
#else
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

  if (g_has_pending && static_cast<int32_t>(now_ms - g_pending_deadline_ms) >= 0) {
    g_has_pending = false;
    g_state = g_stopped ? DeviceState::STOPPED : DeviceState::READY;
    Serial.printf("PG2 EXPIRED id=%s digest=%s\n", g_pending.id, g_pending_digest);
    show_idle_screen();
  }
#endif

  bool pressed[4];
  read_buttons(pressed);
  ButtonEvent ev = g_buttons.update(pressed, now_ms);

#if PG_MODE_DIAGNOSTICS == 1
  if (ev == ButtonEvent::STOP_PRESSED)    Serial.println("[DIAG] BTN3 STOP (GPIO23 / D23) pressed");
  if (ev == ButtonEvent::REJECT_PRESSED)  Serial.println("[DIAG] BTN2 REJECT (GPIO19 / D19) pressed");
  if (ev == ButtonEvent::DETAILS_PRESSED) {
    Serial.println("[DIAG] BTN4 DETAILS (GPIO4 / D4) pressed");
    ++g_diag_step;
    if (g_display_alive) g_display.render_diagnostic_pattern(g_display.address_7bit(), g_diag_step);
  }
  if (ev == ButtonEvent::APPROVE_PRESSED) Serial.println("[DIAG] BTN1 APPROVE (GPIO18 / D18) pressed (no signing in diag)");
#else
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
        g_display.render_lines("Signed - checking", "Awaiting Pi ledger", "Do not unplug USB", id);
      }
      Serial.printf("PG2 SIGNED id=%s digest=%s sig=%s\n", id, g_pending_digest, sig_hex);
    }
  }
#endif
}
