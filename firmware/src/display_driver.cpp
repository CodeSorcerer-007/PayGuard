#include "display_driver.h"

#if defined(PG_ROLE_DIAGNOSTICS) || defined(PG_ROLE_TERMINAL)

#include <stdio.h>

DisplayDriver::DisplayDriver()
    : u8g2_(U8G2_R0, U8X8_PIN_NONE) {}

bool DisplayDriver::begin_and_probe(uint8_t addr_7bit) {
  addr7_ = addr_7bit;
  Wire.begin(PG_PIN_SDA, PG_PIN_SCL);
  Wire.setClock(100000);
  alive_ = check_i2c_alive();
  if (!alive_) return false;
  // U8g2 expects 8-bit shifted address (addr7 << 1).
  u8g2_.setI2CAddress(static_cast<uint8_t>(addr7_ << 1));
  u8g2_.begin();
  u8g2_.setFont(u8g2_font_6x12_tf);
  return true;
}

bool DisplayDriver::check_i2c_alive() {
  Wire.beginTransmission(addr7_);
  uint8_t err = Wire.endTransmission();
  alive_ = (err == 0);
  return alive_;
}

void DisplayDriver::render_lines(const char* l0, const char* l1, const char* l2, const char* l3) {
  if (!alive_) return;
  auto pick_font = [&](const char* s) {
    if (s && strlen(s) > 20) {
      u8g2_.setFont(u8g2_font_5x8_tf);
    } else {
      u8g2_.setFont(u8g2_font_6x12_tf);
    }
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

void DisplayDriver::render_diagnostic_pattern(uint8_t addr_7bit, uint8_t step) {
  if (!alive_) return;
  u8g2_.clearBuffer();
  u8g2_.setFont(u8g2_font_5x8_tf);
  if (step % 3 == 0) {
    // Border + 4 labelled corners + 7-bit address + INR 799.99 check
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
    // Alternating rows pixel alignment test
    for (int y = 0; y < 64; y += 2) {
      u8g2_.drawHLine(0, y, 128);
    }
    u8g2_.setDrawColor(0);
    u8g2_.drawBox(18, 22, 92, 20);
    u8g2_.setDrawColor(1);
    u8g2_.drawStr(24, 35, "ALT ROWS CHECK");
  } else {
    u8g2_.drawFrame(0, 0, 128, 64);
    u8g2_.drawStr(6, 16, "BUTTON TEST MODE");
    u8g2_.drawStr(6, 30, "NO SIGNING ENABLED");
    u8g2_.drawStr(6, 44, "G18=OK G19=NO");
    u8g2_.drawStr(6, 56, "G25=STOP G26=DTL");
  }
  u8g2_.sendBuffer();
}

#endif
