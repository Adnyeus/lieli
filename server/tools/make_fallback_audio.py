"""Render the offline clip bank (scripts.offline_clip_bank) to raw **8 kHz** int16 PCM files
in firmware/data/clips/ (8 kHz halves flash use; the ESP32 upsamples x2 on playback). Upload them to the ESP32 with "Upload Filesystem Image"
(PlatformIO) so PocketPal can still talk when Wi-Fi or the PC is down.

Run from the server folder:  python tools/make_fallback_audio.py
Also renders the two breathing exercises with their LED timelines (as .json).
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import config                                   # noqa: E402
from pipeline import brain, scripts, tts        # noqa: E402

OUT = HERE.parent / "firmware" / "data" / "clips"
OUT.mkdir(parents=True, exist_ok=True)

def to8k(pcm):
    return tts._resample(tts.normalize(pcm), config.SAMPLE_RATE, 8000)


total = 0
for cid, text in scripts.offline_clip_bank(config.HELPLINE_TEXT, config.EMERGENCY_NUMBER).items():
    pcm = to8k(tts.synth(text))
    (OUT / f"{cid}.pcm").write_bytes(pcm.tobytes())
    total += pcm.nbytes
    print(f"{cid:14s} {len(pcm) / 8000:5.1f}s  {text[:60]}")

for name, steps in (("box", scripts.BOX_BREATHING), ("g54321", scripts.GROUNDING_54321)):
    pcm, timeline = brain._render_script(steps)
    secs = len(pcm) / config.SAMPLE_RATE
    pcm = to8k(pcm)
    (OUT / f"ex_{name}.pcm").write_bytes(pcm.tobytes())
    # compact timeline for the firmware: [t_ms, effect, r, g, b, dur_ms]
    tl = [[e["t"], e["led"]["effect"], *e["led"]["rgb"], e["led"].get("ms", 0)] for e in timeline]
    (OUT / f"ex_{name}.json").write_text(json.dumps(tl))
    total += pcm.nbytes
    print(f"ex_{name:11s} {secs:5.1f}s  (+timeline)")

print(f"\nTotal {total / 1e6:.2f} MB -> {OUT}  (LittleFS partition in firmware is 4.9 MB)")
