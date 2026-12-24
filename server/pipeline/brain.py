"""The decision pipeline:  transcript -> safety -> intent -> (scripted | LLM) -> output check
-> physical expression (face / LED / servo / timeline) -> audio.

Everything the robot does is described in one JSON 'Action' so the ESP32 firmware and
the PC simulator stay dumb: they just play the audio and run the timeline."""
import logging
import re
import time
from collections import defaultdict, deque
from datetime import datetime

import numpy as np

import config
from . import intents, llm, reminders, safety, scripts, tts

log = logging.getLogger("brain")

# Expression presets per intent: face name, LED [r,g,b] + effect, servo gesture.
# Faces / effects / gestures are implemented identically in firmware and simulator.
EXPRESSION = {
    "grounding":   ("calm",      [40, 110, 255], "breathe", "nod_slow"),
    "affirmation": ("love",      [255, 120, 40], "pulse",   "tilt"),
    "motivation":  ("excited",   [255, 200, 0],  "pulse",   "nod"),
    "set_reminder": ("happy",    [0, 220, 120],  "solid",   "nod"),
    "chat":        ("happy",     [200, 120, 255], "solid",  "tilt"),
    "crisis":      ("concerned", [255, 140, 60], "solid",   "none"),
    "medical":     ("concerned", [255, 255, 255], "solid",  "shake_small"),
    "unknown":     ("neutral",   [120, 120, 120], "solid",  "tilt"),
}

_history: dict[str, deque] = defaultdict(lambda: deque(maxlen=8))


def _expr(intent, face_override=None):
    face, rgb, effect, servo = EXPRESSION.get(intent, EXPRESSION["chat"])
    return {"face": face_override or face, "led": {"rgb": rgb, "effect": effect}, "servo": servo}


def _render_script(steps):
    """Render scripted exercise audio and build an LED timeline synced to each step."""
    pcm_parts, timeline, t = [], [], 0
    for step in steps:
        text, pause = step[0], step[1]
        seg = tts.synth(text)
        speech_s = len(seg) / config.SAMPLE_RATE
        if len(step) > 2:                      # pad the phase out to its full length
            pause = max(pause, step[2] - speech_s)
        dur = int(1000 * (speech_s + pause))
        low = text.lower()
        cue = None
        if "breathe in" in low:
            cue = {"rgb": [40, 110, 255], "effect": "ramp_up", "ms": dur}
        elif low.startswith(("hold", "rest")):
            cue = {"rgb": [40, 110, 255], "effect": "solid"}
        elif "breathe out" in low:
            cue = {"rgb": [40, 110, 255], "effect": "ramp_down", "ms": dur}
        elif low.startswith(("name", "now", "three", "two", "and one")):
            cue = {"rgb": [80, 200, 160], "effect": "pulse"}
        if cue:
            timeline.append({"t": t, "led": cue, "servo": "nod_slow" if "breathe in" in low else None})
        pcm_parts += [seg, np.zeros(int(config.SAMPLE_RATE * pause), np.int16)]
        t += dur
    timeline.append({"t": t, "led": {"rgb": [255, 160, 60], "effect": "pulse"}, "face": "happy"})
    return np.concatenate(pcm_parts), timeline


def _reminder_reply(rem: dict) -> str:
    """Confirmation built from the reminder that will actually be saved."""
    kind, label = rem.get("kind"), rem.get("label") or "that"
    what = {"water": "to drink water", "medicine": "to take your medicine"}.get(kind, f"to {label}," if label not in ("custom", "that") else "")
    if rem.get("relative"):
        when = rem["relative"]
    else:
        h, m = (int(x) for x in rem["time"].split(":"))
        when = f"at {h % 12 or 12}{f':{m:02d}' if m else ''} {'AM' if h < 12 else 'PM'}" + (" every day" if rem.get("repeat") == "daily" else "")
    return f"Okay! I'll remind you {what} {when}.".replace("  ", " ")


def _crisis(out):
    reply = scripts.crisis_text(config.HELPLINE_TEXT, config.EMERGENCY_NUMBER)
    out.update(intent="crisis", reply=reply, source="script", **_expr("crisis"))
    out["pcm"] = tts.synth(reply)
    return out


def decide(text: str, device: str = "sim", now: datetime | None = None) -> dict:
    """Returns {intent, reply, face, led, servo, timeline, pcm, reminder?, source}."""
    now = now or datetime.now()
    text = (text or "").strip()
    out = {"transcript": text, "timeline": [], "reminder": None}
    t0 = time.time()

    # 1) Safety on the input: never reaches the LLM
    flag = safety.check_input(text)
    if flag == "crisis":
        return _crisis(out)
    if flag == "medical":
        out.update(intent="medical", reply=scripts.MEDICAL_BLOCK, source="script", **_expr("medical"))
        out["pcm"] = tts.synth(scripts.MEDICAL_BLOCK)
        return out

    if not text:
        out.update(intent="unknown", reply=scripts.FALLBACK_UNKNOWN, source="script", **_expr("unknown"))
        out["pcm"] = tts.synth(out["reply"])
        return out

    # 2) Fast path: grounding is always scripted (safe + reliable)
    rule_intent = intents.classify(text)
    if rule_intent == "grounding":
        steps = scripts.GROUNDING_54321 if intents.grounding_variant(text) == "54321" else scripts.BOX_BREATHING
        pcm, timeline = _render_script(steps)
        out.update(intent="grounding", reply=" ".join(s[0] for s in steps), source="script", **_expr("grounding"))
        out["pcm"], out["timeline"] = pcm, timeline
        return out

    # 3) LLM for everything else, with scripted fallback
    hist = _history[device]
    try:
        data = llm.respond(text, list(hist), now)
        intent = data.get("intent", "chat")
        if intent == "crisis":
            return _crisis(out)  # LLM spotted risk the keywords missed
        reply = data["reply"]
        if not safety.check_output(reply):
            raise ValueError("LLM reply failed output safety check")
        if intent == "grounding":  # LLM noticed stress that rules missed
            pcm, timeline = _render_script(scripts.BOX_BREATHING)
            out.update(intent="grounding", reply=reply, source="llm+script", **_expr("grounding"))
            out["pcm"] = np.concatenate([tts.synth(reply), np.zeros(4000, np.int16), pcm])
            out["timeline"] = [dict(e, t=e["t"] + int(1000 * (len(out["pcm"]) - len(pcm)) / config.SAMPLE_RATE)) for e in timeline]
            return out
        rem = data.get("reminder") if intent == "set_reminder" else None
        # The LLM picks the intent and the wording; the clock maths comes from the rule parser,
        # because a small model gets "in one hour" wrong (it said 5 PM at 10:40 AM).
        parsed = intents.parse_reminder(text, now)
        asked_time = intent == "chat" and reply.startswith("Sure! What time")
        if parsed and (intent == "set_reminder" or asked_time):
            llm_rem = rem or {}
            rem = dict(parsed)
            if parsed["kind"] == "custom" and llm_rem.get("kind") in ("water", "medicine"):
                rem["kind"] = rem["label"] = llm_rem["kind"]
            elif parsed["kind"] == "custom" and llm_rem.get("label") not in (None, "", "custom"):
                rem["label"] = str(llm_rem["label"])[:24]
            if parsed.get("relative"):         # keep the model's words if they say "in ..." and no clock time
                wrong = asked_time or not re.search(r"\bin\b", reply) or re.search(r"\bat \d", reply)
            else:
                wrong = asked_time or llm_rem.get("time") != rem["time"] or llm_rem.get("repeat", "once") != rem["repeat"]
            if wrong:
                reply = _reminder_reply(rem)
            intent = "set_reminder"
        out.update(intent=intent, reply=reply, source="llm", **_expr(intent, data.get("face")))
    except Exception as e:
        log.warning("LLM unavailable (%s) -> scripted fallback", e)
        intent = rule_intent
        rem = intents.parse_reminder(text, now) if intent == "set_reminder" else None
        if intent == "affirmation":
            reply = scripts.pick(scripts.AFFIRMATIONS) + " " + scripts.pick(scripts.SMALL_ACTIONS)
        elif intent == "motivation":
            reply = scripts.pick(scripts.MOTIVATION)
        elif intent == "set_reminder":
            reply = f"Okay! I'll remind you at {rem['time']}." if rem else "Tell me what to remind you about and when, like: remind me to drink water at 3 pm."
        else:
            reply = scripts.FALLBACK_OFFLINE if intent == "chat" else scripts.FALLBACK_UNKNOWN
        out.update(intent=intent, reply=reply, source="fallback", **_expr(intent))

    # 4) Reminder creation
    if rem and rem.get("time"):
        try:
            kind = rem.get("kind") if rem.get("kind") in ("water", "medicine", "custom") else "custom"
            out["reminder"] = reminders.add(kind, rem["time"], rem.get("label") or kind, rem.get("repeat", "once"),
                                            rem.get("date") or now.strftime("%Y-%m-%d"))
        except Exception as e:
            log.warning("bad reminder from model: %s (%s)", rem, e)

    hist.append({"role": "user", "content": text})
    hist.append({"role": "assistant", "content": out["reply"]})
    out["pcm"] = tts.synth(out["reply"])
    log.info("decide %.2fs intent=%s src=%s", time.time() - t0, out["intent"], out["source"])
    return out
