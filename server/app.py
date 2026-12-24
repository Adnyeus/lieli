"""PocketPal brain server. Run:  uvicorn app:app --host 0.0.0.0 --port 8000

The ESP32 (and the PC simulator) talk to this over plain HTTP on your Wi-Fi:
  POST /api/talk            raw 16 kHz int16 mono PCM (or a WAV)  -> Action JSON
  POST /api/text            {"text": "..."}                        -> Action JSON (testing)
  GET  /api/audio/{id}.pcm  raw PCM reply for the ESP32  (.wav for browsers)
  POST /api/tts             {"text": "..."} -> {"audio_url", "audio_ms"}
  GET  /api/reminders       {"version", "items": [...]}
  POST /api/reminders       {"kind","time","label","repeat","date"}
  DELETE /api/reminders/{id}
  POST /api/reminders/{id}/ack  {"status": "done"|"missed", "ts": "..."}
  GET  /api/log             confirmation history
  GET  /api/time            epoch + timezone offset (sets the RTC)
  POST /api/sample?label=x  save a WAV clip (to build a keyword dataset from the real mic)
  GET  /                    caregiver web page
"""
import io
import logging
import threading
import time
import uuid
import wave
from collections import OrderedDict
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

import config
from pipeline import brain, reminders, stt, tts

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("app")

app = FastAPI(title="PocketPal brain")
reminders.init()
config.AUDIO_CACHE.mkdir(parents=True, exist_ok=True)


def _warm_up():
    """Load Whisper and the LLM in the background at start-up (a local Ollama model takes a few
    seconds to load on its first request). The server answers requests meanwhile."""
    t0 = time.time()
    try:
        stt.warm_up()
    except Exception as e:
        log.warning("Whisper warm-up failed: %s", e)
    try:
        from pipeline import llm
        llm.respond("hello", [], _now())
    except Exception as e:
        log.warning("LLM warm-up failed: %s", e)
    log.info("warm-up done in %.1f s", time.time() - t0)


_audio: "OrderedDict[str, np.ndarray]" = OrderedDict()   # small in-memory LRU of replies
TZ = ZoneInfo(config.TIMEZONE)


def _now():
    return datetime.now(TZ).replace(tzinfo=None)


def _store_audio(pcm: np.ndarray) -> tuple[str, int]:
    aid = uuid.uuid4().hex[:12]
    _audio[aid] = tts.normalize(pcm)
    while len(_audio) > 30:
        _audio.popitem(last=False)
    return aid, int(1000 * len(pcm) / config.SAMPLE_RATE)


def _action_json(d: dict, timings: dict) -> dict:
    aid, ms = _store_audio(d.pop("pcm"))
    d.update(audio_url=f"/api/audio/{aid}.pcm", audio_ms=ms, sample_rate=config.SAMPLE_RATE,
             reminders_version=reminders.version(), timings=timings)
    return d


def _decode_body(body: bytes, ctype: str) -> np.ndarray:
    if body[:4] == b"RIFF" or "wav" in ctype:
        with wave.open(io.BytesIO(body), "rb") as w:
            sr, ch = w.getframerate(), w.getnchannels()
            pcm = np.frombuffer(w.readframes(w.getnframes()), np.int16)
        if ch == 2:
            pcm = pcm.reshape(-1, 2).mean(axis=1).astype(np.int16)
        if sr != config.SAMPLE_RATE:
            pcm = tts._resample(pcm, sr, config.SAMPLE_RATE)
        return pcm
    return np.frombuffer(body[: len(body) // 2 * 2], np.int16)


@app.get("/api/health")
def health():
    return {"ok": True, "stt": config.STT_PROVIDER, "llm": f"{config.LLM_PROVIDER}:{config.LLM_MODEL}", "tts": config.TTS_PROVIDER}


@app.post("/api/talk")
async def talk(request: Request):
    body = await request.body()
    dev = request.headers.get("X-Device-Id", "esp32")
    pcm = _decode_body(body, request.headers.get("content-type", ""))
    t0 = time.time()
    if config.SAVE_USER_AUDIO:
        config.SAVE_SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
        (config.SAVE_SAMPLES_DIR / f"talk_{int(t0)}.wav").write_bytes(tts.to_wav(pcm))
    try:
        text = stt.transcribe(pcm)
    except Exception as e:
        log.exception("STT failed")
        text = ""
    t1 = time.time()
    d = brain.decide(text, dev, _now())
    t2 = time.time()
    log.info("heard=%r -> %s: %r", text, d["intent"], d["reply"][:80])
    return _action_json(d, {"stt_s": round(t1 - t0, 2), "brain_tts_s": round(t2 - t1, 2), "audio_in_s": round(len(pcm) / config.SAMPLE_RATE, 2)})


class TextIn(BaseModel):
    text: str


@app.post("/api/text")
def text_in(body: TextIn, request: Request):
    t0 = time.time()
    d = brain.decide(body.text, request.headers.get("X-Device-Id", "web"), _now())
    return _action_json(d, {"brain_tts_s": round(time.time() - t0, 2)})


@app.post("/api/tts")
def tts_in(body: TextIn):
    aid, ms = _store_audio(tts.synth(body.text[:400]))
    return {"audio_url": f"/api/audio/{aid}.pcm", "audio_ms": ms}


@app.get("/api/audio/{name}")
def audio(name: str):
    aid, _, ext = name.partition(".")
    pcm = _audio.get(aid)
    if pcm is None:
        raise HTTPException(404)
    if ext == "wav":
        return Response(tts.to_wav(pcm), media_type="audio/wav")
    return Response(pcm.tobytes(), media_type="application/octet-stream",
                    headers={"X-Sample-Rate": str(config.SAMPLE_RATE), "Content-Length": str(pcm.nbytes)})


class ReminderIn(BaseModel):
    kind: str
    time: str
    label: str = ""
    repeat: str = "daily"
    date: str | None = None


@app.get("/api/reminders")
def get_reminders(compact: int = 0):
    items = reminders.list_all()
    if compact:  # small payload for the ESP32
        items = [{"id": r["id"], "k": r["kind"][0], "t": r["time"], "r": r["repeat"][0], "d": r["date"] or "", "e": r["enabled"], "l": r["label"][:40]} for r in items]
    return {"version": reminders.version(), "items": items}


@app.post("/api/reminders")
def post_reminder(r: ReminderIn):
    if r.kind not in ("water", "medicine", "custom") or r.repeat not in ("once", "daily"):
        raise HTTPException(400, "bad kind/repeat")
    try:
        datetime.strptime(r.time, "%H:%M")
    except ValueError:
        raise HTTPException(400, "time must be HH:MM")
    return reminders.add(r.kind, r.time, r.label, r.repeat, r.date)


@app.delete("/api/reminders/{rid}")
def del_reminder(rid: int):
    reminders.delete(rid)
    return {"ok": True}


class AckIn(BaseModel):
    status: str = "done"
    ts: str | None = None


@app.post("/api/reminders/{rid}/ack")
def ack(rid: int, a: AckIn):
    reminders.log(rid, a.status, a.ts)
    return {"ok": True, "version": reminders.version()}


@app.get("/api/log")
def get_log():
    return reminders.history()


@app.get("/api/time")
def get_time():
    now = datetime.now(TZ)
    return {"epoch": int(now.timestamp()), "tz_offset_s": int(now.utcoffset().total_seconds()), "local": now.strftime("%Y-%m-%d %H:%M:%S")}


@app.post("/api/sample")
async def sample(request: Request, label: str = "unlabelled"):
    pcm = _decode_body(await request.body(), request.headers.get("content-type", ""))
    d = config.SAVE_SAMPLES_DIR / "".join(c for c in label if c.isalnum() or c in "_-")
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{label}_{int(time.time() * 1000)}.wav"
    f.write_bytes(tts.to_wav(pcm))
    return {"saved": str(f.name), "seconds": round(len(pcm) / config.SAMPLE_RATE, 2)}


@app.get("/")
def index():
    return FileResponse(config.HERE / "static" / "index.html")


# start loading the models once everything above is defined
threading.Thread(target=_warm_up, daemon=True).start()
