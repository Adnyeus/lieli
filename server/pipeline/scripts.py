"""Pre-approved, scripted content. The LLM never generates these, so they stay safe
and work with no internet. The same text is rendered to WAV for the ESP32's offline
clip bank by tools/make_fallback_audio.py, so keep ids stable."""
import random

AFFIRMATIONS = [
    "You are doing better than you think. One small step at a time is still progress.",
    "It is okay to rest. Resting is part of getting things done.",
    "You have handled hard days before, and you can handle this one too.",
    "You do not have to be perfect to be proud of yourself today.",
    "Your effort matters, even when nobody sees it. I see it.",
    "Take a breath. You are allowed to go slowly.",
]

MOTIVATION = [
    "Let's pick one tiny task and do just that for ten minutes. I'll be right here.",
    "Start small. Open the book, read one page, and then we'll see.",
    "You don't need to feel ready to begin. Beginning is what makes you ready.",
    "Future you will be so thankful for the next twenty minutes. Let's go!",
]

SMALL_ACTIONS = [
    "Maybe have a sip of water.",
    "How about standing up and stretching for a moment?",
    "Try looking out of a window for a few seconds.",
]

# Each step: (spoken text, seconds of silence after it). The LED/servo pacing on the
# device follows the 'led' pattern in the response, synced to playback start.
# Each step: (text, pause_after_s[, min_step_s]). min_step_s pads with silence so a phase
# lasts that long however fast the voice speaks. Paced breathing: in 5 s, hold 4 s,
# out 6 s, rest 2 s (a long out-breath is what calms you), three rounds.
_ROUND = [
    ("Breathe in slowly through your nose.", 0.0, 5.0),
    ("Hold.", 0.0, 4.0),
    ("And breathe out, slowly.", 0.0, 6.0),
    ("Rest.", 0.0, 2.0),
]
BOX_BREATHING = (
    [("Let's breathe together. Sit comfortably, and follow my light.", 1.5)]
    + _ROUND
    + [("Again.", 0.3)] + _ROUND
    + [("One more time.", 0.3)] + _ROUND
    + [("Well done. Notice how your body feels now.", 0.0)]
)

GROUNDING_54321 = [
    ("Let's ground ourselves. Take your time, and look around you.", 2.0),
    ("Name five things you can see.", 9.0),
    ("Now four things you can touch.", 8.0),
    ("Three things you can hear.", 7.0),
    ("Two things you can smell.", 6.0),
    ("And one thing you can taste.", 5.0),
    ("Great job. You are here, and you are okay.", 0.0),
]

CRISIS = (
    "I'm really glad you told me. I'm only a small robot and I can't help with this "
    "the way a person can. Please talk to someone you trust right now, like a family "
    "member, friend, or teacher. If you are in danger, call {emergency} immediately.{helpline}"
)

MEDICAL_BLOCK = (
    "I can't give advice about medicines or doses. Please follow your prescription, "
    "and ask your doctor or pharmacist if you're unsure."
)

REMINDER_LINES = {
    "water": "Tiny sip time! Let's drink some water.",
    "medicine": "It's time for your medicine. Please take it as prescribed, then press the done button.",
    "custom": "Reminder: {label}.",
}
ACK_LINES = {
    "water": "Thank you! I'm proud of you.",
    "medicine": "Thank you. I've noted that you took it.",
    "custom": "Got it, thanks!",
}

FALLBACK_UNKNOWN = "I didn't quite catch that. You can ask me for a breathing exercise, a kind word, or a reminder."
FALLBACK_OFFLINE = "I'm having trouble thinking right now, but I'm still here with you."


def pick(lst):
    return random.choice(lst)


def crisis_text(helpline: str, emergency: str) -> str:
    extra = f" You can also call {helpline}." if helpline else ""
    return CRISIS.format(emergency=emergency, helpline=extra)


# Clip bank for offline mode on the ESP32 (id -> text). Rendered by tools/make_fallback_audio.py
def offline_clip_bank(helpline: str, emergency: str) -> dict:
    bank = {
        "hello": "Hi! I'm Lieli. Hold my button and talk to me.",
        "listening": "I'm listening.",
        "offline": FALLBACK_OFFLINE,
        "unknown": FALLBACK_UNKNOWN,
        "water": REMINDER_LINES["water"],
        "medicine": REMINDER_LINES["medicine"],
        "ack_water": ACK_LINES["water"],
        "ack_medicine": ACK_LINES["medicine"],
        "medical_block": MEDICAL_BLOCK,
        "crisis": crisis_text(helpline, emergency),
        "muted": "Okay, I'll be quiet.",
        "unmuted": "I'm back!",
        "pet": "Hey! That tickles!",
    }
    for i, a in enumerate(AFFIRMATIONS):
        bank[f"affirm_{i}"] = a
    return bank
