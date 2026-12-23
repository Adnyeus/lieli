#pragma once
#include <Arduino.h>
#include "expr.h"

struct Action {
  bool ok;
  char intent[16];
  char face[12];
  uint8_t rgb[3];
  char effect[12];
  char servo[12];
  int remVersion;
  int16_t* audio;      // PSRAM, 16 kHz; ownership passes to audioPlay()
  size_t audioSamples;
  char reply[160];     // first part of the reply, for the serial log
  Cue cues[32];        // timeline, applied by the main loop (not touched from the net task)
  int nCues;
};

void netBegin();
bool netOnline();       // Wi-Fi up AND last server call succeeded

// Blocking calls - main.cpp runs them from a background task so the face keeps animating.
bool netTalk(const int16_t* pcm, size_t samples, Action& out);   // POST /api/talk, then GET audio
extern volatile uint32_t netPendingTime;                          // local epoch waiting to be written to the RTC
bool netSyncTime();                                              // GET /api/time -> DS3231
int  netFetchReminders(String& json);                            // returns server version or -1
bool netAck(int id, const char* status, const char* ts);
bool netTts(const char* text, Action& out);                      // custom reminder labels
