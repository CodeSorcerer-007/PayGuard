#pragma once

#include <stddef.h>
#include <stdint.h>
#include "pg2_protocol.h"

namespace pg2 {

// Format integer paise as safe ASCII Indian currency, e.g. 79999 -> "INR 799.99".
void format_inr_ascii(uint64_t paise, char* out, size_t out_cap);

// Format UTC epoch second in Asia/Kolkata (UTC+05:30) as "YYYY-MM-DD HH:MM IST".
void format_ist_short(uint64_t utc_epoch, char* out, size_t out_cap);

// Render one of 3 OLED pages (0..2) into 4 short lines (max 24 chars each).
void format_review_page(const Payload& p, uint8_t page_index, char lines[4][26]);

}  // namespace pg2
