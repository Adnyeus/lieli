#pragma once
#include <Arduino.h>

// Full-duplex I2S on one port (mic + amp share BCLK/WS). Runs in its own task on core 0.
void audioBegin();

// Recording (push-to-talk). Samples are 16 kHz int16 mono in PSRAM.
void audioStartRecording();
size_t audioStopRecording();          // returns number of samples
const int16_t* audioRecBuffer();

// Playback. buf must stay valid until done; if takeOwnership, it is free()d afterwards.
// upsample2x: buf is 8 kHz (offline clips) and is upsampled to 16 kHz on the fly.
void audioPlay(const int16_t* buf, size_t samples, bool upsample2x, bool takeOwnership);
bool audioPlayFile(const char* path);  // LittleFS 8 kHz clip, e.g. "/clips/water.pcm"
void audioStop();
bool audioIsPlaying();
uint32_t audioPlayStartMs();           // millis() when the current playback started

void audioSetMuted(bool m);
bool audioMuted();
