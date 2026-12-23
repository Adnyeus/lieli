// Lieli (PocketPal) firmware - ESP32-S3-DevKitC-1-N8R8 on the PocketPal PCB.  Arduino IDE version.
// Board: "ESP32S3 Dev Module" (esp32 by Espressif >= 3.0). See INSTRUCTIONS.txt for the Tools menu settings.
//
//  PTT (hold)   talk -> PC server (STT -> safety -> LLM/scripts -> TTS) -> speak + face/LED/servo
//  DONE         confirm the active reminder, otherwise "pet" PocketPal
//  MODE         box breathing (offline, from flash); long press = 5-4-3-2-1 grounding
//  MUTE         mute/unmute; long press = show Wi-Fi/IP/time on the OLED
//
// Works offline: reminders fire from the DS3231 using the last synced list, exercises and
// affirmations play from LittleFS clips. Network calls run in their own task so the eyes
// keep blinking while PocketPal "thinks".
#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <LittleFS.h>
#include <RTClib.h>
#include "config.h"
#include "pins.h"
#include "audio.h"
#include "face.h"
#include "expr.h"
#include "net.h"
#include "reminders.h"

RTC_DS3231 rtc;
static bool rtcOk = false;

// ------------------------------------------------------------------ buttons (active LOW)
struct Button {
  uint8_t pin;
  bool down = false, longFired = false;
  uint32_t t0 = 0, lastChange = 0;
  bool pressed = false, released = false, shortPress = false, longPress = false;
  void begin() { pinMode(pin, INPUT); }   // external 10k pull-up + RC on the PCB
  void update() {
    pressed = released = shortPress = longPress = false;
    bool now = digitalRead(pin) == LOW;
    uint32_t ms = millis();
    if (now != down && ms - lastChange > 25) {
      lastChange = ms;
      down = now;
      if (down) { pressed = true; t0 = ms; longFired = false; }
      else { released = true; if (!longFired) shortPress = true; }
    }
    if (down && !longFired && ms - t0 > 900) { longFired = true; longPress = true; }
  }
};
static Button bPtt{PIN_BTN_PTT}, bDone{PIN_BTN_DONE}, bMode{PIN_BTN_MODE}, bMute{PIN_BTN_MUTE};

// ------------------------------------------------------------------ network task
enum NetJob : uint8_t { J_NONE, J_TALK, J_TTS };
static volatile NetJob job = J_NONE;
static NetJob lastJob = J_NONE;
static volatile bool jobDone = false;
static Action result;                    // written by net task, read by main after jobDone
static size_t talkSamples = 0;
static char ttsText[96];
static volatile bool remJsonReady = false;
static String remJson;
static volatile bool forceRemSync = true;

static void netTask(void*) {
  uint32_t lastRem = 0, lastTime = 0;
  bool timeSynced = false;
  for (;;) {
    if (job == J_TALK) {
      netTalk(audioRecBuffer(), talkSamples, result);
      job = J_NONE; jobDone = true;
    } else if (job == J_TTS) {
      netTts(ttsText, result);
      job = J_NONE; jobDone = true;
    } else if (WiFi.isConnected()) {
      uint32_t now = millis();
      if (!timeSynced || now - lastTime > 6UL * 3600 * 1000) {
        if (rtcOk && netSyncTime()) { timeSynced = true; lastTime = now; }
      }
      if (forceRemSync || now - lastRem > 60000) {
        forceRemSync = false;
        lastRem = now;
        String j;
        int v = netFetchReminders(j);
        if (v >= 0 && v != remindersVersion() && !remJsonReady) { remJson = j; remJsonReady = true; }
      }
      remindersFlushAcks();
    }
    vTaskDelay(pdMS_TO_TICKS(50));
  }
}

// ------------------------------------------------------------------ app state
enum AppState { S_IDLE, S_LISTEN, S_THINK, S_SPEAK, S_REMIND };
static AppState app = S_IDLE;
static const Reminder* activeRem = nullptr;
static Reminder activeCopy;
static uint32_t remStart = 0, remLastChime = 0, idleSince = 0;

static void goIdle() {
  app = S_IDLE;
  idleSince = millis();
  ledSet(0, 0, 0, "off");
}

static void nowStr(char* buf, size_t n) {
  DateTime t = rtcOk ? rtc.now() : DateTime(2026, 1, 1, 0, 0, 0);
  snprintf(buf, n, "%04d-%02d-%02dT%02d:%02d:%02d", t.year(), t.month(), t.day(), t.hour(), t.minute(), t.second());
}

static void playClipAndShow(const char* clip, const char* faceName, uint8_t r, uint8_t g, uint8_t b, const char* fx) {
  faceSet(faceName);
  ledSet(r, g, b, fx);
  char path[40];
  snprintf(path, sizeof(path), "/clips/%s.pcm", clip);
  if (audioPlayFile(path)) app = S_SPEAK;
}

static void startExercise(const char* name) {   // "box" or "g54321"
  char p1[32], p2[32];
  snprintf(p1, sizeof(p1), "/clips/ex_%s.pcm", name);
  snprintf(p2, sizeof(p2), "/clips/ex_%s.json", name);
  faceSet("calm");
  ledSet(40, 110, 255, "breathe");
  bool tl = timelineLoadFile(p2);
  if (audioPlayFile(p1)) {
    if (tl) timelineStart(audioPlayStartMs());
    app = S_SPEAK;
  }
}

static void offlineReply() {
  // No server: be honest, then offer a scripted affirmation
  static const char* aff[] = {"affirm_0", "affirm_1", "affirm_2", "affirm_3", "affirm_4", "affirm_5"};
  playClipAndShow(random(2) ? aff[random(6)] : "offline", "love", 255, 120, 40, "pulse");
  servoGesture("tilt");
}

static void fireReminder(const Reminder* r) {
  activeCopy = *r;
  activeRem = &activeCopy;
  remStart = remLastChime = millis();
  app = S_REMIND;
  faceSet("excited");
  servoGesture("nod");
  if (r->kind == 'w') { ledSet(0, 160, 255, "pulse"); audioPlayFile("/clips/water.pcm"); }
  else if (r->kind == 'm') { ledSet(255, 80, 200, "pulse"); audioPlayFile("/clips/medicine.pcm"); }
  else {
    ledSet(0, 220, 120, "pulse");
    if (netOnline() && job == J_NONE) {
      snprintf(ttsText, sizeof(ttsText), "Reminder: %s.", r->label);
      jobDone = false; lastJob = J_TTS; job = J_TTS;
    } else {
      audioPlayFile("/clips/hello.pcm");
    }
  }
  faceShowText("Reminder!", r->kind == 'c' ? String(r->label) : String(r->kind == 'w' ? "Drink water" : "Medicine"), 2500);
  Serial.printf("[rem] firing #%d (%c)\n", r->id, r->kind);
}

// ------------------------------------------------------------------ setup / loop
void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\n=== Lieli ===");
  bPtt.begin(); bDone.begin(); bMode.begin(); bMute.begin();

  Wire.begin(PIN_SDA, PIN_SCL, 100000);   // 100 kHz: more robust over the jumper wires to the lid
  Serial.print("[i2c] found:");
  for (uint8_t a = 1; a < 127; a++) { Wire.beginTransmission(a); if (Wire.endTransmission() == 0) Serial.printf(" 0x%02X", a); }
  Serial.println("   (OLED = 0x3C/0x3D, RTC = 0x68, 0x57 = RTC EEPROM)");
  faceBegin();
  faceShowText("Lieli", "waking up...", 1500);
  rtcOk = rtc.begin(&Wire);
  if (!rtcOk) Serial.println("[rtc] DS3231 not found");
  else if (rtc.lostPower()) Serial.println("[rtc] lost power - waiting for server time");

  if (!LittleFS.begin(false)) Serial.println("[fs] LittleFS mount failed - upload the filesystem image");
  audioBegin();
  exprBegin();
  remindersBegin();
  netBegin();
  xTaskCreatePinnedToCore(netTask, "net", 8192, nullptr, 3, nullptr, 0);

  faceSet("happy");
  audioPlayFile("/clips/hello.pcm");
  app = S_SPEAK;
}

void loop() {
  bPtt.update(); bDone.update(); bMode.update(); bMute.update();
  uint32_t now = millis();

  // apply server time here: loop() is the only code that touches the I2C bus
  if (netPendingTime) {
    uint32_t t = netPendingTime; netPendingTime = 0;
    if (rtcOk) { rtc.adjust(DateTime(t)); Serial.println("[rtc] set from server"); }
  }

  // apply reminder list fetched by the net task (main owns the reminder array)
  if (remJsonReady) { remindersLoadJson(remJson); remJsonReady = false; }

  // ---- push-to-talk
  if (bPtt.pressed && app != S_THINK) {
    audioStop();
    timelineClear();
    audioStartRecording();
    app = S_LISTEN;
    faceSet("listening");
    ledSet(255, 255, 255, "solid");
  }
  if (bPtt.released && app == S_LISTEN) {
    size_t n = audioStopRecording();
    if (n < (size_t)SAMPLE_RATE * MIN_RECORD_MS / 1000) {
      faceSet("neutral");
      goIdle();
    } else if (!WiFi.isConnected()) {
      Serial.printf("[talk] offline reply: Wi-Fi not connected (status %d)\n", (int)WiFi.status());
      offlineReply();
    } else {
      talkSamples = n;
      jobDone = false;
      lastJob = J_TALK;
      job = J_TALK;
      app = S_THINK;
      faceSet("thinking");
      ledSet(180, 120, 255, "spin");
    }
  }

  // ---- network result
  if (jobDone) {
    jobDone = false;
    if (result.ok && result.audio) {
      timelineClear();
      if (lastJob == J_TALK) {
        faceSet(result.face);
        ledSet(result.rgb[0], result.rgb[1], result.rgb[2], result.effect);
        servoGesture(result.servo);
        for (int i = 0; i < result.nCues; i++) timelineAdd(result.cues[i]);
      }
      audioPlay(result.audio, result.audioSamples, false, true);   // audio task frees it
      result.audio = nullptr;
      timelineStart(audioPlayStartMs());
      if (result.remVersion >= 0 && result.remVersion != remindersVersion()) forceRemSync = true;
      if (app != S_REMIND) app = S_SPEAK;
    } else if (app == S_THINK) {
      Serial.println("[talk] offline reply: server request failed (see [net] lines above)");
      offlineReply();
    } else if (app == S_REMIND) {
      audioPlayFile("/clips/hello.pcm");   // custom-reminder TTS failed
    }
  }

  // ---- done button
  if (bDone.shortPress) {
    if (app == S_REMIND && activeRem) {
      char ts[24];
      nowStr(ts, sizeof(ts));
      remindersQueueAck(activeRem->id, "done", ts);
      playClipAndShow(activeRem->kind == 'm' ? "ack_medicine" : "ack_water", "love", 255, 120, 160, "pulse");
      servoGesture("nod");
      activeRem = nullptr;
    } else if (app == S_IDLE || app == S_SPEAK) {
      playClipAndShow("pet", "love", 255, 100, 150, "pulse");
      servoGesture("tilt");
    }
  }

  // ---- mode button
  if (bMode.shortPress && app != S_THINK && app != S_LISTEN) startExercise("box");
  if (bMode.longPress && app != S_THINK && app != S_LISTEN) startExercise("g54321");

  // ---- mute button
  if (bMute.shortPress) {
    bool m = !audioMuted();
    if (m) { audioStop(); audioSetMuted(true); faceShowText("Muted", "", 1200); }
    else { audioSetMuted(false); audioPlayFile("/clips/unmuted.pcm"); }
  }
  if (bMute.longPress) {
    char t[24] = "no RTC";
    if (rtcOk) { DateTime d = rtc.now(); snprintf(t, sizeof(t), "%02d:%02d  rem v%d", d.hour(), d.minute(), remindersVersion()); }
    faceShowText(WiFi.isConnected() ? WiFi.localIP().toString() : String("Wi-Fi: offline"), String(t) + (netOnline() ? " srv ok" : " no srv"), 4000);
  }

  // ---- reminders (once a second, from the RTC)
  static uint32_t lastRemCheck = 0;
  if (rtcOk && now - lastRemCheck > 1000) {
    lastRemCheck = now;
    const Reminder* r = remindersDue(rtc.now());
    if (r && app != S_LISTEN && app != S_THINK) fireReminder(r);
  }
  if (app == S_REMIND && activeRem) {
    if (now - remStart > REMINDER_GIVEUP_S * 1000UL) {
      char ts[24];
      nowStr(ts, sizeof(ts));
      remindersQueueAck(activeRem->id, "missed", ts);
      activeRem = nullptr;
      faceSet("sleepy");
      goIdle();
    } else if (now - remLastChime > REMINDER_RECHIME_S * 1000UL && !audioIsPlaying()) {
      remLastChime = now;
      servoGesture("nod");
      audioPlayFile(activeRem->kind == 'm' ? "/clips/medicine.pcm" : "/clips/water.pcm");
    }
  }

  // ---- end of speech
  if (app == S_SPEAK && !audioIsPlaying()) {
    if (activeRem) app = S_REMIND;
    else { goIdle(); faceSet("happy"); }
  }
  if (app == S_IDLE) {
    if (now - idleSince > 8000 && strcmp(faceGet(), "neutral") && strcmp(faceGet(), "sleepy")) faceSet("neutral");
    if (now - idleSince > 300000) faceSet("sleepy");   // dozes after 5 min alone
  }

  faceUpdate();
  exprUpdate();
  delay(2);
}
