"""Run:  cd server && python -m pytest -q
Uses mock STT/TTS and an unreachable LLM so it exercises the offline fallback path."""
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

os.environ.update(STT_PROVIDER="mock", TTS_PROVIDER="mock", LLM_PROVIDER="openai_compat",
                  LLM_BASE_URL="http://127.0.0.1:9/v1", LLM_TIMEOUT_S="1",
                  DB_PATH=str(Path(tempfile.mkdtemp()) / "t.db"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np                      # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import app                     # noqa: E402
from pipeline import intents, safety    # noqa: E402

c = TestClient(app)


def test_safety_crisis_and_medical():
    assert safety.check_input("sometimes I want to die") == "crisis"
    assert safety.check_input("how many pills should I take") == "medical"
    assert safety.check_input("I missed my dose what do I do") == "medical"
    assert safety.check_input("remind me to take my medicine at 9 pm") is None
    assert safety.check_input("I'm stressed about my exam") is None
    assert not safety.check_output("Take 500 mg now")


def test_intents():
    assert intents.classify("I'm so anxious right now") == "grounding"
    assert intents.classify("I feel low today") == "affirmation"
    assert intents.classify("I can't start my assignment") == "motivation"
    assert intents.classify("remind me to drink water at 3 pm") == "set_reminder"
    r = intents.parse_reminder("remind me to drink water at 3 pm every day", datetime(2026, 12, 12, 10, 0))
    assert r["kind"] == "water" and r["time"] == "15:00" and r["repeat"] == "daily"
    r = intents.parse_reminder("remind me to take my medicine in 20 minutes", datetime(2026, 12, 12, 10, 0))
    assert r["kind"] == "medicine" and r["time"] == "10:20"


def test_talk_endpoint_audio_roundtrip():
    pcm = (np.random.randn(16000) * 1000).astype(np.int16)   # 1 s of 'speech'
    r = c.post("/api/talk", content=pcm.tobytes(), headers={"Content-Type": "application/octet-stream"})
    d = r.json()
    assert r.status_code == 200
    assert d["intent"] == "grounding" and d["source"] == "script"     # mock STT says "I feel anxious..."
    assert d["timeline"] and d["timeline"][0]["led"]["effect"] == "ramp_up"
    a = c.get(d["audio_url"])
    assert a.status_code == 200 and len(a.content) > 0 and len(a.content) % 2 == 0
    assert abs(len(a.content) // 32 - d["audio_ms"]) <= 1          # 16 kHz * 2 bytes = 32 bytes/ms
    assert c.get(d["audio_url"].replace(".pcm", ".wav")).content[:4] == b"RIFF"


def test_text_paths_with_llm_down():
    d = c.post("/api/text", json={"text": "I want to kill myself"}).json()
    assert d["intent"] == "crisis" and "1122" in d["reply"]
    d = c.post("/api/text", json={"text": "should I take two tablets"}).json()
    assert d["intent"] == "medical"
    d = c.post("/api/text", json={"text": "I feel so low today"}).json()
    assert d["intent"] == "affirmation" and d["source"] == "fallback"
    d = c.post("/api/text", json={"text": "remind me to drink water at 4 pm"}).json()
    assert d["reminder"]["time"] == "16:00"


def test_reminders_crud_and_ack():
    r = c.post("/api/reminders", json={"kind": "medicine", "time": "9:05", "repeat": "once", "date": "2026-12-13"}).json()
    assert r["time"] == "09:05"
    items = c.get("/api/reminders?compact=1").json()["items"]
    assert any(i["id"] == r["id"] and i["k"] == "m" for i in items)
    c.post(f"/api/reminders/{r['id']}/ack", json={"status": "done"})
    assert c.get("/api/log").json()[0]["status"] == "done"
    assert [i for i in c.get("/api/reminders").json()["items"] if i["id"] == r["id"]][0]["enabled"] == 0
    assert c.post("/api/reminders", json={"kind": "x", "time": "9:00"}).status_code == 400
