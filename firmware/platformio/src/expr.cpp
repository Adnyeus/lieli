#include "expr.h"
#include <Adafruit_NeoPixel.h>
#include <ESP32Servo.h>
#include <ArduinoJson.h>
#include <LittleFS.h>
#include "config.h"
#include "face.h"
#include "pins.h"

static Adafruit_NeoPixel px(NUM_PIXELS, PIN_LED, NEO_GRB + NEO_KHZ800);
static Servo sTilt, sNod;

static uint8_t lr, lg, lb;
static char leffect[12] = "off";
static uint32_t lt0 = 0, lms = 0, lastLed = 0;

static char gesture[12] = "none";
static uint32_t gt0 = 0, lastServo = 0;

static Cue cues[32];
static int nCues = 0, nextCue = 0;
static uint32_t tlStart = 0;
static bool tlRunning = false;

void exprBegin() {
  px.begin();
  px.setBrightness(45);   // 12 LEDs: keeps current and glare down
  px.clear();
  px.show();
  ESP32PWM::allocateTimer(0);
  ESP32PWM::allocateTimer(1);
  sTilt.setPeriodHertz(50);
  sNod.setPeriodHertz(50);
  sTilt.attach(PIN_SERVO_TILT, 500, 2400);
  sNod.attach(PIN_SERVO_NOD, 500, 2400);
  sTilt.write(SERVO_CENTER);
  sNod.write(SERVO_CENTER);
}

void ledSet(uint8_t r, uint8_t g, uint8_t b, const char* effect, uint32_t ms) {
  lr = r; lg = g; lb = b; lms = ms; lt0 = millis();
  strlcpy(leffect, effect ? effect : "solid", sizeof(leffect));
}

void servoGesture(const char* name) {
  strlcpy(gesture, name ? name : "none", sizeof(gesture));
  gt0 = millis();
}

static float ledLevel(uint32_t now) {
  float dt = (now - lt0) / 1000.0f;
  if (!strcmp(leffect, "off")) return 0;
  if (!strcmp(leffect, "pulse")) return 0.35f + 0.65f * (0.5f + 0.5f * sinf(dt * 2 * PI / 1.6f));
  if (!strcmp(leffect, "breathe")) return 0.15f + 0.85f * (0.5f + 0.5f * sinf(dt * 2 * PI / 8.0f));
  if (!strcmp(leffect, "ramp_up")) return min(1.0f, 0.1f + dt * 1000.0f / (float)(lms ? lms : 1));
  if (!strcmp(leffect, "ramp_down")) return max(0.1f, 1.0f - dt * 1000.0f / (float)(lms ? lms : 1));
  if (!strcmp(leffect, "blink")) return ((int)(dt * 4) % 2) ? 0 : 1;
  return 1;  // solid
}

// Same gesture curves as simulator servo_angle(). Returns {tilt, nod} angles.
static void gestureAngles(uint32_t now, int& tilt, int& nod) {
  float dt = (now - gt0) / 1000.0f;
  tilt = nod = SERVO_CENTER;
  if (!strcmp(gesture, "nod") && dt < 1.2f) nod += (int)(15 * sinf(dt * 2 * PI / 0.6f));
  else if (!strcmp(gesture, "nod_slow") && dt < 4.0f) nod += (int)(10 * sinf(dt * 2 * PI / 4.0f));
  else if (!strcmp(gesture, "tilt") && dt < 1.5f) {
    float k = (dt < 1.0f) ? 1.0f : max(0.0f, (1.5f - dt) / 0.5f);
    tilt += (int)(20 * sinf(min(dt, 0.75f) / 0.75f * PI / 2) * k);
  } else if ((!strcmp(gesture, "shake") || !strcmp(gesture, "shake_small")) && dt < 1.2f)
    tilt += (int)((!strcmp(gesture, "shake_small") ? 8 : 18) * sinf(dt * 2 * PI / 0.4f));
}

void timelineClear() { nCues = nextCue = 0; tlRunning = false; }
void timelineAdd(const Cue& c) { if (nCues < 32) cues[nCues++] = c; }
void timelineStart(uint32_t startMs) { tlStart = startMs; nextCue = 0; tlRunning = nCues > 0; }

bool timelineLoadFile(const char* path) {
  // Format written by server/tools/make_fallback_audio.py: [[t, effect, r, g, b, ms], ...]
  File f = LittleFS.open(path, "r");
  if (!f) return false;
  JsonDocument doc;
  if (deserializeJson(doc, f)) { f.close(); return false; }
  f.close();
  timelineClear();
  for (JsonVariant v : doc.as<JsonArray>()) {
    JsonArray e = v.as<JsonArray>();
    Cue c = {};
    c.t = e[0].as<uint32_t>();
    strlcpy(c.effect, e[1] | "solid", sizeof(c.effect));
    c.rgb[0] = e[2].as<uint8_t>(); c.rgb[1] = e[3].as<uint8_t>(); c.rgb[2] = e[4].as<uint8_t>();
    c.ms = e[5].as<uint32_t>();
    if (!strcmp(c.effect, "ramp_up")) strlcpy(c.servo, "nod_slow", sizeof(c.servo));
    timelineAdd(c);
  }
  return true;
}

void exprUpdate() {
  uint32_t now = millis();
  // timeline cues
  while (tlRunning && nextCue < nCues && now - tlStart >= cues[nextCue].t) {
    const Cue& c = cues[nextCue++];
    if (c.effect[0]) ledSet(c.rgb[0], c.rgb[1], c.rgb[2], c.effect, c.ms);
    if (c.face[0]) faceSet(c.face);
    if (c.servo[0]) servoGesture(c.servo);
  }
  if (nextCue >= nCues) tlRunning = false;

  if (now - lastLed >= 20) {
    lastLed = now;
    float k = ledLevel(now);
    auto put = [&](int i, float f) {
      px.setPixelColor(i, px.Color((uint8_t)(lr * f), (uint8_t)(lg * f), (uint8_t)(lb * f)));
    };
    bool spin = !strcmp(leffect, "spin");
    bool ramp = !strcmp(leffect, "ramp_up") || !strcmp(leffect, "ramp_down");
    if ((spin || ramp) && NUM_PIXELS > 1) {
      // loading circle: one LED at a time goes round, with a short fading tail.
      // thinking: one lap per second. breathing: exactly one lap per phase, so the dot
      // reaching the top again means "next step"; breathing out runs the other way.
      float period = spin ? 1000.0f : (float)(lms ? lms : 4000);
      float pos = fmodf((now - lt0) / period, 1.0f) * NUM_PIXELS;
      if (!strcmp(leffect, "ramp_down")) pos = NUM_PIXELS - pos;
      for (int i = 0; i < NUM_PIXELS; i++) {
        float d = fmodf(pos - i + NUM_PIXELS, (float)NUM_PIXELS);   // how far behind the head
        float f = d < 1.0f ? 1.0f : d < 2.0f ? 0.35f : d < 3.0f ? 0.12f : 0.0f;
        put(i, f);
      }
    } else {
      // everything else: half the ring (every other LED), with the effect's brightness
      for (int i = 0; i < NUM_PIXELS; i++) put(i, (i % 2 == 0) ? k : 0.0f);
    }
    px.show();
  }
  if (now - lastServo >= 20) {
    lastServo = now;
    int t, n;
    gestureAngles(now, t, n);
    sTilt.write(t);
    sNod.write(n);
  }
}
