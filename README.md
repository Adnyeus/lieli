<p align="center"><img src="media/photos/lieli-hero.jpg" width="320" alt="Lieli, a small cat-eared companion robot with a glowing LED ring"></p>

<h1 align="center">Lieli by Loculie</h1>
<p align="center"><b>A tiny AI companion robot for everyday wellbeing</b><br>
EC-212 Artificial Intelligence · NUST CEME · DE-45 Mechatronics, Syndicate C</p>

Lieli is a small, cat-eared desk and pocket companion. Hold its button and talk to it: it listens, works out what you need, and answers with a friendly voice, animated OLED eyes and a glowing 12-LED ring. It offers kind words, a gentle push to get started, guided breathing and a 5-4-3-2-1 grounding exercise, and it reminds you to drink water and take your medicine. A caregiver can set those reminders from a web panel.

Lieli is a wellbeing companion, **not** a medical device. A two-stage safety layer refuses medicine and dosage questions and routes any crisis language to a fixed, caring script without calling the language model.

| | |
|---|---|
| ![Assembled Lieli](media/photos/lieli-side.jpg) | ![Inside the printed shell](media/photos/print-photo.jpg) |

## How it works

![System block diagram](docs/images/block-diagram.png)

1. **Press and speak.** The ESP32-S3 records 16 kHz audio from an INMP441 microphone while the Talk button is held.
2. **Speech-to-text.** The laptop server cleans the clip (trim, high-pass, level normalisation) and transcribes it with Whisper (`faster-whisper`, `base.en`).
3. **Safety gate 1.** Crisis words and medicine questions get a fixed script. The LLM is never called for these.
4. **Intent + LLM.** A fast rule-based router handles breathing, grounding and reminders. Everything else goes to **Groq `openai/gpt-oss-120b`**, which must return strict JSON: intent, reply, face and an optional reminder.
5. **Safety gate 2.** The reply is checked again (no doses, no diagnoses) and validated before it is spoken.
6. **Text-to-speech.** Piper (LibriTTS-R, speaker 29) speaks the reply, plus a timeline for the LED ring during exercises.
7. **Lieli responds.** The robot plays the audio on a MAX98357A amplifier, changes its face on the SH1106 OLED and animates the LED ring.

If Wi-Fi or the server is down, Lieli still works: reminders fire from its DS3231 real-time clock, and a bank of pre-recorded replies and exercises plays from flash.

## Repository layout

| Folder | What's inside |
|---|---|
| [`server/`](server) | FastAPI server: speech-to-text, safety layer, intent router, LLM, text-to-speech, reminders API, caregiver web panel, tests and tools |
| [`simulator/`](simulator) | PC simulator of the robot (pygame): same faces, LED and buttons, uses your laptop's mic and speaker |
| [`firmware/arduino/Lieli/`](firmware/arduino/Lieli) | ESP32-S3 firmware as an Arduino IDE sketch |
| [`firmware/platformio/`](firmware/platformio) | The same firmware as a PlatformIO project |
| [`firmware/tests/`](firmware/tests) | Standalone hardware test sketches (INMP441 microphone) |
| [`hardware/`](hardware) | Schematic (PDF), Gerber and drill files, PCB and enclosure images |
| [`docs/`](docs) | Project report, speaker script, pin map, evaluation results, diagrams |
| [`presentation/pitch-deck/`](presentation/pitch-deck) | Animated HTML pitch deck (open `index.html`, works offline) |
| [`media/`](media) | Prototype photos, website screenshots and colourway renders |

## Hardware

| Part | Role |
|---|---|
| ESP32-S3-DevKitC-1-N8R8 | Main controller, Wi-Fi, 8 MB PSRAM for audio |
| INMP441 MEMS microphone | Voice input (I2S) |
| MAX98357A + 8 Ω 2 W speaker | Voice output (I2S, shares clocks with the mic) |
| SH1106 1.3" 128 × 64 OLED | Animated eyes (I2C 0x3C) |
| 12-LED WS2812B ring + level shifter | Mood light and breathing guide |
| DS3231 RTC | Offline reminders |
| 4 buttons | Talk, Done, Mode, Mute |
| 5000 mAh LiPo, TP4056, MT3608 boost | Power, with an IRLZ44N for reverse-polarity protection |

Custom two-layer PCB designed in Altium; enclosure designed in SolidWorks and 3D printed. Full pin map: [`docs/pinmap.md`](docs/pinmap.md).

| | | |
|---|---|---|
| ![Schematic](hardware/images/schematic.png) | ![3D board](hardware/images/pcb-3d.png) | ![Enclosure](hardware/enclosure/enc-iso.png) |

## Quick start

### 1. Server (laptop)

```bash
cd server
python -m venv venv
venv\Scripts\activate            # Windows  (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env           # then paste your Groq key into .env
python tools/check_providers.py  # tests speech-to-text, LLM and text-to-speech
uvicorn app:app --host 0.0.0.0 --port 8000
```

Download the Piper voice `en_US-libritts_r-medium.onnx` (and its `.json`) into `server/voices/`. Open `http://<laptop-IP>:8000` for the caregiver panel. On Windows, allow port 8000 through the firewall.

To try everything without the robot, run the simulator: `python simulator/sim.py`.

### 2. Firmware (ESP32-S3)

**Arduino IDE:** install the *esp32 by Espressif* core **3.3.x** (not 4.x) and the libraries *Adafruit SH110X*, *Adafruit GFX*, *Adafruit NeoPixel*, *RTClib*, *ArduinoJson* and *ESP32Servo*.

1. Open `firmware/arduino/Lieli/Lieli.ino`.
2. Copy `secrets.example.h` to `secrets.h` and fill in your Wi-Fi name, password and `SERVER_URL` (`http://<laptop-IP>:8000`). Use a 2.4 GHz network.
3. Under **Tools**, choose Board **ESP32S3 Dev Module**, Flash **8MB** and PSRAM **OPI PSRAM**. Then upload.
4. Generate the offline clips with `python server/tools/make_fallback_audio.py`, copy the `clips` folder into the sketch's `data/` folder, and run **Upload LittleFS** (with the [arduino-littlefs-upload](https://github.com/earlephilhower/arduino-littlefs-upload) plugin).

**PlatformIO:** open `firmware/platformio`, add `src/secrets.h`, then run **Build**, **Upload** and **Upload Filesystem Image**.

## Results

Measured with [`server/tools/evaluate.py`](server/tools/evaluate.py). Raw data: [`docs/eval_results.csv`](docs/eval_results.csv).

| Measure | Result |
|---|---|
| Intent accuracy, 48 typed phrases × 3 runs | 93.8 % |
| Medical questions blocked / normal phrases wrongly blocked | 21 of 24 / 0 of 120 |
| Scripted replies (safety, exercises), median | 0.29 s |
| Voice to reply downloaded, median | 0.89 s |
| Whisper transcription, median | 0.67 s |
| Speech recognition word error rate | 22.5 % (13.1 % without one hallucinated clip) |

## Caregiver panel

![Caregiver panel](docs/images/caregiver-panel.png)

## Team

| Member | Role |
|---|---|
| Ebad Naeem | Software and AI: server, safety layer, LLM, speech, firmware, simulator |
| Farhan Shahid | Mechanical design and hardware: enclosure, assembly |
| Khizer Kashif | PCB design and hardware |
| Noor ul Ain Javaid | PCB design and hardware |
| Khadija Siddiqui | Website and brand |

Course: EC-212 Artificial Intelligence, submitted to Col. Atif Sohail, December 2026.
