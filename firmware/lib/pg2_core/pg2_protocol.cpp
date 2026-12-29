#include "pg2_protocol.h"

#include <stdio.h>
#include <string.h>

namespace pg2 {

static bool is_alpha_upper(char c) { return c >= 'A' && c <= 'Z'; }
static bool is_digit(char c) { return c >= '0' && c <= '9'; }
static bool is_alnum_ascii(char c) {
  return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9');
}

bool is_lower_hex(const char* s, size_t expected_len) {
  if (!s) return false;
  size_t n = strlen(s);
  if (n != expected_len) return false;
  for (size_t i = 0; i < n; ++i) {
    char c = s[i];
    if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
  }
  return true;
}

bool is_canonical_uint(const char* s) {
  if (!s || s[0] == '\0') return false;
  if (s[0] == '0' && s[1] != '\0') return false;
  for (size_t i = 0; s[i] != '\0'; ++i) {
    if (!is_digit(s[i])) return false;
  }
  return true;
}

bool parse_uint64_strict(const char* s, uint64_t* out) {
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

bool is_valid_id(const char* s, size_t max_len) {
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

bool is_valid_upper_code(const char* s, size_t min_len, size_t max_len) {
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

bool is_valid_date_yyyymmdd(const char* s) {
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

bool is_printable_ascii_no_space(const char* s) {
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

bool parse_payload(const char* ascii, Payload* out) {
  if (!ascii || !out) return false;
  size_t len = strlen(ascii);
  if (len == 0 || len > MAX_FRAME_LEN) return false;
  if (!is_printable_ascii_no_space(ascii)) return false;

  memset(out, 0, sizeof(Payload));
  memcpy(out->raw, ascii, len + 1);
  out->raw_len = len;

  // Split into exactly 23 fields without mutating caller string.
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

void bytes_to_lower_hex(const uint8_t* in, size_t len, char* out) {
  static const char* kHex = "0123456789abcdef";
  for (size_t i = 0; i < len; ++i) {
    out[i * 2] = kHex[(in[i] >> 4) & 0x0F];
    out[i * 2 + 1] = kHex[in[i] & 0x0F];
  }
  out[len * 2] = '\0';
}

static int hex_nibble(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return 10 + (c - 'a');
  return -1;
}

bool lower_hex_to_bytes(const char* hex, uint8_t* out, size_t expected_bytes) {
  if (!hex || !out || strlen(hex) != expected_bytes * 2) return false;
  for (size_t i = 0; i < expected_bytes; ++i) {
    int hi = hex_nibble(hex[i * 2]);
    int lo = hex_nibble(hex[i * 2 + 1]);
    if (hi < 0 || lo < 0) return false;
    out[i] = static_cast<uint8_t>((hi << 4) | lo);
  }
  return true;
}

bool LineReassembler::feed(uint8_t b, char* out_buf, size_t out_cap, size_t* out_len, bool* oversized_error) {
  if (oversized_error) *oversized_error = false;
  if (b == 0x0A) {
    if (discarding_) {
      discarding_ = false;
      len_ = 0;
      if (oversized_error) *oversized_error = true;
      return false;
    }
    // Tolerate a single trailing CR only at frame boundary.
    size_t final_len = len_;
    if (final_len > 0 && buf_[final_len - 1] == '\r') {
      --final_len;
    }
    // Reject embedded CR or NUL.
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

bool extract_kv(const char* line, const char* key, char* out, size_t out_cap) {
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

}  // namespace pg2
