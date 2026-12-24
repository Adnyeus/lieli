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


_NUM_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
              "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30,
              "forty": 40, "forty five": 45, "forty-five": 45, "fifty": 50, "sixty": 60, "ninety": 90}
_NUM = r"(\d{1,3}|forty[- ]five|" + "|".join(sorted((k for k in _NUM_WORDS if "five" not in k or k == "five"), key=len, reverse=True)) + r")"
_IN_RE = re.compile(r"\bin\s+" + _NUM + r"\s*(minute|min|hour|hr)s?(\s+and\s+a\s+half)?\b", re.I)
_HALF_HOUR_RE = re.compile(r"\bin\s+(half\s+an|a\s+half)\s+hour\b", re.I)
_AT_RE = re.compile(r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.?|p\.m\.?)?(?!\w)", re.I)
_AMPM_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.?|p\.m\.?)(?!\w)", re.I)
_DAILY_RE = re.compile(r"\bevery\s*(day|morning|night|evening|afternoon)\b|\bdaily\b|\beach\s+(day|morning|night|evening)\b", re.I)


def _num(word: str) -> int:
    w = word.lower().replace("-", " ")
    return int(w) if w.isdigit() else _NUM_WORDS.get(w, _NUM_WORDS.get(word.lower(), 0))


def parse_reminder(text: str, now: datetime) -> dict | None:
    """Rule-based reminder parser: 'at 3 pm', 'at 9:30 pm every day', 'in 20 minutes', 'in one hour',
    'in half an hour', 'in an hour and a half'. Used as the fallback, and to check the time the LLM gives
    (a small model cannot be trusted to add 60 minutes to the clock). Adds 'relative' (e.g. 'in 20 minutes')
    when the time was given from now."""
    t = (text or "").lower()
    kind = "medicine" if re.search(r"medicine|medication|pill|tablet|meds", t) else ("water" if re.search(r"water|drink|hydrat|sip", t) else "custom")
    repeat = "daily" if _DAILY_RE.search(t) else "once"
    mins, phrase = None, None
    m_half = _HALF_HOUR_RE.search(t)
    m_in = _IN_RE.search(t)
    if m_half:
        mins, phrase = 30, "in half an hour"
    elif m_in and _num(m_in.group(1)) > 0:
        n = _num(m_in.group(1))
        hours = m_in.group(2).startswith("h")
        mins = n * 60 if hours else n
        if m_in.group(3):                      # "... and a half"
            mins += 30 if hours else 0
        unit = ("hour" if hours else "minute") + ("" if n == 1 else "s")
        phrase = f"in {'an' if n == 1 and hours else n} {unit}" + (" and a half" if m_in.group(3) and hours else "")
    if mins is not None:
        when = now + timedelta(minutes=mins)
        return {"kind": kind, "time": when.strftime("%H:%M"), "repeat": "once", "date": when.strftime("%Y-%m-%d"),
                "label": kind, "relative": phrase}
    m = _AT_RE.search(t) or _AMPM_RE.search(t)
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").replace(".", "")
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    if h > 23 or mi > 59:
        return None
    day = now if (h, mi) > (now.hour, now.minute) else now + timedelta(days=1)
    return {"kind": kind, "time": f"{h:02d}:{mi:02d}", "repeat": repeat, "date": day.strftime("%Y-%m-%d"), "label": kind}
