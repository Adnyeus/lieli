"""Speech-to-text. Input: int16 mono numpy array at config.SAMPLE_RATE."""
import io
import wave

import logging

import numpy as np

import config

log = logging.getLogger("stt")

_local_model = None


def pcm_to_wav_bytes(pcm: np.ndarray, sr: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.astype(np.int16).tobytes())
    return buf.getvalue()


def clean(pcm: np.ndarray, sr: int = config.SAMPLE_RATE) -> np.ndarray:
    """Make ESP32 mic audio Whisper-friendly.
    - cut the first 120 ms (I2S/INMP441 start-up junk) and last 60 ms (button click)
    - remove DC and rumble with an 80 Hz high-pass
    - normalise on the 99.5th-percentile level, not the single highest sample, so
      one click can't leave the speech whisper-quiet (that made the VAD drop everything)
    """
    x = pcm.astype(np.float32)
    a, b = int(0.12 * sr), int(0.06 * sr)
    if len(x) > a + b + int(0.3 * sr):
        x = x[a:len(x) - b]
    x -= x.mean()
    alpha = np.exp(-2 * np.pi * 80 / sr)          # 1st-order high-pass
    y = np.empty_like(x); prev_x = prev_y = 0.0
    for i, v in enumerate(x):
        prev_y = alpha * (prev_y + v - prev_x); prev_x = v; y[i] = prev_y
    ref = np.percentile(np.abs(y), 99.5)
    rms = float(np.sqrt(np.mean(y ** 2)) + 1e-9)
    gain = min(0.5 * 32767 / max(ref, 1.0), 80.0)
    log.info("mic level: rms %.0f (%.1f dBFS), p99.5 %.0f, gain x%.1f",
             rms, 20 * np.log10(rms / 32768), ref, gain)
    return np.clip(y * gain, -32767, 32767).astype(np.int16)


def transcribe(pcm: np.ndarray, sr: int = config.SAMPLE_RATE) -> str:
    if len(pcm) < sr * 0.3:
        return ""
    pcm = clean(pcm, sr)
    p = config.STT_PROVIDER
    if p == "mock":
        return "I feel anxious about my exam"
    if p == "local":
        global _local_model
        if _local_model is None:
            from faster_whisper import WhisperModel
            # int8 on CPU is fast enough for short push-to-talk clips on a laptop
            _local_model = WhisperModel(config.STT_LOCAL_MODEL, device="cpu", compute_type="int8")
        audio = pcm.astype(np.float32) / 32768.0
        vad = dict(threshold=0.3, min_speech_duration_ms=120, min_silence_duration_ms=400, speech_pad_ms=300)
        segs, _ = _local_model.transcribe(audio, language="en", beam_size=1, vad_filter=True, vad_parameters=vad)
        text = " ".join(s.text.strip() for s in segs).strip()
        if not text:
            # VAD found nothing: try once without it, but only keep segments Whisper is
            # confident contain speech (stops it inventing "Thank you." from noise)
            segs, _ = _local_model.transcribe(audio, language="en", beam_size=1, vad_filter=False)
            text = " ".join(s.text.strip() for s in segs if s.no_speech_prob < 0.5 and s.avg_logprob > -1.0).strip()
            if text:
                log.info("VAD missed it; no-VAD pass heard %r", text)
        return text
    if p == "openai_compat":
        from openai import OpenAI
        cli = OpenAI(base_url=config.STT_BASE_URL, api_key=config.STT_API_KEY or "none", timeout=20)
        r = cli.audio.transcriptions.create(model=config.STT_MODEL, file=("speech.wav", pcm_to_wav_bytes(pcm, sr)), language="en")
        return (r.text or "").strip()
    raise ValueError(f"unknown STT_PROVIDER {p}")
