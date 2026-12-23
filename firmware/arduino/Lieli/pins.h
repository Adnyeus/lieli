// PocketPal PCB pin map, read from the PocketPal_PCB schematic (ESP32-S3-DevKitC-1-N8R8, J1).
// If you change the schematic, change it here only.
#pragma once

// ---- I2S: INMP441 mic + MAX98357A amp SHARE the bit clock and word select ----
// (MIC2.SCK/WS and I2S1.SCK/WS are the same nets) -> one I2S port, full duplex, one sample rate.
#define PIN_I2S_BCLK   21   // net SCK  -> INMP441 SCK + MAX98357A BCLK
#define PIN_I2S_WS     47   // net WS   -> INMP441 WS  + MAX98357A LRC
#define PIN_I2S_DIN    38   // net SD   <- INMP441 SD (mic data into ESP32)
#define PIN_I2S_DOUT   16   // net DIN  -> MAX98357A DIN (speaker data out of ESP32)
#define PIN_AMP_SD     10   // net SD1  -> MAX98357A SD (HIGH = on, left channel; LOW = shutdown)

// ---- I2C: SSD1306 OLED (0x3C) + DS3231 RTC (0x68), 4.7k pull-ups R5/R6 on board ----
#define PIN_SDA         8
#define PIN_SCL         9

// ---- WS2812B, via the level shifter on P1/P2 (GPIO4 -> LED -> LED1 at 5 V) ----
#define PIN_LED         4
#define NUM_PIXELS      12  // 12-LED WS2812 ring on the LED1 header

// ---- Servos (powered from 5V_SYS) ----
#define PIN_SERVO_TILT 18   // SERVO1 / PWM1 : head roll (tilt left/right)
#define PIN_SERVO_NOD   1   // SERVO2 / PWM2 : head pitch (nod)

// ---- Buttons: 10k pull-up to 3V3 + 100nF + 3.3V zener on board -> ACTIVE LOW ----
#define PIN_BTN_PTT    11   // SW2 PTT_BTN   push-to-talk
#define PIN_BTN_DONE   12   // SW3 DONE_BTN  confirm reminder / pet
#define PIN_BTN_MODE   13   // SW4 MODE_BTN  breathing exercise
#define PIN_BTN_MUTE   14   // SW5 MUTE_BTN  mute
