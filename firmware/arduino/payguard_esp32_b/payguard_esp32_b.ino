// PayGuard ESP32 B Standalone Sketch (payguard_esp32_b.ino)
// Role: identity_test ONLY (bare board, USB data cable only — no OLED or buttons required).
// Purpose: Generates its own independent Ed25519 identity in NVS so swapping Board B
//          onto Board A's USB cable triggers DEVICE_KEY_MISMATCH and blocks spending.
// NEVER copy Board A's private seed onto Board B. NEVER erase flash/NVS to troubleshoot.

#include <Arduino.h>
#include <Ed25519.h>
#include <Preferences.h>
#include <SHA256.h>
#include <bootloader_random.h>
#include <esp_system.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define PG_FW_VERSION "0.1.0"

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
      if (final_len > 0 && buf_[final_len - 1] == '\r') {
        --final_len;
      }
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

class KeyStore {
 public:
  bool begin_and_load(bool* key_ok_out, bool* stopped_out, uint32_t* stop_gen_out, char stop_event_id_out[36]) {
    ready_ = false;
    *key_ok_out = false;
    *stopped_out = true;  // fail safe to stopped if NVS unavailable
    *stop_gen_out = 0;
    stop_event_id_out[0] = '\0';

    if (!prefs_.begin(kNamespace, false)) return false;

    size_t existing_len = prefs_.getBytesLength(kKeySeed);
    if (existing_len == sizeof(sk_)) {
      size_t read_len = prefs_.getBytes(kKeySeed, sk_, sizeof(sk_));
      if (read_len != sizeof(sk_)) return false;
    } else if (existing_len == 0) {
      if (!generate_and_store_seed()) return false;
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

    *stopped_out = prefs_.getBool(kKeyStopped, false);
    *stop_gen_out = prefs_.getUInt(kKeyStopGen, 0);
    String ev = prefs_.getString(kKeyStopId, "");
    strncpy(stop_event_id_out, ev.c_str(), 35);
    stop_event_id_out[35] = '\0';

    ready_ = true;
    *key_ok_out = true;
    return true;
  }

  bool persist_stop(bool stopped, uint32_t gen, const char* event_id) {
    if (!ready_) return false;
    prefs_.putBool(kKeyStopped, stopped);
    prefs_.putUInt(kKeyStopGen, gen);
    prefs_.putString(kKeyStopId, event_id ? event_id : "");
    return prefs_.getBool(kKeyStopped, !stopped) == stopped;
  }

  const uint8_t* private_key() const { return sk_; }
  const uint8_t* public_key() const { return pk_; }
  const char* pubkey_hex() const { return pk_hex_; }
  const char* fingerprint_hex() const { return fp_hex_; }

 private:
  static constexpr const char* kNamespace = "payguard_pg2";
  static constexpr const char* kKeySeed = "ed25519_seed";
  static constexpr const char* kKeyStopped = "stopped";
  static constexpr const char* kKeyStopGen = "stop_gen";
  static constexpr const char* kKeyStopId = "stop_ev_id";

  bool generate_and_store_seed() {
    bootloader_random_enable();
    esp_fill_random(sk_, sizeof(sk_));
    bootloader_random_disable();

    uint8_t acc = 0;
    for (size_t i = 0; i < sizeof(sk_); ++i) acc |= sk_[i];
    if (acc == 0) return false;

    size_t written = prefs_.putBytes(kKeySeed, sk_, sizeof(sk_));
    return written == sizeof(sk_);
  }

  bool ready_ = false;
  uint8_t sk_[32] = {0};
  uint8_t pk_[32] = {0};
  char pk_hex_[65] = {0};
  char fp_hex_[65] = {0};
  Preferences prefs_;
};

}  // namespace pg2

using namespace pg2;

static KeyStore g_keystore;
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
      "PG2 READY proto=PG2 role=identity_test fw=%s pubkey=%s fp=%s stopped=%d display=none boot=%s\n",
      PG_FW_VERSION,
      g_keystore.pubkey_hex(),
      g_keystore.fingerprint_hex(),
      g_stopped ? 1 : 0,
      g_boot_id);
}

static void send_stopped(const char* source) {
  Serial.printf("PG2 STOPPED event_id=%s gen=%lu latched=1 source=%s\n",
                g_stop_event_id[0] ? g_stop_event_id : "stp_boot",
                static_cast<unsigned long>(g_stop_gen),
                source);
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
  g_state = DeviceState::STOPPED;
  send_stopped(source);
  g_last_stop_tx_ms = millis();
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
  snprintf(record, sizeof(record), "PG2_ID|identity_test|%s|%s|%d|none|%s|%s",
           PG_FW_VERSION,
           g_keystore.fingerprint_hex(),
           g_stopped ? 1 : 0,
           g_boot_id,
           challenge);
  uint8_t sig[64];
  Ed25519::sign(sig, g_keystore.private_key(), g_keystore.public_key(), record, strlen(record));
  char sig_hex[129];
  bytes_to_lower_hex(sig, sizeof(sig), sig_hex);

  g_hello_done = true;
  Serial.printf(
      "PG2 IDENTITY challenge=%s role=identity_test fw=%s fp=%s stopped=%d display=none boot=%s sig=%s\n",
      challenge,
      PG_FW_VERSION,
      g_keystore.fingerprint_hex(),
      g_stopped ? 1 : 0,
      g_boot_id,
      sig_hex);
  if (!g_stopped && g_state == DeviceState::BOOT_CHECK) {
    g_state = DeviceState::READY;
  }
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
  // Board B (identity_test) must NEVER approve or sign payment payloads.
  Serial.printf("PG2 REJECTED id=%s digest=%s reason=KEY_MISMATCH\n", p.id, digest);
}

static void handle_frame(const char* line) {
  if (strncmp(line, "PG2 ", 4) != 0) return;
  if (strncmp(line, "PG2 HELLO ", 10) == 0) {
    handle_hello(line);
  } else if (strncmp(line, "PG2 PRESENT ", 12) == 0) {
    handle_present(line);
  } else if (strncmp(line, "PG2 CANCEL ", 11) == 0 || strncmp(line, "PG2 RESULT ", 11) == 0) {
    // No pending prompts or OLED on identity_test board.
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
    Serial.println("PG2 ERR code=KEY_MISMATCH detail=role");
  } else if (strncmp(line, "PG2 PING ", 9) == 0) {
    char seq[16] = "0";
    extract_kv(line, "seq", seq, sizeof(seq));
    Serial.printf("PG2 PONG seq=%s stopped=%d display=none state=%s\n",
                  seq, g_stopped ? 1 : 0, state_name(g_state));
  } else {
    Serial.println("PG2 ERR code=UNKNOWN_VERB detail=ignored");
  }
}

void setup() {
  Serial.begin(115200);
  delay(200);

  snprintf(g_boot_id, sizeof(g_boot_id), "b%06lx", static_cast<unsigned long>(esp_random() & 0xFFFFFF));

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

  send_ready();
  g_last_ready_ms = millis();
}

void loop() {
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
}
