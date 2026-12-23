/*
  INMP441 standalone test for Lieli (ESP32-S3, Arduino core 3.x)
  ---------------------------------------------------------------
  What it does
    1. Live level meter: prints RMS level, peak and a bar every 100 ms.
       Open Serial Monitor (115200) for the bar, or Tools > Serial Plotter for a graph.
    2. Diagnoses common faults (all zeros, stuck value, DC only).
    3. Hold PTT (GPIO11) to record up to 3 s, release to play it back through
       the MAX98357A speaker. This checks mic + amp + shared clock in one go.
       Type 'r' in Serial Monitor to do the same without the button (records 3 s).

  Wiring (same as the Lieli PCB)
    INMP441 SCK -> GPIO21   (shared with MAX98357A BCLK)
    INMP441 WS  -> GPIO47   (shared with MAX98357A LRC)
    INMP441 SD  -> GPIO38
    INMP441 L/R -> GND      (left slot; if tied to 3V3, change SLOT below to I2S_STD_SLOT_RIGHT)
    INMP441 VDD -> 3V3, GND -> GND
    MAX98357A DIN -> GPIO16, SD -> GPIO10 (HIGH = on)

  Board settings: ESP32S3 Dev Module, PSRAM: OPI PSRAM (needed for the 3 s buffer).
*/
#include <ESP_I2S.h>

#define PIN_BCLK   21
#define PIN_WS     47
#define PIN_DIN    38   // mic data in
#define PIN_DOUT   16   // amp data out
#define PIN_AMP_SD 10
#define PIN_PTT    11   // active low

#define SAMPLE_RATE  16000
#define SLOT         I2S_STD_SLOT_LEFT
#define REC_SECONDS  3
#define GAIN_SHIFT   14   // 32-bit word -> 16-bit sample. Lower (e.g. 12) = louder playback.

I2SClass i2s;
int16_t *rec = nullptr;
const size_t REC_MAX = SAMPLE_RATE * REC_SECONDS;

static inline int16_t toS16(int32_t raw) {
  int32_t v = raw >> GAIN_SHIFT;
  if (v > 32767) v = 32767;
  if (v < -32768) v = -32768;
  return (int16_t)v;
}

void setup() {
  Serial.begin(115200);
  delay(1500);
  Serial.println("\n=== INMP441 test ===");

  pinMode(PIN_PTT, INPUT_PULLUP);
  pinMode(PIN_AMP_SD, OUTPUT);
  digitalWrite(PIN_AMP_SD, LOW);          // amp off while metering (avoids hiss)

  i2s.setPins(PIN_BCLK, PIN_WS, PIN_DOUT, PIN_DIN);
  if (!i2s.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO, SLOT)) {
    Serial.println("[ERR] I2S begin failed - check the pin numbers and that core 3.x is installed");
    while (true) delay(1000);
  }

  rec = (int16_t *)ps_malloc(REC_MAX * sizeof(int16_t));
  if (!rec) rec = (int16_t *)malloc(REC_MAX * sizeof(int16_t));
  Serial.println(rec ? "[ok] record buffer ready" : "[warn] no memory for recording - meter only");

  // throw away the first ~200 ms: the INMP441 outputs garbage while it wakes up
  int32_t junk[256];
  for (int i = 0; i < 12; i++) i2s.readBytes((char *)junk, sizeof(junk));

  Serial.println("Speak, clap or tap near the mic. Hold PTT (or type 'r') to record + play back.\n");
}

// ---------- live meter ----------
void meter() {
  static int32_t buf[1600];                    // 100 ms at 16 kHz
  size_t got = i2s.readBytes((char *)buf, sizeof(buf)) / 4;
  if (got == 0) { Serial.println("[ERR] no data from I2S"); delay(500); return; }

  double sum = 0, mean = 0;
  int32_t peak = 0, first = buf[0];
  bool allSame = true, allZero = true;
  for (size_t i = 0; i < got; i++) mean += toS16(buf[i]);
  mean /= got;
  for (size_t i = 0; i < got; i++) {
    if (buf[i] != first) allSame = false;
    if (buf[i] != 0) allZero = false;
    double s = toS16(buf[i]) - mean;           // remove DC offset
    sum += s * s;
    int32_t a = abs((int)s);
    if (a > peak) peak = a;
  }
  double rms = sqrt(sum / got);
  double db = 20.0 * log10(rms + 1e-9);        // dB relative to 1 LSB (quiet room ~ 20-35, speech ~ 45-65)

  // Serial Plotter-friendly line first, then a readable bar
  Serial.printf("rms:%.0f peak:%d dB:%.1f\t", rms, peak, db);
  int bars = constrain((int)((db - 20) / 1.5), 0, 40);
  Serial.print('|');
  for (int i = 0; i < 40; i++) Serial.print(i < bars ? '#' : ' ');
  Serial.print('|');

  if (allZero)            Serial.print("  <- ALL ZERO: check SD->GPIO38, VDD 3V3, L/R pin, or try SLOT RIGHT");
  else if (allSame)       Serial.printf("  <- STUCK at 0x%08X: SD pin floating or wrong pin", (unsigned)first);
  else if (fabs(mean) > 3000 && rms < 5) Serial.print("  <- DC only, no audio: mic may be damaged");
  Serial.println();
}

// ---------- record + playback ----------
void recordAndPlay(bool byButton) {
  if (!rec) return;
  Serial.println(byButton ? "[rec] recording... release PTT to stop" : "[rec] recording 3 s...");
  size_t n = 0;
  int32_t chunk[256];
  uint32_t t0 = millis();
  while (n < REC_MAX) {
    if (byButton && digitalRead(PIN_PTT) == HIGH) break;
    if (!byButton && millis() - t0 > REC_SECONDS * 1000) break;
    size_t got = i2s.readBytes((char *)chunk, sizeof(chunk)) / 4;
    for (size_t i = 0; i < got && n < REC_MAX; i++) rec[n++] = toS16(chunk[i]);
  }
  // remove DC so playback doesn't thump
  long long m = 0; for (size_t i = 0; i < n; i++) m += rec[i]; m = n ? m / (long long)n : 0;
  int32_t pk = 1;
  for (size_t i = 0; i < n; i++) { rec[i] -= m; pk = max(pk, (int32_t)abs(rec[i])); }
  Serial.printf("[rec] %u samples (%.2f s), peak %d\n", (unsigned)n, n / (float)SAMPLE_RATE, (int)pk);

  // normalise to ~70% full scale so quiet recordings are audible
  float g = min(20.0f, 23000.0f / pk);
  static int32_t out[256];
  digitalWrite(PIN_AMP_SD, HIGH);
  delay(10);
  Serial.printf("[play] playing back (gain x%.1f)...\n", g);
  for (size_t i = 0; i < n; i += 256) {
    size_t k = min((size_t)256, n - i);
    for (size_t j = 0; j < k; j++) out[j] = (int32_t)(rec[i + j] * g) << 16;   // 16-bit into the top of the 32-bit slot
    i2s.write((uint8_t *)out, k * 4);
  }
  memset(out, 0, sizeof(out));
  for (int i = 0; i < 8; i++) i2s.write((uint8_t *)out, sizeof(out));  // flush with silence
  delay(50);
  digitalWrite(PIN_AMP_SD, LOW);
  Serial.println("[play] done\n");
  while (digitalRead(PIN_PTT) == LOW) delay(10);
}

void loop() {
  if (digitalRead(PIN_PTT) == LOW) { delay(30); if (digitalRead(PIN_PTT) == LOW) recordAndPlay(true); }
  if (Serial.available()) { char c = Serial.read(); if (c == 'r' || c == 'R') recordAndPlay(false); }
  meter();
}
