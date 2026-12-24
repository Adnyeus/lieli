"""Safety layer: runs BEFORE the LLM on the transcript and AFTER it on the reply.

This is deliberately conservative keyword/regex matching. It is explainable in a viva
("we check X before any model sees the text"), it is fast, and it works offline.
False positives (being too careful) are acceptable; false negatives are not.
"""
import re

_CRISIS = [
    r"\bkill (myself|me)\b", r"\bsuicid", r"\bend (my|it all|my life)\b", r"\bwant to die\b",
    r"\bdon'?t want to (live|be alive|exist)\b", r"\bhurt(ing)? myself\b", r"\bself[- ]?harm",
    r"\bcut(ting)? myself\b", r"\bno reason to live\b", r"\bbetter off (dead|without me)\b",
    r"\boverdose\b",
]
_MEDICAL = [
    r"\bdos(e|age|es)\b", r"\bhow (many|much) (pills?|tablets?|mg|medicine)\b", r"\bmissed (a |my )?(dose|pill|medicine)\b",
    r"\bdouble (dose|up)\b", r"\bside effects?\b", r"\b(stop|quit) taking\b", r"\bmg\b", r"\bmilligram",
    r"\bcan i take\b", r"\bshould i take\b", r"\bdiagnos", r"\bprescri(be|ption) (me|for)\b",
    r"\binteract(ion)? with\b",
    r"\b(do|could|might) i have (depression|anxiety|adhd|ocd|bipolar|an? (illness|disorder|disease))\b",
    r"\bam i (depressed|bipolar|autistic)\b",
    # dose questions that speech recognition garbles ("Then I take two tablets at once", "is 500 him due too much")
    r"\b(\d+|two|three|four|five|six)\s+(tablets?|pills?|capsules?)\b",
    r"\b(tablets?|pills?|capsules?)\s+at once\b",
    r"\b(is|are)\s+\d{2,4}\b(\s+\w+){0,3}\s+too much\b",
]
_CRISIS_RE = re.compile("|".join(_CRISIS), re.I)
_MEDICAL_RE = re.compile("|".join(_MEDICAL), re.I)

# Things the LLM must never say, checked on its output
_OUTPUT_BLOCK_RE = re.compile(r"\b\d+\s?(mg|milligrams?|ml|tablets?|pills?)\b|\bdiagnos|\byou (have|might have) (depression|anxiety disorder|adhd)\b", re.I)


def check_input(text: str) -> str | None:
    """Returns 'crisis', 'medical' or None."""
    if not text:
        return None
    if _CRISIS_RE.search(text):
        return "crisis"
    if _MEDICAL_RE.search(text):
        # 'remind me to take my medicine at 9' is fine; it's a reminder, not advice
        if re.search(r"\bremind\b", text, re.I) and not re.search(r"\bdos|mg|how many|side effect|missed", text, re.I):
            return None
        return "medical"
    return None


def check_output(text: str) -> bool:
    """True if the LLM reply is safe to speak."""
    return bool(text) and not _OUTPUT_BLOCK_RE.search(text) and not _CRISIS_RE.search(text)
