"""Record a small keyword dataset from your laptop mic (16 kHz mono, 1 s clips), for
training an on-device keyword-spotting model (e.g. in Edge Impulse) as a stretch goal.

  pip install sounddevice
  python tools/record_keywords.py --words breathe water medicine done hello --reps 30

Each team member should record (different voices = a better model). Also record the
'noise' class: silence, typing, room chatter. Once the PCB is ready, record 20-30 more
per word through the real INMP441 using POST /api/sample?label=<word> so the model
learns the real mic's sound.
"""
import argparse
import time
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd

SR = 16000
ap = argparse.ArgumentParser()
ap.add_argument("--words", nargs="+", default=["breathe", "water", "medicine", "done", "hello", "noise"])
ap.add_argument("--reps", type=int, default=30)
ap.add_argument("--out", default="kws_dataset")
ap.add_argument("--speaker", default=input("Your name (for file names): ").strip() or "anon")
a = ap.parse_args()

for word in a.words:
    d = Path(a.out) / word
    d.mkdir(parents=True, exist_ok=True)
    input(f"\n=== '{word}': {a.reps} clips. Press Enter, then say it once after each beep ===")
    for i in range(a.reps):
        print(f"  {i + 1}/{a.reps} ... speak", end="", flush=True)
        sd.play((np.sin(2 * np.pi * 880 * np.arange(1600) / SR) * 0.2).astype(np.float32), SR)
        sd.wait()
        rec = sd.rec(int(1.0 * SR), samplerate=SR, channels=1, dtype="int16")
        sd.wait()
        f = d / f"{word}.{a.speaker}.{int(time.time() * 1000)}.wav"
        with wave.open(str(f), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(rec.tobytes())
        print(f"  saved (peak {np.abs(rec).max()})")
print("\nDone. Upload the folders to Edge Impulse (label = folder name).")
