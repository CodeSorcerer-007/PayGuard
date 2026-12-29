# PayGuard Hardware Wiring Guide & OLED Identification

> **Safety check first:** Inspect the printed silkscreen on your actual ESP32 board before wiring. The pin map below is for a **classic ESP32 DevKit V1** (matching the proposal). An ESP32-C3, S2, S3, or differently pinned board requires its own verified profile — do not guess from the name "ESP32".

## 1. Confirmed Bill of Materials

- 2× ESP32 boards (ESP32 A = PayGuard Key, ESP32 B = identity-only substitution test & spare)
- 1× 1.96-inch 4-pin I²C OLED labelled `GND, VCC, SCL, SDA`
- 1× 240-point breadboard
- Male-to-male jumper wires
- 4× tactile push buttons
- 1× data-capable USB cable (shared sequentially between A and B)
- 1× Raspberry Pi 5 (8 GB RAM) + recommended 27 W USB-C PSU

No separate LEDs, buzzer, fingerprint sensor, or toggle switch are required.

## 2. Verified Pin Map (Classic ESP32 DevKit V1)

| Component Pin | Connect to ESP32 A | Notes |
| --- | --- | --- |
| OLED `GND` | `GND` | Common ground shared with all 4 buttons. |
| OLED `VCC` | `3V3` | **Only after verifying the module spec accepts 3.3 V** and its I²C pull-ups are safe at 3.3 V. Never put 5 V on ESP32 GPIOs or I²C lines. |
| OLED `SCL` | `GPIO22` | I²C clock. |
| OLED `SDA` | `GPIO21` | I²C data (`Wire.begin(21, 22)`). |
| Button 1 · **Approve** | `GPIO18` ↔ `GND` | Active LOW, `INPUT_PULLUP`. |
| Button 2 · **Reject** | `GPIO19` ↔ `GND` | Rejects only current prompt. Active LOW, `INPUT_PULLUP`. |
| Button 3 · **Stop / Revoke** | `GPIO25` ↔ `GND` | Global emergency stop latched in NVS. Active LOW, `INPUT_PULLUP`. |
| Button 4 · **Details** | `GPIO26` ↔ `GND` | Pages OLED / shows device ID when idle / 2-second hold for recovery. |
| ESP32 A USB | Raspberry Pi 5 USB host port | Power + serial together via data cable. Pi GPIO header remains unused. |

### Annotated Schematic Diagram (ASCII)

```text
           +-------------------------+
           |  1.96" I2C OLED (4-pin) |
           |   GND   VCC   SCL   SDA |
           +----+-----+-----+-----+--+
                |     |     |     |
                |   (3V3) (G22) (G21)
                |     |     |     |
  +-------------+-----+-----+-----+------------------+
  |           ESP32 DevKit V1 (Board A)              |
  |  GND  3V3  GPIO22 GPIO21  GPIO18 GPIO19 G25 G26  |
  +---+-----------------------+------+-----+---+---+--+
      |                       |      |     |   |
      | (common GND rail)    BTN1   BTN2  BTN3 BTN4
      +----------+----------Approve Reject STOP Details
                 +-----------+------+-----+---+
                               (all to GND)

  USB Data Cable <====> Raspberry Pi 5 USB Host Port (115200 8N1)
  (Pi powered separately by 27W USB-C PSU; Pi GPIO header unused)
```

### Physical Checks Before Applying Power

1. **Disconnect USB power** while inserting or changing jumpers.
2. **Pin order:** Follow the printed `GND, VCC, SCL, SDA` labels on the OLED PCB — never trust wire color or left-to-right assumptions from photos.
3. **3.3 V verification:** Confirm the OLED module runs at 3.3 V (many 1.96" displays use SSD1306/SH1106/SSD1309 with onboard 3.3 V regulator or bare 3.3 V). If the module requires 5 V logic or lacks pull-ups, pause wiring and add a level shifter before powering.
4. **4-leg tactile buttons:** Internally paired legs can stay shorted permanently if oriented wrong. Place each switch straddling the breadboard center trench (or verify continuity across diagonal legs with a multimeter when pressed vs unpressed).
5. **240-point breadboard dry-fit:** Check that the DevKit V1 does not cover all socket rows and that male-to-male jumpers have accessible holes. If the board spans the full width or OLED pins are male headers without breadboard clearance, use female-to-male jumpers or a wider breadboard. Do not assume split power rails are internally continuous.

## 3. Identify the OLED Controller & Address Before Enabling Consent

Pin labels (`GND, VCC, SCL, SDA`) do **not** identify the controller IC, resolution, or I²C address.

1. Flash `diagnostics` firmware to ESP32 A:
   ```sh
   cd firmware
   pio run -e diagnostics -t upload --upload-port PORT_A
   pio device monitor -b 115200 -p PORT_A
   ```
2. Observe the 100 kHz I²C scan output: it prints every responding **7-bit** address (commonly `0x3C` or `0x3D`, never hardcoded as guaranteed).
3. Inspect the actual OLED pixels through all 3 diagnostic screens:
   - Screen 0: outer border, four labelled corners (`TL`, `TR`, `BL`, `BR`), detected `0xXX` address, `INR 799.99`, and `redbus_demo_long_id`.
   - Screen 1: alternating horizontal rows (checks SH1106 vs SSD1306 column-offset wrap or missing lines).
   - Screen 2: press and release each of GPIO18, GPIO19, GPIO25, GPIO26 individually and confirm exact serial logs with no stuck pins, no double triggers, and no cross-activation.
4. If the image is shifted by 2 pixels horizontally or garbled, update `PG_OLED_CONTROLLER` in `firmware/platformio.ini`:
   - `1` = `U8G2_SSD1306_128X64_NONAME_F_HW_I2C`
   - `2` = `U8G2_SH1106_128X64_NONAME_F_HW_I2C`
   - `3` = `U8G2_SSD1309_128X64_NONAME0_F_HW_I2C`
5. Set `PG_OLED_ADDR_7BIT` to the scanned **7-bit** address (the firmware shifts `addr7 << 1` internally when calling `u8g2_.setI2CAddress(...)`).
6. **Only after visual confirmation** of all edges, corners, long seller ID, and `INR 799.99`, change `-D PG_DISPLAY_CONFIRMED=1` in `[env:terminal]` and reflash ESP32 A. While `PG_DISPLAY_CONFIRMED=0`, signing stays disabled and Stop stays active.
