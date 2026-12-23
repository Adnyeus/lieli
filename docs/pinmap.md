# Pin map (read from the PocketPal_PCB schematic, J1 = ESP32-S3-DevKitC-1-N8R8)

| Net | GPIO | Goes to | Notes |
|---|---|---|---|
| SCK | 21 | MIC2.SCK + I2S1.BCLK | **shared** by mic and amp |
| WS | 47 | MIC2.WS + I2S1.LRC | **shared** by mic and amp |
| SD | 38 | MIC1.SD (INMP441 data out) | I2S data in |
| DIN | 16 | I2S1.DIN (MAX98357A) | I2S data out |
| SD1 | 10 | I2S1.SD (MAX98357A shutdown) | firmware keeps the amp off when silent (no hiss, saves battery) |
| SDA / SCL | 8 / 9 | OLED1 + RTC1 | R5/R6 4.7k pull-ups to 3V3 |
| LED | 4 | P2 → level shifter → P1 → LED1 DIN | WS2812 at 5 V |
| PWM1 | 18 | SERVO1 | head tilt |
| PWM2 | 1 | SERVO2 | head nod |
| PTT_BTN | 11 | SW2 | active LOW, 10k pull-up + 100 nF + 3.3 V zener |
| DONE_BTN | 12 | SW3 | active LOW |
| MODE_BTN | 13 | SW4 | active LOW |
| MUTE_BTN | 14 | SW5 | active LOW |

The Gerbers don't carry net names, so this table was read off the schematic image. Check it
against the Altium netlist once before the first power-up.

## Things the firmware already accounts for

- **Shared I2S clocks:** because the mic and amp share BCLK/WS, both use one I2S port in full-duplex
  mode at one sample rate (16 kHz, 32-bit slots, left channel). The server always sends TTS
  resampled to 16 kHz for this reason.
- **The INMP441 L/R pin** is assumed to be tied to GND (left channel) through the MIC2 header. If the
  mic records silence, try `I2S_STD_SLOT_RIGHT` in `audio.cpp`.
- **The MAX98357A SD pin** is driven HIGH, which selects the left channel. That matches the left slot.
- No strapping pins (0, 3, 45, 46) or PSRAM pins (35–37 on N8R8) are used. Good.

## Hardware checks worth doing at bring-up (not firmware)

- **Power budget:** Wi-Fi TX bursts, two servos and the speaker all run from one MT3608 on a single
  Li-ion cell. If the board resets when a servo moves or audio starts, that's a brownout. Test the
  servos without load first, and keep `SPEAKER_VOLUME` moderate.
- **Q1 (IRF9540) gate drive:** with only a ~3.7 V cell, Vgs is close to this MOSFET's threshold
  range. Measure the voltage drop across Q1 under load. If it's more than a few hundred mV, a
  logic-level P-MOSFET would be a drop-in improvement on the next revision.
