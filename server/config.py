"""All settings come from environment variables (or a .env file next to this one).

Every AI stage is pluggable so you can run fully local, fully cloud, or a mix:
  STT_PROVIDER : local | openai_compat | mock
  LLM_PROVIDER : openai_compat | mock
  TTS_PROVIDER : piper | openai_compat | mock

"openai_compat" means any API that speaks the OpenAI REST format: OpenAI, Groq,
Google Gemini (OpenAI-compatible endpoint), OpenRouter, or a local Ollama.
You only change BASE_URL / API_KEY / MODEL to switch between them.
"""
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load_dotenv():
    env = HERE / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


def env(key, default=""):
    return os.environ.get(key, default)


# ---- Audio format shared with the ESP32 (do not change without changing firmware) ----
# Mic and amp share BCLK/LRCLK on the PCB, so both directions use ONE sample rate.
SAMPLE_RATE = 16000          # Hz, mono, signed 16-bit little-endian PCM

# ---- Speech-to-text ----
STT_PROVIDER = env("STT_PROVIDER", "local")
STT_LOCAL_MODEL = env("STT_LOCAL_MODEL", "base.en")      # faster-whisper size: tiny.en / base.en / small.en
STT_BASE_URL = env("STT_BASE_URL", "https://api.groq.com/openai/v1")
STT_API_KEY = env("STT_API_KEY", "")
STT_MODEL = env("STT_MODEL", "whisper-large-v3-turbo")

# ---- LLM ----
LLM_PROVIDER = env("LLM_PROVIDER", "openai_compat")
LLM_BASE_URL = env("LLM_BASE_URL", "https://api.groq.com/openai/v1")
LLM_API_KEY = env("LLM_API_KEY", "")
LLM_MODEL = env("LLM_MODEL", "openai/gpt-oss-120b")
# Gemini 3 models always "think"; keep it minimal for fast spoken replies. Blank = provider default.
LLM_REASONING = env("LLM_REASONING", "")
LLM_TIMEOUT_S = float(env("LLM_TIMEOUT_S", "12"))

# ---- Text-to-speech ----
TTS_PROVIDER = env("TTS_PROVIDER", "piper")
PIPER_VOICE = env("PIPER_VOICE", str(HERE / "voices" / "en_US-amy-medium.onnx"))
PIPER_LENGTH_SCALE = float(env("PIPER_LENGTH_SCALE", "1.05"))   # >1 = slower, calmer
# Multi-speaker voices (e.g. en_US-libritts_r-medium has ~900 speakers): pick one by number.
# Leave blank for single-speaker voices like amy/lessac.
PIPER_SPEAKER = env("PIPER_SPEAKER", "")
PIPER_NOISE_SCALE = env("PIPER_NOISE_SCALE", "")     # expressiveness, default ~0.667
PIPER_NOISE_W = env("PIPER_NOISE_W", "")             # rhythm variation, default ~0.8
TTS_BASE_URL = env("TTS_BASE_URL", "https://api.openai.com/v1")
TTS_API_KEY = env("TTS_API_KEY", "")
TTS_MODEL = env("TTS_MODEL", "gpt-4o-mini-tts")
TTS_VOICE = env("TTS_VOICE", "nova")

# ---- Safety ----
# Fill in a helpline you have personally verified for Pakistan before the demo.
HELPLINE_TEXT = env("HELPLINE_TEXT", "")
EMERGENCY_NUMBER = env("EMERGENCY_NUMBER", "1122")

# ---- Storage ----
DB_PATH = env("DB_PATH", str(HERE / "pocketpal.db"))
AUDIO_CACHE = Path(env("AUDIO_CACHE", str(HERE / "audio_cache")))
SAVE_SAMPLES_DIR = Path(env("SAVE_SAMPLES_DIR", str(HERE / "samples")))
SAVE_USER_AUDIO = env("SAVE_USER_AUDIO", "0") == "1"   # privacy: off by default
TIMEZONE = env("TIMEZONE", "Asia/Karachi")
