"""Speech-to-text. Input: int16 mono numpy array at config.SAMPLE_RATE."""
import io
import wave

import logging
import os

import re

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


def _norm(tok: str) -> str:
    return re.sub(r"[^\w']", "", tok.lower())


def collapse_repeats(text: str) -> str:
    """Text-only clean-up AFTER Whisper (never touches the audio):
    - drops junk tokens with no letters or digits, like "//" (keeps normal punctuation attached to words)
    - collapses a phrase of 2-8 words repeated back to back ("Good morning, Lealy. Good morning, Lealy. ...")
    - collapses a single word repeated 3+ times ("8 8 8 8"), so "very very good" is left alone
    If the clean-up would ever leave nothing, Whisper's original text is returned unchanged."""
    original = (text or "").strip()
    toks = [t for t in original.split() if re.search(r"\w", t)]
    changed = True
    while changed:
        changed = False
        for n in range(1, 9):
            i = 0
            while i + 2 * n <= len(toks):
                a = [_norm(t) for t in toks[i:i + n]]
                reps = 1
                while toks[i + reps * n:i + (reps + 1) * n] and [_norm(t) for t in toks[i + reps * n:i + (reps + 1) * n]] == a:
                    reps += 1
                if reps >= (3 if n == 1 else 2) and any(a):
                    toks = toks[:i + n] + toks[i + reps * n:]
                    changed = True
                i += 1
    cleaned = " ".join(toks).strip()
    return cleaned if cleaned else original


def warm_up():
    """Load Whisper before the first button press, so the first reply isn't slow."""
    if config.STT_PROVIDER == "local":
        transcribe((np.random.default_rng(0).normal(0, 30, config.SAMPLE_RATE)).astype(np.int16))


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
        # Same decoding as the version that heard your voices, with two safe changes:
        #  - at most 3 tries (0.0 / 0.2 / 0.4) instead of 6, so one bad clip can't take 14 s
        #  - after the VAD has found speech, Whisper may not throw a segment away as "silence"
        #    (no_speech_threshold=None). Real mic audio is noisier than the test voice, so Whisper is
        #    less sure of it; with one try only, it was dropping every segment.
        opts = dict(language="en", beam_size=1, temperature=(0.0, 0.2, 0.4))
        prompt = os.environ.get("STT_PROMPT", "").strip()      # optional, e.g. STT_PROMPT=Lieli in .env
        if prompt:
            opts["initial_prompt"] = prompt
        segs, _ = _local_model.transcribe(audio, vad_filter=True, vad_parameters=vad, no_speech_threshold=None, **opts)
        text = " ".join(s.text.strip() for s in segs).strip()
        if not text:
            # VAD found nothing: try once without it, but only keep segments Whisper is
            # confident contain speech (stops it inventing "Thank you." from noise)
            segs, _ = _local_model.transcribe(audio, vad_filter=False, **opts)
            segs = list(segs)
            text = " ".join(s.text.strip() for s in segs if s.no_speech_prob < 0.6 and s.avg_logprob > -1.0).strip()
            if text:
                log.info("VAD missed it; no-VAD pass heard %r", text)
            elif segs:
                log.info("dropped as noise: %s", [(s.text.strip(), round(s.no_speech_prob, 2), round(s.avg_logprob, 2)) for s in segs])
        log.info("heard: %r", text)
        return collapse_repeats(text)
    if p == "openai_compat":
        from openai import OpenAI
        cli = OpenAI(base_url=config.STT_BASE_URL, api_key=config.STT_API_KEY or "none", timeout=20)
        r = cli.audio.transcriptions.create(model=config.STT_MODEL, file=("speech.wav", pcm_to_wav_bytes(pcm, sr)), language="en")
        return (r.text or "").strip()
    raise ValueError(f"unknown STT_PROVIDER {p}")
