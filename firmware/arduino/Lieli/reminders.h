#pragma once
#include <Arduino.h>
#include <RTClib.h>

struct Reminder {
  int id;
  char kind;        // 'w' water, 'm' medicine, 'c' custom
  uint8_t hh, mm;
  bool daily;
  char date[11];    // YYYY-MM-DD for one-off
  bool enabled;
  char label[41];
};

void remindersBegin();                       // loads the last list from flash (NVS)
bool remindersLoadJson(const String& json);  // from GET /api/reminders?compact=1, also saves to NVS
int  remindersVersion();
const Reminder* remindersDue(const DateTime& now);  // returns a reminder that should fire now (once per minute)

// Acks that couldn't reach the server are queued and retried
void remindersQueueAck(int id, const char* status, const char* ts);
void remindersFlushAcks();                   // call from the network task
