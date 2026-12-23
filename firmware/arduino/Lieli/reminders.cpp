#include "reminders.h"
#include <ArduinoJson.h>
#include <Preferences.h>
#include "net.h"

static Reminder rem[16];
static int nRem = 0, ver = -1;
static Preferences prefs;
static int lastFiredId = -1;
static uint32_t lastFiredKey = 0;   // day*1440 + minute

struct PendingAck { int id; char status[8]; char ts[20]; };
static PendingAck pend[16];
static int nPend = 0;
static portMUX_TYPE pmux = portMUX_INITIALIZER_UNLOCKED;

static bool parse(const String& json) {
  JsonDocument d;
  if (deserializeJson(d, json)) return false;
  nRem = 0;
  for (JsonVariant r : d["items"].as<JsonArray>()) {
    if (nRem >= 16) break;
    Reminder& x = rem[nRem];
    x.id = r["id"] | 0;
    const char* k = r["k"] | "c";
    x.kind = k[0];
    const char* t = r["t"] | "00:00";
    x.hh = atoi(t);
    x.mm = atoi(t + 3);
    const char* rp = r["r"] | "d";
    x.daily = rp[0] == 'd';
    strlcpy(x.date, r["d"] | "", sizeof(x.date));
    x.enabled = (r["e"] | 1) != 0;
    strlcpy(x.label, r["l"] | "", sizeof(x.label));
    nRem++;
  }
  ver = d["version"] | 0;
  return true;
}

void remindersBegin() {
  prefs.begin("pocketpal", false);
  String j = prefs.getString("rem", "");
  if (j.length() && parse(j)) Serial.printf("[rem] %d reminders from flash (v%d)\n", nRem, ver);
}

bool remindersLoadJson(const String& json) {
  if (!parse(json)) return false;
  prefs.putString("rem", json);
  Serial.printf("[rem] synced %d reminders (v%d)\n", nRem, ver);
  return true;
}

int remindersVersion() { return ver; }

const Reminder* remindersDue(const DateTime& now) {
  char today[11];
  snprintf(today, sizeof(today), "%04d-%02d-%02d", now.year(), now.month(), now.day());
  uint32_t key = (now.unixtime() / 86400) * 1440 + now.hour() * 60 + now.minute();
  for (int i = 0; i < nRem; i++) {
    Reminder& r = rem[i];
    if (!r.enabled || r.hh != now.hour() || r.mm != now.minute()) continue;
    if (!r.daily && r.date[0] && strcmp(r.date, today) != 0) continue;
    if (lastFiredId == r.id && lastFiredKey == key) continue;
    lastFiredId = r.id;
    lastFiredKey = key;
    if (!r.daily) r.enabled = false;   // don't refire a one-off before the next sync
    return &r;
  }
  return nullptr;
}

void remindersQueueAck(int id, const char* status, const char* ts) {
  PendingAck a;
  a.id = id;
  strlcpy(a.status, status, sizeof(a.status));
  strlcpy(a.ts, ts, sizeof(a.ts));
  portENTER_CRITICAL(&pmux);
  if (nPend < 16) pend[nPend++] = a;
  portEXIT_CRITICAL(&pmux);
}

void remindersFlushAcks() {   // runs in the network task
  for (;;) {
    PendingAck a;
    portENTER_CRITICAL(&pmux);
    bool have = nPend > 0;
    if (have) a = pend[0];
    portEXIT_CRITICAL(&pmux);
    if (!have || !netAck(a.id, a.status, a.ts)) return;
    portENTER_CRITICAL(&pmux);
    memmove(pend, pend + 1, sizeof(PendingAck) * (nPend - 1));
    nPend--;
    portEXIT_CRITICAL(&pmux);
  }
}
