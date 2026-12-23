#include "net.h"
#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <RTClib.h>
#include "config.h"
#include "expr.h"

extern RTC_DS3231 rtc;
static bool serverOk = false;
volatile uint32_t netPendingTime = 0;   // set by the net task, applied to the RTC by loop() (one I2C owner)

void netBegin() {
  WiFi.onEvent([](WiFiEvent_t e, WiFiEventInfo_t info) {
    if (e == ARDUINO_EVENT_WIFI_STA_GOT_IP)
      Serial.printf("[wifi] connected, ESP32 IP %s, server %s\n", WiFi.localIP().toString().c_str(), SERVER_URL);
    else if (e == ARDUINO_EVENT_WIFI_STA_DISCONNECTED)
      Serial.printf("[wifi] disconnected, reason %d (201=SSID not found/5GHz, 15/202=wrong password)\n",
                    info.wifi_sta_disconnected.reason);
  });
  Serial.printf("[wifi] connecting to \"%s\"...\n", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);          // lower latency for audio uploads
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
}

bool netOnline() { return WiFi.isConnected() && serverOk; }

static bool getAudio(const char* path, Action& out) {
  HTTPClient http;
  http.setTimeout(HTTP_TIMEOUT_MS);
  http.begin(String(SERVER_URL) + path);
  int code = http.GET();
  if (code != 200) { Serial.printf("[net] audio GET %s -> HTTP %d\n", path, code); http.end(); return false; }
  int len = http.getSize();
  if (len <= 0 || len > 4 * 1024 * 1024) { Serial.printf("[net] audio bad size %d\n", len); http.end(); return false; }
  uint8_t* buf = (uint8_t*)ps_malloc(len);
  if (!buf) { Serial.println("[net] no PSRAM for audio - set Tools > PSRAM > OPI PSRAM"); http.end(); return false; }
  WiFiClient* s = http.getStreamPtr();
  int got = 0;
  uint32_t t = millis();
  while (got < len && millis() - t < 20000) {
    int a = s->available();
    if (a > 0) {
      got += s->readBytes(buf + got, min(a, len - got));
      t = millis();
    } else {
      delay(2);
    }
  }
  http.end();
  if (got < len) { Serial.printf("[net] audio cut short %d/%d bytes\n", got, len); free(buf); return false; }
  out.audio = (int16_t*)buf;
  out.audioSamples = len / 2;
  Serial.printf("[net] reply audio %.1f s\n", out.audioSamples / 16000.0f);
  return true;
}

static void parseAction(JsonDocument& d, Action& out) {
  strlcpy(out.intent, d["intent"] | "chat", sizeof(out.intent));
  strlcpy(out.face, d["face"] | "happy", sizeof(out.face));
  strlcpy(out.effect, d["led"]["effect"] | "solid", sizeof(out.effect));
  strlcpy(out.servo, d["servo"] | "none", sizeof(out.servo));
  strlcpy(out.reply, d["reply"] | "", sizeof(out.reply));
  JsonArray rgb = d["led"]["rgb"].as<JsonArray>();
  for (int i = 0; i < 3; i++) out.rgb[i] = rgb.isNull() ? 120 : rgb[i].as<uint8_t>();
  out.remVersion = d["reminders_version"] | -1;

  out.nCues = 0;
  for (JsonVariant e : d["timeline"].as<JsonArray>()) {
    if (out.nCues >= 32) break;
    Cue& c = out.cues[out.nCues++];
    c = Cue{};
    c.t = e["t"].as<uint32_t>();
    if (!e["led"].isNull()) {
      strlcpy(c.effect, e["led"]["effect"] | "solid", sizeof(c.effect));
      for (int i = 0; i < 3; i++) c.rgb[i] = e["led"]["rgb"][i].as<uint8_t>();
      c.ms = e["led"]["ms"] | 0;
    }
    strlcpy(c.face, e["face"] | "", sizeof(c.face));
    strlcpy(c.servo, e["servo"] | "", sizeof(c.servo));
  }
}

bool netTalk(const int16_t* pcm, size_t samples, Action& out) {
  memset(&out, 0, sizeof(out));
  if (!WiFi.isConnected()) { Serial.println("[net] talk: Wi-Fi not connected"); return serverOk = false; }
  Serial.printf("[net] sending %u samples (%.1f s) to %s/api/talk\n", (unsigned)samples, samples / 16000.0f, SERVER_URL);
  HTTPClient http;
  http.setTimeout(HTTP_TIMEOUT_MS);
  http.setConnectTimeout(4000);
  http.begin(String(SERVER_URL) + "/api/talk");
  http.addHeader("Content-Type", "application/octet-stream");
  http.addHeader("X-Device-Id", DEVICE_ID);
  int code = http.POST((uint8_t*)pcm, samples * 2);
  if (code != 200) {
    Serial.printf("[net] talk HTTP %d (%s)\n", code, code < 0 ? http.errorToString(code).c_str() : "server error - check the uvicorn window");
    http.end();
    return serverOk = false;
  }
  String body = http.getString();
  http.end();
  JsonDocument d;
  if (deserializeJson(d, body)) { Serial.printf("[net] bad JSON from server: %.120s\n", body.c_str()); return serverOk = false; }
  parseAction(d, out);
  Serial.printf("[net] heard \"%s\" -> %s: %s\n", (const char*)(d["transcript"] | ""), out.intent, out.reply);
  out.ok = getAudio(d["audio_url"] | "", out);
  return serverOk = out.ok;
}

bool netTts(const char* text, Action& out) {
  memset(&out, 0, sizeof(out));
  if (!WiFi.isConnected()) return false;
  HTTPClient http;
  http.setTimeout(HTTP_TIMEOUT_MS);
  http.begin(String(SERVER_URL) + "/api/tts");
  http.addHeader("Content-Type", "application/json");
  JsonDocument req;
  req["text"] = text;
  String s;
  serializeJson(req, s);
  int code = http.POST(s);
  if (code != 200) { http.end(); return serverOk = false; }
  JsonDocument d;
  deserializeJson(d, http.getString());
  http.end();
  out.ok = getAudio(d["audio_url"] | "", out);
  return serverOk = out.ok;
}

bool netSyncTime() {
  if (!WiFi.isConnected()) return false;
  HTTPClient http;
  http.setTimeout(5000);
  http.begin(String(SERVER_URL) + "/api/time");
  if (http.GET() != 200) { http.end(); return serverOk = false; }
  JsonDocument d;
  deserializeJson(d, http.getString());
  http.end();
  uint32_t local = d["epoch"].as<uint32_t>() + d["tz_offset_s"].as<int32_t>();
  // Don't touch I2C from this task: the OLED is being drawn on the other core at the same
  // time, and two tasks on one I2C bus garble each other (that left the OLED all-white).
  netPendingTime = local;               // RTC keeps LOCAL time; loop() writes it
  Serial.printf("[net] server time %s\n", (const char*)(d["local"] | ""));
  return serverOk = true;
}

int netFetchReminders(String& json) {
  if (!WiFi.isConnected()) return -1;
  HTTPClient http;
  http.setTimeout(5000);
  http.begin(String(SERVER_URL) + "/api/reminders?compact=1");
  if (http.GET() != 200) { http.end(); serverOk = false; return -1; }
  json = http.getString();
  http.end();
  serverOk = true;
  JsonDocument d;
  if (deserializeJson(d, json)) return -1;
  return d["version"] | 0;
}

bool netAck(int id, const char* status, const char* ts) {
  if (!WiFi.isConnected()) return false;
  HTTPClient http;
  http.setTimeout(5000);
  http.begin(String(SERVER_URL) + "/api/reminders/" + id + "/ack");
  http.addHeader("Content-Type", "application/json");
  String body = String("{\"status\":\"") + status + "\",\"ts\":\"" + ts + "\"}";
  int code = http.POST(body);
  http.end();
  return serverOk = (code == 200);
}
