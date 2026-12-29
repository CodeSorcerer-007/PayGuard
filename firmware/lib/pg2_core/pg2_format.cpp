#include "pg2_format.h"

#include <stdio.h>
#include <string.h>

namespace pg2 {

void format_inr_ascii(uint64_t paise, char* out, size_t out_cap) {
  uint64_t rupees = paise / 100ULL;
  uint64_t rem = paise % 100ULL;

  // Format rupees with Indian grouping (e.g. 10,00,000) without floating point.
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
      if (left > 0 && left % 2 == 0) {
        grouped[gi++] = ',';
      }
    }
    grouped[gi++] = ',';
    memcpy(grouped + gi, raw + lead, 3);
    gi += 3;
    grouped[gi] = '\0';
  }

  snprintf(out, out_cap, "INR %s.%02llu", grouped, static_cast<unsigned long long>(rem));
}

void format_ist_short(uint64_t utc_epoch, char* out, size_t out_cap) {
  // Asia/Kolkata is fixed UTC+05:30 (no DST).
  uint64_t ist = utc_epoch + 19800ULL;
  uint64_t secs_in_day = ist % 86400ULL;
  uint64_t days = ist / 86400ULL;
  unsigned hh = static_cast<unsigned>(secs_in_day / 3600ULL);
  unsigned mm = static_cast<unsigned>((secs_in_day % 3600ULL) / 60ULL);

  // Civil date from days since 1970-01-01 (Howard Hinnant algorithm).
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
           static_cast<long long>(y),
           static_cast<unsigned long long>(m),
           static_cast<unsigned long long>(d),
           hh, mm);
}

void format_review_page(const Payload& p, uint8_t page_index, char lines[4][26]) {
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

}  // namespace pg2
