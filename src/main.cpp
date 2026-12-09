// ─────────────────────────────────────────────────────────────────────────────
//  OLED Scuba Cat — ESP32-S3 Super Mini + SSD1306 128x64 (I2C)
//
//  Left  : 52x52 cat animation, ~20 FPS, millis() driven (no delay())
//  Right : HH MM (big) / :SS (small) / %a %d %b  (Uzbekistan time, UTC+5)
//
//  Build  : pio run
//  Upload : pio run -t upload
// ─────────────────────────────────────────────────────────────────────────────

#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <time.h>

#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <Fonts/FreeSansBold12pt7b.h>
#include <Fonts/FreeSansBold9pt7b.h>
#include <Fonts/FreeSans9pt7b.h>

#include "secrets.h"      // <-- WIFI_SSID / WIFI_PASSWORD live here
#include "cat_frames.h"

// ── Display / I2C ────────────────────────────────────────────────────────────
#define SCREEN_W 128
#define SCREEN_H 64
#define I2C_SDA  8
#define I2C_SCL  9
#define OLED_ADDR 0x3C
#define OLED_RESET -1

Adafruit_SSD1306 display(SCREEN_W, SCREEN_H, &Wire, OLED_RESET);

// ── Time ─────────────────────────────────────────────────────────────────────
const long  gmtOffset_sec     = 18000;   // UTC+5 — Uzbekistan
const int   daylightOffset_sec = 0;
const char* NTP_SERVER        = "pool.ntp.org";
char        tzString[16];                // becomes "UZT-5" (POSIX sign is inverted)

// ── Layout ───────────────────────────────────────────────────────────────────
static const int CAT_X = 4;
static const int CAT_Y = 6;
static const int CAT_W = 52;
static const int CAT_H = 52;
static const int PANEL_X = 60;
static const int PANEL_W = SCREEN_W - PANEL_X;   // 68 px
static const uint32_t ANIM_INTERVAL_MS = 50;     // ~20 FPS

// ── Animation state ──────────────────────────────────────────────────────────
int      animFrame    = 0;
uint32_t animLastMs   = 0;
uint32_t drawLastMs   = 0;

// ── App state machine ────────────────────────────────────────────────────────
enum AppState { ST_WIFI, ST_NTP, ST_CLOCK, ST_WIFI_FAIL, ST_NTP_FAIL };
AppState state      = ST_WIFI;
uint32_t stateSince = 0;
uint32_t retrySince = 0;

// ─────────────────────────────────────────────────────────────────────────────
//  Helpers
// ─────────────────────────────────────────────────────────────────────────────

// Advance the sprite on the millis() clock, catching up if the loop was busy.
static void advanceAnimation(uint32_t now) {
  if (now - animLastMs >= ANIM_INTERVAL_MS) {
    uint32_t steps = (now - animLastMs) / ANIM_INTERVAL_MS;
    animLastMs += steps * ANIM_INTERVAL_MS;
    animFrame = (animFrame + steps) % TOTAL_FRAMES;
  }
}

static void drawCatSprite() {
  display.fillRect(CAT_X, CAT_Y, CAT_W, CAT_H, SSD1306_BLACK);
  display.drawBitmap(CAT_X, CAT_Y, cat_frames[animFrame], CAT_W, CAT_H, SSD1306_WHITE);
}

// Draw text horizontally centred inside the right-hand panel.
// yTop is the top edge of the text bounding box.
static void drawPanelText(const char* text, int yTop, const GFXfont* font,
                          uint8_t color = SSD1306_WHITE) {
  display.setFont(font);
  int16_t x1, y1;
  uint16_t w, h;
  display.getTextBounds(text, 0, 0, &x1, &y1, &w, &h);
  int x = PANEL_X + (PANEL_W - (int)w) / 2 - x1;
  display.setTextColor(color);
  display.setCursor(x, yTop - y1);
  display.print(text);
}

static void drawDivider() {
  for (int y = CAT_Y; y < CAT_Y + CAT_H; y += 2) {
    display.drawPixel(PANEL_X - 2, y, SSD1306_WHITE);
  }
}

// ─────────────────────────────────────────────────────────────────────────────
//  Status screen (Wi-Fi / NTP)
// ─────────────────────────────────────────────────────────────────────────────

static void drawStatus(const char* title, const char* line1, const char* line2,
                       int dots) {
  display.clearDisplay();
  drawCatSprite();
  drawDivider();

  drawPanelText(title, 2, &FreeSansBold9pt7b);
  drawPanelText(line1, 24, nullptr);

  // "linking" + animated dots
  char buf[24];
  int n = dots % 4;
  if (n < 1) n = 1;
  snprintf(buf, sizeof(buf), "%s%.*s", line2, n, "...");
  drawPanelText(buf, 38, nullptr);

  // travelling progress bar
  int barY = 52, barW = 60, barH = 7;
  int barX = PANEL_X + (PANEL_W - barW) / 2;
  display.drawRect(barX, barY, barW, barH, SSD1306_WHITE);
  int travel = (millis() / 25) % (barW + 18);
  int fillX = barX + travel - 18;
  for (int x = 0; x < 18; x++) {
    int px = fillX + x;
    if (px > barX + 1 && px < barX + barW - 2)
      display.drawFastVLine(px, barY + 1, barH - 2, SSD1306_WHITE);
  }
  display.display();
}

// ─────────────────────────────────────────────────────────────────────────────
//  Main clock screen
// ─────────────────────────────────────────────────────────────────────────────

static void drawClockScreen(const struct tm& t) {
  display.clearDisplay();
  drawCatSprite();
  drawDivider();

  char hhmm[8];
  snprintf(hhmm, sizeof(hhmm), "%02d %02d", t.tm_hour, t.tm_min);

  // Big clock — fall back to 9pt if the 12pt face would overflow the panel.
  const GFXfont* clockFont = &FreeSansBold12pt7b;
  int16_t x1, y1;
  uint16_t w, h;
  display.setFont(clockFont);
  display.getTextBounds(hhmm, 0, 0, &x1, &y1, &w, &h);
  if (w > PANEL_W) {
    clockFont = &FreeSansBold9pt7b;
    display.setFont(clockFont);
    display.getTextBounds(hhmm, 0, 0, &x1, &y1, &w, &h);
  }
  drawPanelText(hhmm, 0, clockFont);
  int clockBottom = h + 1;

  // Seconds (small)
  char ss[8];
  snprintf(ss, sizeof(ss), ":%02d", t.tm_sec);
  drawPanelText(ss, clockBottom + 2, &FreeSans9pt7b);

  // Weekday, day, month — bottom of the panel
  char date[16];
  strftime(date, sizeof(date), "%a %d %b", &t);
  drawPanelText(date, SCREEN_H - 9, nullptr);

  display.display();
}

// ─────────────────────────────────────────────────────────────────────────────
//  State transitions
// ─────────────────────────────────────────────────────────────────────────────

static void enterState(AppState s) {
  state = s;
  stateSince = millis();
}

static void beginWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  enterState(ST_WIFI);
}

static void beginNtp() {
  // Build "UZT-5" from gmtOffset_sec (POSIX TZ uses the opposite sign).
  snprintf(tzString, sizeof(tzString), "UZT%+ld", -(gmtOffset_sec / 3600));
  configTzTime(tzString, NTP_SERVER, "time.google.com");
  enterState(ST_NTP);
}

// ─────────────────────────────────────────────────────────────────────────────
//  setup / loop
// ─────────────────────────────────────────────────────────────────────────────

void setup() {
  Serial.begin(115200);

  Wire.begin(I2C_SDA, I2C_SCL);
  Wire.setClock(400000);

  if (!display.begin(SSD1306_SWITCHCAPVCC, OLED_ADDR)) {
    Serial.println("SSD1306 init failed");
    for (;;) delay(1000);
  }
  display.setRotation(0);
  display.setTextWrap(false);
  display.clearDisplay();

  // Boot splash
  display.setFont(&FreeSansBold9pt7b);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(14, 22);
  display.print("SCUBA CAT");
  display.setFont(nullptr);
  display.setCursor(22, 38);
  display.print("OLED ESP32-S3");
  display.drawBitmap(CAT_X, CAT_Y, cat_frames[0], CAT_W, CAT_H, SSD1306_WHITE);
  display.display();
  delay(900);

  animLastMs = millis();
  beginWifi();
}

void loop() {
  uint32_t now = millis();
  advanceAnimation(now);

  int dots = (now / 350) % 4;

  switch (state) {
    case ST_WIFI:
      if (WiFi.status() == WL_CONNECTED) {
        Serial.print("WiFi OK, IP: ");
        Serial.println(WiFi.localIP());
        beginNtp();
        break;
      }
      if (now - stateSince > 25000) {
        enterState(ST_WIFI_FAIL);
        retrySince = now;
      }
      if (now - drawLastMs >= ANIM_INTERVAL_MS) {
        drawLastMs = now;
        char ssid[18];
        snprintf(ssid, sizeof(ssid), "%.17s", WIFI_SSID);
        drawStatus("WiFi", ssid, "linking", dots);
      }
      break;

    case ST_NTP: {
      struct tm t;
      if (getLocalTime(&t, 0) && t.tm_year > 120) {   // 2020+
        Serial.println("NTP synced");
        enterState(ST_CLOCK);
        break;
      }
      if (now - stateSince > 20000) {
        enterState(ST_NTP_FAIL);
        retrySince = now;
      }
      if (now - drawLastMs >= ANIM_INTERVAL_MS) {
        drawLastMs = now;
        drawStatus("TIME", "NTP sync", "pool.org", dots);
      }
      break;
    }

    case ST_CLOCK: {
      struct tm t;
      if (getLocalTime(&t, 0)) {
        if (now - drawLastMs >= ANIM_INTERVAL_MS) {
          drawLastMs = now;
          drawClockScreen(t);
        }
      }
      // Keep Wi-Fi healthy without blocking the clock.
      if (WiFi.status() != WL_CONNECTED && now - retrySince > 10000) {
        retrySince = now;
        WiFi.reconnect();
      }
      break;
    }

    case ST_WIFI_FAIL:
      if (WiFi.status() == WL_CONNECTED) {
        beginNtp();
        break;
      }
      if (now - retrySince > 10000) {
        retrySince = now;
        WiFi.disconnect();
        WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
      }
      if (now - drawLastMs >= ANIM_INTERVAL_MS) {
        drawLastMs = now;
        drawStatus("WiFi", "FAILED", "retrying", dots);
      }
      break;

    case ST_NTP_FAIL:
      if (now - retrySince > 10000) {
        retrySince = now;
        beginNtp();
      }
      if (now - drawLastMs >= ANIM_INTERVAL_MS) {
        drawLastMs = now;
        drawStatus("TIME", "no NTP", "retrying", dots);
      }
      break;
  }
}
