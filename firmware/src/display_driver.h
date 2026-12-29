#pragma once

#include <stdint.h>

#if defined(PG_ROLE_DIAGNOSTICS) || defined(PG_ROLE_TERMINAL)
#include <U8g2lib.h>
#include <Wire.h>

class DisplayDriver {
 public:
  DisplayDriver();
  bool begin_and_probe(uint8_t addr_7bit);
  bool check_i2c_alive();
  void render_lines(const char* l0, const char* l1, const char* l2, const char* l3);
  void render_diagnostic_pattern(uint8_t addr_7bit, uint8_t step);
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
#endif
