"""Text-to-speech. Always returns int16 mono numpy at config.SAMPLE_RATE (16 kHz),
because the ESP32 runs mic and speaker on one shared I2S clock."""
import io
import wave
from math import gcd

import numpy as np
from scipy.signal import resample_poly

import config

_voice = None


def _resample(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out:
        return x.astype(np.int16)
    g = gcd(sr_in, sr_out)
    y = resample_poly(x.astype(np.float32), sr_out // g, sr_in // g)
    return np.clip(y, -32768, 32767).astype(np.int16)


def _piper(text: str) -> np.ndarray:
    global _voice
    try:
        from piper_tts import PiperVoice, SynthesisConfig      # piper-tts >= 1.4
    except ImportError:
        from piper import PiperVoice, SynthesisConfig
    if _voice is None:
        _voice = PiperVoice.load(config.PIPER_VOICE)
    chunks, sr = [], _voice.config.sample_rate
    cfg = SynthesisConfig(
        speaker_id=int(config.PIPER_SPEAKER) if config.PIPER_SPEAKER else None,
        length_scale=config.PIPER_LENGTH_SCALE,
        noise_scale=float(config.PIPER_NOISE_SCALE) if config.PIPER_NOISE_SCALE else None,
        noise_w_scale=float(config.PIPER_NOISE_W) if config.PIPER_NOISE_W else None,
    )
    for ch in _voice.synthesize(text, syn_config=cfg):
        chunks.append(ch.audio_int16_array)
        sr = ch.sample_rate
    pcm = np.concatenate(chunks) if chunks else np.zeros(0, np.int16)
    return _resample(pcm, sr, config.SAMPLE_RATE)


def _openai(text: str) -> np.ndarray:
    from openai import OpenAI
    cli = OpenAI(base_url=config.TTS_BASE_URL, api_key=config.TTS_API_KEY or "none", timeout=20)
    r = cli.audio.speech.create(model=config.TTS_MODEL, voice=config.TTS_VOICE, input=text, response_format="wav")
    with wave.open(io.BytesIO(r.read()), "rb") as w:
        sr, n = w.getframerate(), w.getnframes()
        pcm = np.frombuffer(w.readframes(n), np.int16)
        if w.getnchannels() == 2:
            pcm = pcm.reshape(-1, 2).mean(axis=1).astype(np.int16)
    return _resample(pcm, sr, config.SAMPLE_RATE)


def _mock(text: str) -> np.ndarray:
    # a soft beep per word so you can still hear timing without a voice installed
    sr, out = config.SAMPLE_RATE, []
    for _ in text.split():
        t = np.arange(int(sr * 0.12)) / sr
        out += [(np.sin(2 * np.pi * 660 * t) * 4000 * np.hanning(len(t))).astype(np.int16), np.zeros(int(sr * 0.06), np.int16)]
    return np.concatenate(out) if out else np.zeros(0, np.int16)


def synth(text: str) -> np.ndarray:
    p = config.TTS_PROVIDER
    if p == "piper":
        return _piper(text)
    if p == "openai_compat":
        return _openai(text)
    if p == "mock":
        return _mock(text)
    raise ValueError(f"unknown TTS_PROVIDER {p}")


def synth_script(steps: list[tuple[str, float]]) -> np.ndarray:
    """Render a scripted exercise: speech segments joined with timed silences."""
    parts = []
    for step in steps:
        seg = synth(step[0])
        pause = max(step[1], step[2] - len(seg) / config.SAMPLE_RATE) if len(step) > 2 else step[1]
        parts.append(seg)
        parts.append(np.zeros(int(config.SAMPLE_RATE * pause), np.int16))
    return np.concatenate(parts) if parts else np.zeros(0, np.int16)


def normalize(pcm: np.ndarray, peak: float = 0.7) -> np.ndarray:
    m = np.abs(pcm).max() if len(pcm) else 0
    if m == 0:
        return pcm
    return np.clip(pcm.astype(np.float32) * (peak * 32767 / m), -32768, 32767).astype(np.int16)


def to_wav(pcm: np.ndarray, sr: int = config.SAMPLE_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()
