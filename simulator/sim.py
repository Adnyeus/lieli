"""PocketPal PC simulator: the whole robot on your laptop, talking to the same server
with the same HTTP protocol the ESP32 firmware uses.

  pip install pygame sounddevice requests numpy
  python sim.py --server http://127.0.0.1:8000

Keys (mirror the four buttons on the PCB):
  SPACE (hold)  PTT_BTN   - talk while held
  D             DONE_BTN  - confirm a reminder / pet PocketPal
  M             MODE_BTN  - start box breathing (works offline from scripts)
  U             MUTE_BTN  - mute / unmute
  T             type a message in the terminal instead of speaking
  ESC           quit
"""
import argparse
import math
import queue
import threading
import time
from datetime import datetime

import numpy as np
import pygame
import requests

import face

SR = 16000
ap = argparse.ArgumentParser()
ap.add_argument("--server", default="http://127.0.0.1:8000")
ap.add_argument("--no-audio", action="store_true", help="run without mic/speaker (type with T)")
args = ap.parse_args()
S = args.server.rstrip("/")

try:
    if args.no_audio:
        raise ImportError
    import sounddevice as sd
except Exception:
    sd = None
    print("! sounddevice not available: speech disabled, use T to type")


class State:
    face = "neutral"
    led_rgb = [0, 0, 0]
    led_effect = "off"
    led_t0 = 0.0
    led_ms = 0
    servo_gesture = "none"
    servo_t0 = 0.0
    caption = "Hold SPACE and talk"
    muted = False
    recording = False
    busy = False
    active_reminder = None
    online = False
    timeline = []
    timeline_t0 = 0.0


st = State()
jobs: "queue.Queue" = queue.Queue()
rec_chunks = []


# ------------------------------------------------------------------ outputs
def set_led(rgb, effect, ms=0):
    st.led_rgb, st.led_effect, st.led_t0, st.led_ms = list(rgb), effect, time.time(), ms


def led_color(now):
    r, g, b = st.led_rgb
    dt = now - st.led_t0
    k = 1.0
    if st.led_effect == "off":
        k = 0
    elif st.led_effect == "pulse":
        k = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(dt * 2 * math.pi / 1.6))
    elif st.led_effect == "breathe":
        k = 0.15 + 0.85 * (0.5 + 0.5 * math.sin(dt * 2 * math.pi / 8))
    elif st.led_effect == "ramp_up":
        k = min(1, 0.1 + dt * 1000 / max(1, st.led_ms))
    elif st.led_effect == "ramp_down":
        k = max(0.1, 1 - dt * 1000 / max(1, st.led_ms))
    elif st.led_effect == "blink":
        k = 1 if int(dt * 4) % 2 == 0 else 0
    return (int(r * k), int(g * k), int(b * k))


def servo_angle(now):
    """Head angle in degrees around 90, same gesture shapes as firmware servo.cpp."""
    dt, g = now - st.servo_t0, st.servo_gesture
    if g == "nod" and dt < 1.2:
        return 90 + 15 * math.sin(dt * 2 * math.pi / 0.6)
    if g == "nod_slow" and dt < 4:
        return 90 + 10 * math.sin(dt * 2 * math.pi / 4)
    if g == "tilt" and dt < 1.5:
        return 90 + 20 * math.sin(min(dt, 0.75) / 0.75 * math.pi / 2) * (1 if dt < 1.0 else max(0, (1.5 - dt) / 0.5))
    if g in ("shake", "shake_small") and dt < 1.2:
        return 90 + (8 if g == "shake_small" else 18) * math.sin(dt * 2 * math.pi / 0.4)
    return 90


def play_pcm(pcm: np.ndarray):
    if sd is None or st.muted or len(pcm) == 0:
        time.sleep(len(pcm) / SR)
        return
    sd.play(pcm, SR)
    sd.wait()


def run_action(d):
    """Execute an Action JSON exactly like the firmware does."""
    st.face = d.get("face", "neutral")
    led = d.get("led", {})
    set_led(led.get("rgb", [100, 100, 100]), led.get("effect", "solid"))
    st.servo_gesture, st.servo_t0 = d.get("servo", "none"), time.time()
    st.caption = f"[{d.get('intent')}/{d.get('source')}] {d.get('reply', '')}"
    print(f"\n> heard: {d.get('transcript')!r}\n< {st.caption}\n  timings {d.get('timings')}")
    r = requests.get(S + d["audio_url"], timeout=30)
    pcm = np.frombuffer(r.content, np.int16)
    st.timeline, st.timeline_t0 = list(d.get("timeline", [])), time.time()
    play_pcm(pcm)
    st.timeline = []
    if st.face not in ("concerned",):
        st.face = "happy" if d.get("intent") != "crisis" else st.face
    set_led(st.led_rgb, "solid")


def tick_timeline(now):
    while st.timeline and (now - st.timeline_t0) * 1000 >= st.timeline[0]["t"]:
        e = st.timeline.pop(0)
        if e.get("led"):
            set_led(e["led"]["rgb"], e["led"]["effect"], e["led"].get("ms", 0))
        if e.get("face"):
            st.face = e["face"]
        if e.get("servo"):
            st.servo_gesture, st.servo_t0 = e["servo"], now


# ------------------------------------------------------------------ worker
def worker():
    while True:
        kind, payload = jobs.get()
        st.busy = True
        try:
            if kind == "talk":
                st.face, st.caption = "thinking", "thinking..."
                set_led([180, 120, 255], "pulse")
                r = requests.post(S + "/api/talk", data=payload.tobytes(), headers={"Content-Type": "application/octet-stream", "X-Device-Id": "sim"}, timeout=60)
                run_action(r.json())
            elif kind == "text":
                st.face, st.caption = "thinking", "thinking..."
                r = requests.post(S + "/api/text", json={"text": payload}, headers={"X-Device-Id": "sim"}, timeout=60)
                run_action(r.json())
            elif kind == "say":
                r = requests.post(S + "/api/tts", json={"text": payload}, timeout=30)
                play_pcm(np.frombuffer(requests.get(S + r.json()["audio_url"], timeout=30).content, np.int16))
            elif kind == "ack":
                rid, kind_ = payload
                requests.post(f"{S}/api/reminders/{rid}/ack", json={"status": "done", "ts": datetime.now().isoformat(timespec='seconds')}, timeout=10)
                st.face = "love"
                set_led([255, 120, 160], "pulse")
                jobs.put(("say", "Thank you! I'm proud of you." if kind_ == "water" else "Thank you. I've noted that you took it."))
            st.online = True
        except requests.RequestException as e:
            st.online, st.face, st.caption = False, "offline", f"server unreachable: {e.__class__.__name__}"
            set_led([255, 60, 0], "blink")
        finally:
            st.busy = False


def reminder_watcher():
    """Same logic as the firmware: keep a local copy, fire on minute match."""
    items, last_fetch, fired = [], 0, set()
    while True:
        now = datetime.now()
        if time.time() - last_fetch > 15:
            try:
                items = requests.get(S + "/api/reminders", timeout=5).json()["items"]
                st.online = True
            except requests.RequestException:
                st.online = False
            last_fetch = time.time()
        hm, today = now.strftime("%H:%M"), now.strftime("%Y-%m-%d")
        for r in items:
            key = (r["id"], today, hm)
            if r["enabled"] and r["time"] == hm and (r["repeat"] == "daily" or r["date"] in (None, today)) and key not in fired:
                fired.add(key)
                st.active_reminder = r
                st.face = "excited"
                set_led([0, 160, 255] if r["kind"] == "water" else [255, 80, 200], "pulse")
                st.servo_gesture, st.servo_t0 = "nod", time.time()
                line = {"water": "Tiny sip time! Let's drink some water.",
                        "medicine": "It's time for your medicine. Please take it as prescribed, then press the done button."}.get(r["kind"], f"Reminder: {r['label']}.")
                st.caption = line + "  (press D when done)"
                jobs.put(("say", line))
        time.sleep(1)


def audio_cb(indata, frames, t, status):
    if st.recording:
        rec_chunks.append(indata[:, 0].copy())


# ------------------------------------------------------------------ main loop
def main():
    pygame.init()
    scale = 5
    screen = pygame.display.set_mode((128 * scale + 260, 64 * scale + 120))
    pygame.display.set_caption("PocketPal simulator")
    oled = pygame.Surface((128, 64))
    font = pygame.font.SysFont(None, 22)
    blinker = face.Blinker()
    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=reminder_watcher, daemon=True).start()
    stream = None
    if sd:
        stream = sd.InputStream(samplerate=SR, channels=1, dtype="int16", callback=audio_cb, blocksize=512)
        stream.start()
    clock, t_start = pygame.time.Clock(), time.time()
    while True:
        now = time.time()
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT or (ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE):
                return
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_SPACE and not st.busy and sd:
                rec_chunks.clear()
                st.recording, st.face, st.caption = True, "listening", "listening..."
                set_led([255, 255, 255], "solid")
            if ev.type == pygame.KEYUP and ev.key == pygame.K_SPACE and st.recording:
                st.recording = False
                pcm = np.concatenate(rec_chunks) if rec_chunks else np.zeros(0, np.int16)
                if len(pcm) > SR * 0.4:
                    jobs.put(("talk", pcm))
                else:
                    st.face, st.caption = "neutral", "too short - hold SPACE while talking"
                    set_led([0, 0, 0], "off")
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_d:
                if st.active_reminder:
                    r, st.active_reminder = st.active_reminder, None
                    jobs.put(("ack", (r["id"], r["kind"])))
                else:  # petting
                    st.face, st.servo_gesture, st.servo_t0 = "love", "tilt", now
                    set_led([255, 100, 150], "pulse")
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_m and not st.busy:
                jobs.put(("text", "breathing exercise please"))
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_u:
                st.muted = not st.muted
                st.caption = "muted" if st.muted else "unmuted"
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_t and not st.busy:
                txt = input("\nType to PocketPal: ").strip()
                if txt:
                    jobs.put(("text", txt))

        tick_timeline(now)
        face.draw(oled, st.face, now - t_start, blinker.value(now - t_start))
        screen.fill((30, 26, 40))
        # body
        ang = servo_angle(now) - 90
        head = pygame.transform.rotate(pygame.transform.scale(oled, (128 * scale, 64 * scale)), -ang * 0.4)
        screen.blit(head, head.get_rect(center=(20 + 64 * scale, 20 + 32 * scale)))
        # LED
        cx = 128 * scale + 130
        pygame.draw.circle(screen, (60, 60, 70), (cx, 80), 46)
        pygame.draw.circle(screen, led_color(now), (cx, 80), 40)
        screen.blit(font.render("WS2812", True, (180, 180, 190)), (cx - 30, 132))
        # servo gauge
        pygame.draw.arc(screen, (90, 90, 100), (cx - 60, 170, 120, 120), 0, math.pi, 3)
        a = math.radians(servo_angle(now))
        pygame.draw.line(screen, (255, 180, 80), (cx, 230), (cx + 55 * math.cos(a), 230 - 55 * math.sin(a)), 4)
        screen.blit(font.render(f"servo {servo_angle(now):.0f} deg", True, (180, 180, 190)), (cx - 45, 240))
        # status line
        status = ("ONLINE" if st.online else "OFFLINE") + ("  MUTED" if st.muted else "") + ("  REC" if st.recording else "")
        screen.blit(font.render(status, True, (120, 220, 140) if st.online else (240, 100, 90)), (20, 64 * scale + 40))
        cap = st.caption if len(st.caption) < 110 else st.caption[:107] + "..."
        screen.blit(font.render(cap, True, (235, 230, 245)), (20, 64 * scale + 70))
        screen.blit(font.render("SPACE talk | D done/pet | M breathe | U mute | T type", True, (140, 135, 160)), (20, 64 * scale + 95))
        pygame.display.flip()
        clock.tick(30)


if __name__ == "__main__":
    main()
