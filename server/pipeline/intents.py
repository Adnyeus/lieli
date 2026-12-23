"""Fast rule-based intent classifier. Used (a) as the offline fallback when the LLM is
unavailable and (b) to short-circuit obvious requests so they skip the LLM entirely
(faster and more reliable on demo day).

Intents (the five from the proposal + two utility ones):
  grounding, affirmation, motivation, set_reminder_water, set_reminder_medicine,
  chat, unknown
"""
import re
from datetime import datetime, timedelta

INTENTS = ["grounding", "affirmation", "motivation", "set_reminder", "chat", "unknown"]

_RULES = [
    ("grounding", r"\b(anxious|anxiety|panic|panicking|stressed|stress|overwhelm\w*|breath|breathe|breathing|calm (me )?down|grounding|nervous|5 4 3 2 1|five four three)\b"),
    ("set_reminder", r"\bremind\b|\breminder\b|\balarm\b"),
    ("motivation", r"\b(motivat|lazy|procrastinat|can'?t focus|can'?t start|study|studying|exam|assignment|unproductive)\w*"),
    ("affirmation", r"\b(sad|low|down|lonely|tired|bad day|feel bad|feel low|worthless|upset|cheer me|kind word|affirmation|compliment)\b"),
]


def classify(text: str) -> str:
    t = (text or "").lower()
    if not t.strip():
        return "unknown"
    for intent, pat in _RULES:
        if re.search(pat, t):
            return intent
    return "chat"


def grounding_variant(text: str) -> str:
    t = (text or "").lower()
    if re.search(r"5 4 3 2 1|five four three|ground|senses|look around", t):
        return "54321"
    return "box"


_TIME_RE = re.compile(r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?", re.I)
_IN_RE = re.compile(r"\bin\s+(\d{1,3})\s*(minute|min|hour|hr)s?\b", re.I)


def parse_reminder(text: str, now: datetime) -> dict | None:
    """Very small offline parser: 'remind me to drink water at 3 pm' / 'in 20 minutes'.
    The LLM path does this better; this is the fallback."""
    t = (text or "").lower()
    kind = "medicine" if re.search(r"medicine|medication|pill|tablet|meds", t) else ("water" if re.search(r"water|drink|hydrat|sip", t) else "custom")
    m_in = _IN_RE.search(t)
    if m_in:
        n = int(m_in.group(1))
        when = now + (timedelta(hours=n) if m_in.group(2).startswith("h") else timedelta(minutes=n))
        return {"kind": kind, "time": when.strftime("%H:%M"), "repeat": "once", "date": when.strftime("%Y-%m-%d"), "label": kind}
    m = _TIME_RE.search(t)
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").replace(".", "")
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    if h > 23 or mi > 59:
        return None
    repeat = "daily" if re.search(r"every ?day|daily|each day", t) else "once"
    day = now if (h, mi) > (now.hour, now.minute) else now + timedelta(days=1)
    return {"kind": kind, "time": f"{h:02d}:{mi:02d}", "repeat": repeat, "date": day.strftime("%Y-%m-%d"), "label": kind}
