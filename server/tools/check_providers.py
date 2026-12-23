"""Check your .env before running the server:
  python tools/check_providers.py          -> lists the LLM models your key can use, then tests LLM, STT and TTS
"""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import config
from pipeline import llm, stt, tts
from datetime import datetime

print(f"STT={config.STT_PROVIDER}  LLM={config.LLM_PROVIDER}:{config.LLM_MODEL}  TTS={config.TTS_PROVIDER}\n")

if config.LLM_PROVIDER == "openai_compat":
    try:
        from openai import OpenAI
        names = sorted(m.id for m in OpenAI(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY or "none").models.list())
        print("Models your key can use (pick one for LLM_MODEL):")
        for n in names:
            print("  ", n.removeprefix("models/"))
    except Exception as e:
        print("Could not list models:", e)

print("\n[LLM] ", end="", flush=True)
try:
    t = time.time(); r = llm.respond("I feel a bit low today", [], datetime.now())
    print(f"OK {time.time()-t:.1f}s ->", r)
except Exception as e:
    print("FAILED:", llm._err_text(e))

print("[TTS] ", end="", flush=True)
try:
    t = time.time(); pcm = tts.synth("Hi, I'm Lieli!")
    Path("tts_test.wav").write_bytes(tts.to_wav(pcm))
    print(f"OK {time.time()-t:.1f}s -> wrote tts_test.wav, play it")
except Exception as e:
    print("FAILED:", e)

print("[STT] ", end="", flush=True)
try:
    if Path("tts_test.wav").exists() and config.TTS_PROVIDER != "mock":
        import wave
        with wave.open("tts_test.wav") as w:
            pcm = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    else:
        pcm = (np.random.randn(16000) * 300).astype(np.int16)
    t = time.time(); heard = stt.transcribe(pcm); print(f"OK {time.time()-t:.1f}s -> heard {heard!r}")
except Exception as e:
    print("FAILED:", e)
