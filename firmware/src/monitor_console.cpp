// PayGuard Physical Monitoring & Emergency-Control Console (ESP32 DevKit V1)
//
// SECURITY BOUNDARY:
// - This firmware is a NON-AUTHORISING monitoring and emergency-control console.
// - It holds NO signing keys and CANNOT approve or authorise any payment.
// - All payment policy decisions and emergency-stop enforcement live on the Raspberry Pi backend.
// - It is NOT claimed to be tamper-proof or cryptographically secure.
//
// Protocol (PGMON1, newline-delimited printable ASCII over USB Serial 115200 8N1):
//   ESP32 -> Pi:
//     HELLO|<fw_version>|<boot_id>
//     PONG|<boot_id>
//     BTN|<seq>|<STOP|RESUME|NEXT|PREV>|<boot_id>
//   Pi -> ESP32:
//     STATE|<state>|<active>|<suspicious>|<idx>|<total>|<agent>|<seller>|<amount>|<cat>|<reason>
//     ACK|<seq>|<cmd>|<result>
//     PING|<ts>

#include <Arduino.h>
#include "display_driver.h"

#ifndef PG_MON_PIN_STOP
#define PG_MON_PIN_STOP 25
#endif
#ifndef PG_MON_PIN_RESUME
#define PG_MON_PIN_RESUME 18
#endif
#ifndef PG_MON_PIN_NEXT
#define PG_MON_PIN_NEXT 19
#endif
#ifndef PG_MON_PIN_PREV
#define PG_MON_PIN_PREV 26
#endif

static const char* kFwVersion = "0.1.0-mon";
static const uint32_t kDebounceMs = 50;
static const uint32_t kCooldownMs = 350;
static const uint32_t kLinkTimeoutMs = 6000;
static const size_t kMaxLineLen = 280;

static DisplayDriver g_display;
static char g_boot_id[16];
static uint32_t g_seq = 0;

struct ButtonState {
  uint8_t pin;
  const char* name;
  bool last_raw_pressed;
  bool stable_pressed;
  uint32_t last_change_ms;
  uint32_t last_sent_ms;
};

static ButtonState g_buttons[4] = {
    {PG_MON_PIN_STOP, "STOP", false, false, 0, 0},
    {PG_MON_PIN_RESUME, "RESUME", false, false, 0, 0},
    {PG_MON_PIN_NEXT, "NEXT", false, false, 0, 0},
    {PG_MON_PIN_PREV, "PREV", false, false, 0, 0},
};

static char g_rx_buf[kMaxLineLen + 1];
static size_t g_rx_len = 0;
static bool g_rx_overflow = false;
static uint32_t g_last_host_ms = 0;
static bool g_local_stop_latched = false;
static bool g_oled_dirty = true;

// Last displayed state snapshot from Raspberry Pi
static char g_sys_state[16] = "MONITORING";
static int g_active_cnt = 0;
static int g_susp_cnt = 0;
static int g_alert_idx = 0;
static int g_alert_total = 0;
static char g_agent[20] = "idle";
static char g_seller[18] = "-";
static char g_amount[18] = "INR 0.00";
static char g_category[12] = "NONE";
static char g_reason[22] = "WAITING_PI";
static char g_last_ack[24] = "";
static char g_oled_mode[24] = "";
static char g_oled_l1[26] = "";
static char g_oled_l2[26] = "";

static void copy_safe(char* dst, size_t dst_sz, const char* src) {
  size_t j = 0;
  for (size_t i = 0; src[i] != '\0' && j + 1 < dst_sz; ++i) {
    char c = src[i];
    if (c >= 32 && c <= 126) {
      dst[j++] = c;
    }
  }
  dst[j] = '\0';
}

static size_t split_pipe(char* line, char* parts[], size_t max_parts) {
  size_t count = 0;
  char* p = line;
  while (count < max_parts) {
    parts[count++] = p;
    char* bar = strchr(p, '|');
    if (!bar) break;
    *bar = '\0';
    p = bar + 1;
  }
  return count;
}

static void render_console() {
  if (!g_display.healthy()) return;
  char l0[26];
  char l1[26];
  char l2[26];
  char l3[26];

  const bool offline = (g_last_host_ms == 0) || ((millis() - g_last_host_ms) > kLinkTimeoutMs);
  const bool stopped = g_local_stop_latched || (strcmp(g_sys_state, "STOPPED") == 0);

  if (stopped) {
    snprintf(l0, sizeof(l0), "PG [STOPPED!] %d/%d", g_alert_total ? g_alert_idx + 1 : 0, g_alert_total);
    snprintf(l1, sizeof(l1), "STOP ENFORCED");
    snprintf(l2, sizeof(l2), offline ? "USB/PI OFFLINE" : "%s", g_last_ack[0] ? g_last_ack : "CLEAR ON HOST FIRST");
    snprintf(l3, sizeof(l3), "A:%d S:%d B2:RSM", g_active_cnt, g_susp_cnt);
  } else if (offline) {
    snprintf(l0, sizeof(l0), "PG [USB OFFLINE]");
    snprintf(l1, sizeof(l1), "NO HEARTBEAT");
    snprintf(l2, sizeof(l2), "CHECK PI USB CABLE");
    snprintf(l3, sizeof(l3), "B1:STOP ALWAYS");
  } else if (g_oled_mode[0] != '\0') {
    // Backend-authoritative Time Lock / Cooling Period / Recovery Mode / Expired OLED screens
    snprintf(l0, sizeof(l0), "%.25s", g_oled_l1[0] ? g_oled_l1 : g_oled_mode);
    snprintf(l1, sizeof(l1), "%.25s", g_oled_l2);
    if (strcmp(g_oled_mode, "COOLING") == 0 && g_alert_total > 0) {
      snprintf(l2, sizeof(l2), "%.11s %.10s", g_seller, g_amount);
      snprintf(l3, sizeof(l3), "BLOCKED - B1:STOP");
    } else if (strcmp(g_oled_mode, "TIME_LOCK") == 0) {
      snprintf(l2, sizeof(l2), "Backend clock lock");
      snprintf(l3, sizeof(l3), "A:%d S:%d B1:STOP", g_active_cnt, g_susp_cnt);
    } else if (strcmp(g_oled_mode, "RECOVERY_CHECKING") == 0) {
      snprintf(l2, sizeof(l2), "Inspecting ledger...");
      snprintf(l3, sizeof(l3), "Do not retry tx");
    } else if (strcmp(g_oled_mode, "RECOVERY_DONE") == 0) {
      snprintf(l2, sizeof(l2), "History preserved");
      snprintf(l3, sizeof(l3), "A:%d S:%d", g_active_cnt, g_susp_cnt);
    } else {
      snprintf(l2, sizeof(l2), "New approval needed");
      snprintf(l3, sizeof(l3), "A:%d S:%d", g_active_cnt, g_susp_cnt);
    }
  } else {
    snprintf(l0, sizeof(l0), "PG [%s] %d/%d", g_sys_state, g_alert_total ? g_alert_idx + 1 : 0, g_alert_total);
    if (g_alert_total == 0) {
      snprintf(l1, sizeof(l1), "NO ALERTS YET");
      snprintf(l2, sizeof(l2), "A:%d S:%d", g_active_cnt, g_susp_cnt);
      snprintf(l3, sizeof(l3), "B1:STP B3:NXT B4:PRV");
    } else {
      snprintf(l1, sizeof(l1), "%.10s %.10s", g_agent, g_amount);
      snprintf(l2, sizeof(l2), "%.11s %.9s", g_seller, g_category);
      snprintf(l3, sizeof(l3), "%.13s S:%d", g_reason, g_susp_cnt);
    }
  }

  g_display.render_lines(l0, l1, l2, l3);
  g_oled_dirty = false;
}

static void handle_host_line(char* line) {
  if (line[0] == '\0') return;
  for (size_t i = 0; line[i] != '\0'; ++i) {
    unsigned char uc = static_cast<unsigned char>(line[i]);
    if (uc < 32 || uc > 126) return;  // reject control/non-ASCII bytes
  }

  char* parts[16] = {nullptr};
  size_t n = split_pipe(line, parts, 16);
  if (n == 0) return;

  if (strcmp(parts[0], "PING") == 0) {
    g_last_host_ms = millis();
    Serial.print("PONG|");
    Serial.println(g_boot_id);
    return;
  }

  if (strcmp(parts[0], "ACK") == 0 && n >= 4) {
    g_last_host_ms = millis();
    copy_safe(g_last_ack, sizeof(g_last_ack), parts[3]);
    if (strcmp(parts[2], "STOP") == 0 && strcmp(parts[3], "STOPPED") == 0) {
      g_local_stop_latched = true;
    }
    g_oled_dirty = true;
    return;
  }

  if (strcmp(parts[0], "STATE") == 0 && n >= 11) {
    g_last_host_ms = millis();
    copy_safe(g_sys_state, sizeof(g_sys_state), parts[1]);
    g_active_cnt = atoi(parts[2]);
    g_susp_cnt = atoi(parts[3]);
    g_alert_idx = atoi(parts[4]);
    g_alert_total = atoi(parts[5]);
    copy_safe(g_agent, sizeof(g_agent), parts[6]);
    copy_safe(g_seller, sizeof(g_seller), parts[7]);
    copy_safe(g_amount, sizeof(g_amount), parts[8]);
    copy_safe(g_category, sizeof(g_category), parts[9]);
    copy_safe(g_reason, sizeof(g_reason), parts[10]);

    if (n >= 14) {
      copy_safe(g_oled_mode, sizeof(g_oled_mode), parts[11]);
      copy_safe(g_oled_l1, sizeof(g_oled_l1), parts[12]);
      copy_safe(g_oled_l2, sizeof(g_oled_l2), parts[13]);
    } else {
      g_oled_mode[0] = '\0';
      g_oled_l1[0] = '\0';
      g_oled_l2[0] = '\0';
    }

    // Release local stop latch ONLY when backend explicitly reports non-STOPPED state
    if (strcmp(g_sys_state, "STOPPED") == 0) {
      g_local_stop_latched = true;
    } else {
      g_local_stop_latched = false;
    }
    g_oled_dirty = true;
  }
}

static void poll_serial() {
  while (Serial.available() > 0) {
    int ch = Serial.read();
    if (ch < 0) break;
    if (ch == '\r') continue;
    if (ch == '\n') {
      if (!g_rx_overflow) {
        g_rx_buf[g_rx_len] = '\0';
        handle_host_line(g_rx_buf);
      }
      g_rx_len = 0;
      g_rx_overflow = false;
    } else if (!g_rx_overflow) {
      if (g_rx_len < kMaxLineLen) {
        g_rx_buf[g_rx_len++] = static_cast<char>(ch);
      } else {
        g_rx_overflow = true;
      }
    }
  }
}

static void emit_button(const char* name) {
  ++g_seq;
  if (strcmp(name, "STOP") == 0) {
    // Immediate local OLED latch even before Pi ACK arrives (backend enforces Stop durably)
    g_local_stop_latched = true;
    copy_safe(g_sys_state, sizeof(g_sys_state), "STOPPED");
    copy_safe(g_last_ack, sizeof(g_last_ack), "STOP_SENT");
    g_oled_dirty = true;
  }
  Serial.print("BTN|");
  Serial.print(g_seq);
  Serial.print('|');
  Serial.print(name);
  Serial.print('|');
  Serial.println(g_boot_id);
}

static void poll_buttons() {
  uint32_t now = millis();
  for (size_t i = 0; i < 4; ++i) {
    ButtonState& b = g_buttons[i];
    bool raw_pressed = (digitalRead(b.pin) == LOW);
    if (raw_pressed != b.last_raw_pressed) {
      b.last_raw_pressed = raw_pressed;
      b.last_change_ms = now;
    }
    if ((now - b.last_change_ms) >= kDebounceMs && raw_pressed != b.stable_pressed) {
      b.stable_pressed = raw_pressed;
      if (b.stable_pressed && (now - b.last_sent_ms) >= kCooldownMs) {
        b.last_sent_ms = now;
        emit_button(b.name);
      }
    }
  }
}

void setup() {
  Serial.begin(115200);
  for (size_t i = 0; i < 4; ++i) {
    pinMode(g_buttons[i].pin, INPUT_PULLUP);
  }
  uint32_t chip_lo = static_cast<uint32_t>(ESP.getEfuseMac() & 0xFFFFFFu);
  snprintf(g_boot_id, sizeof(g_boot_id), "m%06lx", static_cast<unsigned long>(chip_lo ^ (millis() & 0xFFFFu)));

  g_display.begin_and_probe(PG_OLED_ADDR_7BIT);
  render_console();

  Serial.print("HELLO|");
  Serial.print(kFwVersion);
  Serial.print('|');
  Serial.println(g_boot_id);
}

void loop() {
  poll_serial();
  poll_buttons();
  static uint32_t last_refresh_ms = 0;
  uint32_t now = millis();
  if (g_oled_dirty || (now - last_refresh_ms) >= 1000) {
    render_console();
    last_refresh_ms = now;
  }
  delay(5);
}
