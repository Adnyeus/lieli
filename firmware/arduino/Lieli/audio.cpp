#include "audio.h"
#include <ESP_I2S.h>   // Arduino-ESP32 core 3.x
#include <LittleFS.h>
#include "config.h"
#include "pins.h"

static I2SClass i2s;

enum AState : uint8_t { A_IDLE, A_REC, A_PLAY };
static volatile AState state = A_IDLE;
static volatile bool stopReq = false;

static int16_t* recBuf = nullptr;
static size_t recCap = 0;
static volatile size_t recLen = 0;

static const int16_t* playBuf = nullptr;
static size_t playLen = 0, playPos = 0;
static bool playUp2 = false, playOwn = false;
static volatile uint32_t playStart = 0;
static volatile bool muted = false;

static const int CHUNK = 256;
static int32_t frame[CHUNK];

static void ampOn(bool on) { digitalWrite(PIN_AMP_SD, (on && !muted) ? HIGH : LOW); }

static void finishPlayback() {
  memset(frame, 0, sizeof(frame));
  i2s.write((uint8_t*)frame, sizeof(frame));     // flush silence so the amp doesn't pop
  i2s.write((uint8_t*)frame, sizeof(frame));
  ampOn(false);
  if (playOwn && playBuf) free((void*)playBuf);
  playBuf = nullptr;
  playOwn = false;
  state = A_IDLE;
}

static void audioTask(void*) {
  for (;;) {
    if (stopReq) {
      stopReq = false;
      if (state == A_PLAY) finishPlayback();
    }
    if (state == A_REC) {
      size_t got = i2s.readBytes((char*)frame, sizeof(frame));
      int n = got / 4;
      for (int i = 0; i < n && recLen < recCap; i++) {
        int32_t v = frame[i] >> MIC_SHIFT;          // INMP441: 24-bit left-justified in 32-bit slot
        if (v > 32767) v = 32767;
        if (v < -32768) v = -32768;
        recBuf[recLen++] = (int16_t)v;
      }
    } else if (state == A_PLAY) {
      int n = 0;
      while (n < CHUNK - 1 && playPos < playLen) {
        int32_t s = (int32_t)playBuf[playPos] * SPEAKER_VOLUME / 256;
        if (playUp2) {
          int32_t nx = (playPos + 1 < playLen) ? (int32_t)playBuf[playPos + 1] * SPEAKER_VOLUME / 256 : s;
          frame[n++] = s << 16;
          frame[n++] = ((s + nx) / 2) << 16;          // linear interpolation 8 kHz -> 16 kHz
        } else {
          frame[n++] = s << 16;
        }
        playPos++;
      }
      if (n > 0) i2s.write((uint8_t*)frame, n * 4);  // blocks on DMA = natural pacing
      if (playPos >= playLen) finishPlayback();
    } else {
      vTaskDelay(pdMS_TO_TICKS(5));
    }
  }
}

void audioBegin() {
  pinMode(PIN_AMP_SD, OUTPUT);
  digitalWrite(PIN_AMP_SD, LOW);
  recCap = (size_t)SAMPLE_RATE * MAX_RECORD_S;
  recBuf = (int16_t*)ps_malloc(recCap * sizeof(int16_t));
  if (!recBuf) Serial.println("[audio] PSRAM alloc failed - is PSRAM enabled (OPI)?");

  i2s.setPins(PIN_I2S_BCLK, PIN_I2S_WS, PIN_I2S_DOUT, PIN_I2S_DIN);
  // 32-bit slots: INMP441 needs 64 BCLK per frame; MAX98357A accepts it too. Both use the LEFT slot
  // (INMP441 L/R tied to GND on MIC2; MAX98357A SD driven HIGH = left channel).
  if (!i2s.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT)) {
    Serial.println("[audio] I2S begin failed");
  }
  xTaskCreatePinnedToCore(audioTask, "audio", 4096, nullptr, 5, nullptr, 0);
}

void audioStartRecording() {
  audioStop();
  while (state == A_PLAY) vTaskDelay(1);
  // discard ~60 ms of stale DMA data
  for (int i = 0; i < 4; i++) i2s.readBytes((char*)frame, sizeof(frame));
  recLen = 0;
  state = A_REC;
}

size_t audioStopRecording() {
  if (state == A_REC) state = A_IDLE;
  vTaskDelay(pdMS_TO_TICKS(20));
  return recLen;
}

const int16_t* audioRecBuffer() { return recBuf; }

void audioPlay(const int16_t* buf, size_t samples, bool upsample2x, bool takeOwnership) {
  if (state == A_PLAY) {
    stopReq = true;
    while (state == A_PLAY) vTaskDelay(1);
  }
  if (state == A_REC) state = A_IDLE;
  playBuf = buf;
  playLen = samples;
  playPos = 0;
  playUp2 = upsample2x;
  playOwn = takeOwnership;
  ampOn(true);
  delay(5);                       // MAX98357A wake-up
  playStart = millis();
  state = A_PLAY;
}

bool audioPlayFile(const char* path) {
  File f = LittleFS.open(path, "r");
  if (!f) {
    Serial.printf("[audio] missing %s (did you upload the filesystem image?)\n", path);
    return false;
  }
  size_t bytes = f.size();
  int16_t* buf = (int16_t*)ps_malloc(bytes);
  if (!buf) { f.close(); return false; }
  f.read((uint8_t*)buf, bytes);
  f.close();
  audioPlay(buf, bytes / 2, true, true);
  return true;
}

void audioStop() {
  if (state == A_PLAY) {
    stopReq = true;
    uint32_t t = millis();
    while (state == A_PLAY && millis() - t < 200) vTaskDelay(1);
  }
}

bool audioIsPlaying() { return state == A_PLAY; }
uint32_t audioPlayStartMs() { return playStart; }

void audioSetMuted(bool m) {
  muted = m;
  if (m) digitalWrite(PIN_AMP_SD, LOW);
  else if (state == A_PLAY) digitalWrite(PIN_AMP_SD, HIGH);
}
bool audioMuted() { return muted; }
