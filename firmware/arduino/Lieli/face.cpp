// Procedural eyes. Same numbers and primitives as simulator/face.py.
#include "face.h"
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SH110X.h>   // the Lieli OLED is a 1.3" SH1106, not an SSD1306
#include "config.h"

static Adafruit_SH1106G oled(128, 64, &Wire, -1, 400000, 100000);   // 400 kHz while drawing, like the working test
static bool ok = false;

enum Lid : uint8_t { L_NONE, L_HAPPY, L_SAD, L_ANGRY, L_HEART, L_LINE };
struct FaceDef { const char* name; int8_t w, h, r, dx, dy; Lid lid; };
static const FaceDef FACES[] = {
  {"neutral",   36, 36,  8, 0,  0, L_NONE},
  {"happy",     36, 36,  8, 0,  0, L_HAPPY},
  {"calm",      36, 14,  6, 0,  6, L_NONE},
  {"sleepy",    36,  4,  2, 0, 10, L_LINE},
  {"concerned", 34, 32,  8, 0,  2, L_SAD},
  {"excited",   42, 42, 12, 0, -2, L_HAPPY},
  {"love",      36, 36,  8, 0,  0, L_HEART},
  {"listening", 30, 40, 10, 0, -3, L_NONE},
  {"thinking",  32, 28,  8, 8, -8, L_NONE},
  {"offline",   34, 30,  8, 0,  0, L_SAD},
};
static const int GAP = 16;
static const FaceDef* cur = &FACES[0];

static uint32_t nextBlink = 3000, blinkStart = 0, lastDraw = 0, textUntil = 0;
static String t1, t2;

bool faceBegin() {
  ok = oled.begin(OLED_ADDR, true);
  if (!ok) ok = oled.begin(OLED_ADDR == 0x3C ? 0x3D : 0x3C, true);   // try the other address
  if (!ok) { Serial.println("[face] SH1106 not found at 0x3C or 0x3D"); return false; }
  oled.clearDisplay();
  oled.setTextColor(SH110X_WHITE);
  oled.setTextSize(2);
  oled.setCursor(34, 24);
  oled.print("Lieli");
  oled.display();
  Serial.println("[face] OLED ok");
  return ok;
}

void faceSet(const char* name) {
  for (auto& f : FACES) if (!strcmp(f.name, name)) { cur = &f; return; }
  cur = &FACES[0];
}
const char* faceGet() { return cur->name; }

static void heart(int cx, int cy, int size) {
  int r = size / 4;
  oled.fillCircle(cx - r, cy - r / 2, r, SH110X_WHITE);
  oled.fillCircle(cx + r, cy - r / 2, r, SH110X_WHITE);
  oled.fillTriangle(cx - 2 * r, cy - r / 4, cx + 2 * r, cy - r / 4, cx, cy + (16 * r) / 10, SH110X_WHITE);
}

static float blinkAmount(uint32_t now) {
  if (!blinkStart && now >= nextBlink) blinkStart = now;
  if (blinkStart) {
    float p = (now - blinkStart) / 180.0f;
    if (p >= 1) { blinkStart = 0; nextBlink = now + random(2500, 6000); return 0; }
    return 1 - fabsf(2 * p - 1);
  }
  return 0;
}

void faceShowText(const String& l1, const String& l2, uint32_t ms) {
  t1 = l1; t2 = l2; textUntil = millis() + ms;
}

void faceUpdate() {
  if (!ok) return;
  uint32_t now = millis();
  if (now - lastDraw < 40) return;
  lastDraw = now;
  oled.clearDisplay();

  if (now < textUntil) {
    oled.setTextColor(SH110X_WHITE);
    oled.setTextSize(1);
    oled.setCursor(0, 16); oled.print(t1);
    oled.setCursor(0, 34); oled.print(t2);
    oled.display();
    return;
  }

  const FaceDef& f = *cur;
  float blink = (f.lid == L_LINE || f.lid == L_HEART) ? 0 : blinkAmount(now);
  int bob = (f.lid == L_HAPPY || f.lid == L_HEART) ? (int)roundf(sinf(now / 500.0f) * 1.5f) : 0;
  int h = max(2, (int)(f.h * (1 - blink)));
  for (int side = -1; side <= 1; side += 2) {
    int cx = 64 + side * (f.w / 2 + GAP / 2) + f.dx;
    int cy = 32 + f.dy + bob;
    if (f.lid == L_HEART) { heart(cx, cy, f.w); continue; }
    int r = min((int)f.r, h / 2);
    oled.fillRoundRect(cx - f.w / 2, cy - h / 2, f.w, h, r, SH110X_WHITE);
    if (f.lid == L_HAPPY) {
      int R = (f.w + 12) / 2;
      oled.fillCircle(cx, cy - h / 8 + R, R, SH110X_BLACK);
    } else if (f.lid == L_SAD || f.lid == L_ANGRY) {
      int xOut = cx + side * (f.w / 2 + 1), xIn = cx - side * (f.w / 2 + 1);
      int top = cy - h / 2 - 1;
      int corner = (f.lid == L_SAD) ? xOut : xIn;
      oled.fillTriangle(xOut, top, xIn, top, corner, top + h / 2, SH110X_BLACK);
    }
  }
  oled.display();
}
