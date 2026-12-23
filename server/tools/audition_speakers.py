"""Listen to speakers of a multi-speaker Piper voice and pick one for PocketPal.

  python tools/audition_speakers.py                       # 20 random speakers
  python tools/audition_speakers.py --ids 3 17 92 401     # specific speakers
  python tools/audition_speakers.py --n 40 --seed 7       # more random ones

Writes speaker_samples/spk_<id>.wav. Listen, then put the number you like in
.env as PIPER_SPEAKER=<id>.
"""
import argparse, json, random, sys, wave
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config

try:
    from piper_tts import PiperVoice, SynthesisConfig
except ImportError:
    from piper import PiperVoice, SynthesisConfig

ap = argparse.ArgumentParser()
ap.add_argument("--voice", default=config.PIPER_VOICE)
ap.add_argument("--ids", nargs="*", type=int)
ap.add_argument("--n", type=int, default=20)
ap.add_argument("--seed", type=int, default=1)
ap.add_argument("--text", default="Hi! I'm Lieli. Let's take a deep breath together. You're doing great today.")
a = ap.parse_args()

meta = json.loads(Path(a.voice + ".json").read_text(encoding="utf-8"))
num = meta.get("num_speakers", 1)
if num <= 1:
    sys.exit(f"{a.voice} has only one speaker - nothing to audition.")
ids = a.ids or sorted(random.Random(a.seed).sample(range(num), min(a.n, num)))
print(f"{Path(a.voice).name}: {num} speakers. Rendering {len(ids)}...")

voice = PiperVoice.load(a.voice)
out = Path("speaker_samples"); out.mkdir(exist_ok=True)
for sid in ids:
    chunks = list(voice.synthesize(a.text, syn_config=SynthesisConfig(speaker_id=sid, length_scale=config.PIPER_LENGTH_SCALE)))
    with wave.open(str(out / f"spk_{sid}.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(chunks[0].sample_rate)
        for c in chunks:
            w.writeframes(c.audio_int16_bytes)
    print("  wrote", out / f"spk_{sid}.wav")
print("\nListen to them, then set PIPER_SPEAKER=<id> in .env")
