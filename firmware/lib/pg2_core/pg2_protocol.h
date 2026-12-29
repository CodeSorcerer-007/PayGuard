#pragma once

#include <stddef.h>
#include <stdint.h>

namespace pg2 {

constexpr size_t MAX_FRAME_LEN = 1024;
constexpr size_t MAX_FIELD_LEN = 96;
constexpr size_t FIELD_COUNT = 23;

enum class ConsentMode : uint8_t {
  LIMIT = 0,
  EXACT = 1,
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
  char travel_date[10];  // YYYYMMDD
  uint32_t passengers;
  char currency[6];
  uint64_t amount_paise;
  uint32_t uses;
  char quote_sha256[65];  // "-" for LIMIT or 64 lowercase hex for EXACT
  uint64_t issued_at;
  uint64_t review_by;
  uint64_t expires_at;
  char raw[MAX_FRAME_LEN + 1];
  size_t raw_len;
};

bool is_lower_hex(const char* s, size_t expected_len);
bool is_canonical_uint(const char* s);
bool parse_uint64_strict(const char* s, uint64_t* out);
bool is_valid_id(const char* s, size_t max_len);
bool is_valid_upper_code(const char* s, size_t min_len, size_t max_len);
bool is_valid_date_yyyymmdd(const char* s);
bool is_printable_ascii_no_space(const char* s);

bool parse_payload(const char* ascii, Payload* out);
void bytes_to_lower_hex(const uint8_t* in, size_t len, char* out);
bool lower_hex_to_bytes(const char* hex, uint8_t* out, size_t expected_bytes);

// Bounded LF-line reassembler (tolerating single trailing CR only).
class LineReassembler {
 public:
  LineReassembler() : len_(0), discarding_(false) {}

  // Feeds one byte. Returns true if a complete valid line is written to out_buf (null-terminated).
  // Sets *oversized_error = true if an oversized frame was dropped at LF.
  bool feed(uint8_t b, char* out_buf, size_t out_cap, size_t* out_len, bool* oversized_error);

  void reset() {
    len_ = 0;
    discarding_ = false;
  }

 private:
  char buf_[MAX_FRAME_LEN + 1];
  size_t len_;
  bool discarding_;
};

// Extract value for key=value token from a PG2 line (after verb).
bool extract_kv(const char* line, const char* key, char* out, size_t out_cap);

}  // namespace pg2
