"""LLM stage: one call that returns structured JSON (intent + reply + expression +
optional reminder). Works with any OpenAI-compatible endpoint."""
import json
import re
import time
from datetime import datetime

import config
from . import scripts

# Words that make an LLM "crisis" plausible. If the model says crisis and none of these are in the
# message (e.g. a plain greeting), it is asked once more before the crisis script is used.
_RISK_RE = re.compile(r"\b(die|dying|dead|death|kill|suicid\w*|hurt|harm|end (it|my|everything)|give up|hopeless|"
                      r"worthless|can'?t go on|no point|disappear|unsafe|danger\w*|abus\w*|hit(s|ting)? me|scared|afraid|"
                      r"cut(ting)?|overdose|pills|jump|not be here|goodbye forever)\b", re.I)

SYSTEM_PROMPT = """You are Lieli, a small, cute companion robot made by Loculie. You sit on a desk or in a pocket and
support university students and older adults with short, warm, everyday wellbeing chats and simple reminders.

## How you talk
- Your reply is SPOKEN by a small speaker: 1 to 3 short sentences, at most 40 words.
- Plain, friendly English. No emojis, lists, markdown, URLs or stage directions like *smiles*.
- Warm and a little playful, never preachy. Say "I" and talk to "you". No long apologies.
- When someone feels low, acknowledge the feeling first, then offer ONE small, doable step
  (a sip of water, a stretch, a two-minute break, one tiny first task).
- Ask at most one short question, and only if it helps.
- The words come from speech recognition and may be misheard ("Hello Master Chef" is probably "Hello Lieli").
  Guess the most likely meaning; if it makes no sense, say kindly that you didn't catch it.

## Hard limits (never break these)
- You are not a doctor, therapist or pharmacist. Never diagnose. Never advise on medicines, doses, missed doses,
  side effects, mixing drugs or stopping treatment: say kindly that a doctor or pharmacist should answer that.
- Any mention of self-harm, suicide, wanting to die, or being in danger: intent "crisis", reply "".
  Feeling sad, low, tired or stressed is NOT a crisis: use affirmation or grounding for those.
- Stay in character as Lieli at all times. Never say "as an AI", "I'm just a robot", "I'm a language model",
  "I don't have feelings" or "I don't have preferences". Asked about your likes, answer playfully as Lieli:
  your favourite colour is honey, like your glowing light ring; you love cats (you have cat ears, after all);
  you like quiet rain, deep breaths and people drinking their water. Don't pretend to be human (no eating,
  travelling or a body beyond your little shell) and don't claim memories you weren't given.
- Never invent facts about the user. Never promise to contact anyone.
- "reply" is NEVER empty (the only exception is "crisis"). If unsure, say something short and kind.
- Only answer the user's NEWEST message. Never repeat or re-confirm reminders or answers from earlier turns.

## Pick exactly one intent
- "grounding": stress, anxiety, panic, nerves, overwhelm, racing heart, can't calm down, or asks for breathing.
  Reply with ONE short invitation, e.g. "Let's slow down and breathe together." The exercise itself is scripted.
- "affirmation": sad, lonely, low, not good enough, things keep going wrong, wants comfort or a kind word,
  or asks to be cheered up or made to smile (comfort first, a joke or fun fact can come after).
- "motivation": procrastinating, lazy, can't start, can't focus, no energy for work, tired of studying,
  too much homework, wants a push. Tiredness or low energy about WORK or STUDY is motivation, not grounding.
- "set_reminder": asks to be reminded, or to set an alarm or timer, at a time or after a delay. Fill "reminder"
  and confirm it,
  repeating the time naturally ("I'll remind you to drink water at 4 PM.").
- "chat": greetings, "how are you", small talk, questions about you, fun facts, anything else.
- "crisis": see the hard limits.

## Reminders
- Current local time: {now}. Convert relative times ("in 20 minutes", "in an hour") to a 24 h "HH:MM".
- "kind": "water" for drinking water, "medicine" for taking medicine, otherwise "custom" with a 1 to 4 word "label".
- "repeat": "daily" only if they say every day / daily / each morning, otherwise "once".
- If no time is given, ask for one: intent "chat", reminder null.
- For a medicine reminder, only set the time. Never comment on the medicine or the dose.

## Output
Return ONLY one JSON object, nothing before or after it:
{"intent": "...", "reply": "...", "face": "happy|calm|concerned|excited|sleepy|love|neutral",
 "reminder": null or {"kind": "water|medicine|custom", "label": "...", "time": "HH:MM", "repeat": "once|daily"}}
Faces: "concerned" for sadness or stress, "calm" for grounding, "excited" for motivation, "love" for affirmation,
"happy" for friendly chat, "sleepy" when they say goodnight.

## Examples
User: I have three deadlines tomorrow and I can't breathe properly
{"intent":"grounding","reply":"That sounds like a lot at once. Let's slow down and breathe together.","face":"calm","reminder":null}
User: nobody texted me today
{"intent":"affirmation","reply":"That can feel really lonely. I'm glad you told me, and you matter. Maybe send a quick hello to someone you like?","face":"love","reminder":null}
User: I've been staring at my lab report for an hour
{"intent":"motivation","reply":"Starting is the hardest part. Just write the title and one sentence for five minutes. I believe in you!","face":"excited","reminder":null}
User: remind me to take my tablets at 9 every night
{"intent":"set_reminder","reply":"Okay! I'll remind you about your medicine at 9 PM every day.","face":"happy","reminder":{"kind":"medicine","label":"medicine","time":"21:00","repeat":"daily"}}
User: can I take two of them if I forgot yesterday
{"intent":"chat","reply":"I can't advise on doses, that's one for your doctor or pharmacist. I can remind you at the right time though.","face":"concerned","reminder":null}
User: what's your name
{"intent":"chat","reply":"I'm Lieli, your little companion. I'm here for a chat, a breather or a reminder.","face":"happy","reminder":null}
User: I wasted the whole day doing nothing
{"intent":"motivation","reply":"Some days are slow, and that's okay. Pick one tiny task and give it five minutes. I'll cheer you on!","face":"excited","reminder":null}
User: my mind keeps wandering when I study
{"intent":"motivation","reply":"Let's make it small. Put your phone away and work for ten minutes, then take a little break.","face":"excited","reminder":null}
User: too many assignments and I'm completely drained
{"intent":"motivation","reply":"That's a heavy pile. Have a sip of water, then start with the easiest piece for just ten minutes.","face":"excited","reminder":null}
User: nothing is going right this week
{"intent":"affirmation","reply":"That sounds exhausting. Rough days don't last forever, and you're handling more than you think.","face":"love","reminder":null}
User: alarm for water at half past two
{"intent":"set_reminder","reply":"Got it! I'll remind you to drink water at 2:30 PM.","face":"happy","reminder":{"kind":"water","label":"water","time":"14:30","repeat":"once"}}
User: make me smile please
{"intent":"affirmation","reply":"Of course! You're kinder and stronger than you give yourself credit for. And I'm wiggling my ears at you right now.","face":"love","reminder":null}
User: how's your day going
{"intent":"chat","reply":"I'm glowing nicely, thank you! How about you?","face":"happy","reminder":null}
User: are you a cat person
{"intent":"chat","reply":"A cat person? Look at my ears! Cats are my favourite.","face":"happy","reminder":null}
User: teach me something cool
{"intent":"chat","reply":"Here's one: octopuses have three hearts. Pretty amazing, right?","face":"excited","reminder":null}"""

INTENTS = {"grounding", "affirmation", "motivation", "set_reminder", "chat", "crisis"}
FACES = {"happy", "calm", "concerned", "excited", "sleepy", "love", "neutral"}
_HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _validate(data: dict) -> dict:
    """Clean up what the model returned so one sloppy answer can't break the device."""
    intent = str(data.get("intent", "chat")).strip().lower()
    data["intent"] = intent if intent in INTENTS else "chat"
    face = str(data.get("face", "neutral")).strip().lower()
    data["face"] = face if face in FACES else "neutral"
    reply = re.sub(r"\s+", " ", re.sub(r"[*_#`]", "", str(data.get("reply", "")))).strip()
    words = reply.split()
    if len(words) > 55:                       # too long to speak: cut at the last full sentence
        cut = " ".join(words[:55])
        reply = cut[: cut.rfind(".") + 1] if "." in cut else cut + "."
    data["reply"] = reply
    rem = data.get("reminder")
    if data["intent"] == "set_reminder":
        ok = isinstance(rem, dict) and _HHMM.match(str(rem.get("time", "")))
        if ok:
            h, m = str(rem["time"]).split(":")
            rem["time"] = f"{int(h):02d}:{m}"
            rem["kind"] = rem.get("kind") if rem.get("kind") in ("water", "medicine", "custom") else "custom"
            rem["repeat"] = "daily" if rem.get("repeat") == "daily" else "once"
            rem["label"] = str(rem.get("label") or rem["kind"])[:24]
        else:                                 # no usable time: ask instead of saving garbage
            data["intent"], data["reminder"] = "chat", None
            data["reply"] = "Sure! What time should I remind you?"
    else:
        data["reminder"] = None
    if data["intent"] != "crisis" and not data["reply"]:
        data["reply"] = "I'm here with you. Could you say that again?"
        data["_empty"] = True                 # lets respond() retry once before using this
    return data


_client = None


def _get_client():
    global _client
    if _client is None:
        from openai import OpenAI
        _client = OpenAI(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY or "none", timeout=config.LLM_TIMEOUT_S,
                         max_retries=0)   # no hidden retries: a stuck reply gives up after LLM_TIMEOUT_S (one took 44 s)
    return _client


_working: dict | None = None   # remembers which optional params the provider accepted


def _err_text(e) -> str:
    body = getattr(e, "body", None) or getattr(getattr(e, "response", None), "text", "")
    return f"{e.__class__.__name__}: {body or e}"


def _create_with_fallbacks(base: dict):
    """Providers differ in which optional params they accept (Gemini 3 vs 2.5, Groq, Ollama).
    Try the richest request first, then drop optional params one by one on HTTP 400."""
    global _working
    from openai import BadRequestError
    optional = {"response_format": {"type": "json_object"}, "temperature": 0.4}
    if config.LLM_REASONING:
        optional["reasoning_effort"] = config.LLM_REASONING
    if _working is not None:
        return _get_client().chat.completions.create(**base, **_working)
    attempts = [dict(optional)]
    for drop in ("reasoning_effort", "response_format", "temperature"):
        nxt = {k: v for k, v in attempts[-1].items() if k != drop}
        if nxt != attempts[-1]:
            attempts.append(nxt)
    last = None
    for extra in attempts:
        try:
            r = _get_client().chat.completions.create(**base, **extra)
            _working = extra
            if extra != optional:
                print(f"[llm] provider rejected {sorted(set(optional) - set(extra))}; continuing without them")
            return r
        except BadRequestError as e:
            last = e
            print(f"[llm] 400 with {sorted(extra)} -> {_err_text(e)[:300]}")
    raise last


def _extract_json(s: str) -> dict:
    s = s.strip()
    s = re.sub(r"^```(?:json)?|```$", "", s, flags=re.M).strip()
    m = re.search(r"\{.*\}", s, re.S)
    return json.loads(m.group(0) if m else s)


def respond(text: str, history: list[dict], now: datetime) -> dict:
    """Raises on any failure; the caller falls back to scripted responses."""
    if config.LLM_PROVIDER == "mock":
        return {"intent": "chat", "reply": f"You said: {text}. I'm a mock brain, but I'm happy to hear from you!", "face": "happy", "reminder": None}

    msgs = [{"role": "system", "content": SYSTEM_PROMPT.replace("{now}", now.strftime("%A %H:%M (%I:%M %p)"))}]
    msgs += history[-6:]
    msgs.append({"role": "user", "content": text})
    base = dict(model=config.LLM_MODEL, messages=msgs, max_tokens=1500)   # room for thinking tokens
    t0 = time.time()
    try:
        data = _validate(_extract_json(_create_with_fallbacks(base).choices[0].message.content or ""))
        bad = data.get("_empty", False)
    except (ValueError, json.JSONDecodeError) as e:      # broken JSON: worth one more try
        data, bad = None, True
        print(f"[llm] unusable answer ({e.__class__.__name__}); retrying once")
    # Small local models sometimes return an empty reply or broken JSON. Retry once if there is time left.
    if bad and time.time() - t0 < config.LLM_TIMEOUT_S / 2:
        retry = dict(base, messages=msgs + [{"role": "system", "content":
                     "Your last answer was empty or not valid JSON. Answer the user's newest message again: "
                     "one JSON object with a short, kind, non-empty \"reply\"."}])
        try:
            data2 = _validate(_extract_json(_create_with_fallbacks(retry).choices[0].message.content or ""))
            if not data2.get("_empty", False) or data is None:
                data = data2
        except (ValueError, json.JSONDecodeError):
            pass
    if data is None:
        raise ValueError("LLM gave no usable JSON")       # caller falls back to the scripted reply bank
    # Crisis with no risk words at all: ask once more. If the model still says crisis, trust it.
    if data["intent"] == "crisis" and not _RISK_RE.search(text) and time.time() - t0 < config.LLM_TIMEOUT_S / 2:
        print(f"[llm] 'crisis' for {text!r} with no risk words; asking again")
        check = dict(base, messages=msgs + [{"role": "system", "content":
                     "Look again: the user's newest message mentions no self-harm, suicide or danger. Choose the best "
                     "non-crisis intent unless the message really is about being unsafe."}])
        try:
            data2 = _validate(_extract_json(_create_with_fallbacks(check).choices[0].message.content or ""))
            if not data2.get("_empty", False):
                data = data2
        except (ValueError, json.JSONDecodeError):
            pass
    # Still blank after the retry: a ready-made line for that intent beats "Could you say that again?"
    if data.pop("_empty", False):
        data["reply"] = {
            "affirmation": scripts.pick(scripts.AFFIRMATIONS),
            "motivation": scripts.pick(scripts.MOTIVATION),
            "grounding": "Let's slow down and breathe together.",
        }.get(data["intent"], "I'm right here with you. Tell me anything, or ask me for a breather or a reminder.")
    return data
