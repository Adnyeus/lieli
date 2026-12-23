#pragma once
#include <Arduino.h>

// LED effects + servo gestures + a timeline of cues synced to audio playback.
void exprBegin();
void ledSet(uint8_t r, uint8_t g, uint8_t b, const char* effect, uint32_t ms = 0);  // off solid pulse breathe ramp_up ramp_down blink
void servoGesture(const char* name);   // none nod nod_slow tilt shake shake_small
void exprUpdate();                     // call every loop

struct Cue { uint32_t t; uint8_t rgb[3]; char effect[12]; uint32_t ms; char face[12]; char servo[12]; };
void timelineClear();
void timelineAdd(const Cue& c);
void timelineStart(uint32_t startMs);  // usually audioPlayStartMs()
bool timelineLoadFile(const char* path);  // offline exercise timeline JSON from LittleFS
