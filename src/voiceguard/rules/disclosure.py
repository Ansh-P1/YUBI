"""Opening disclosure check: recording notice and automated/AI identity."""

import re

from ..normalize import clean
from ..schema import Turn

_OPENING_AGENT_TURNS = 2
_RECORDING = re.compile(
    r"\brecord(?:ed|ing)\b|\brecord\s+(?:ho|ki|kiya)\b|\bmonitored\b|रिकॉर्ड", re.I)
_AI_IDENTITY = re.compile(
    r"\b(?:automated|virtual|ai|a\.i\.|artificial[- ]intelligence|digital|"
    r"computer[- ]generated|robotic)\s+(?:voice\s+)?"
    r"(?:assistant|agent|voice|system|caller|call|bot|executive)\b"
    r"|\b(?:i am|i'm|this is|main)\s+(?:an?\s+|ek\s+)?(?:ai|bot|robot)\b", re.I)
_NEGATION = re.compile(r"\b(?:not|never|isn't|aren't|nahi)\b[\w\s]{0,15}$", re.I)


def _asserted(pattern: re.Pattern, text: str) -> bool:
    """True if the pattern occurs at least once without a preceding negation."""
    # Only a short window can hold the negation; slicing the whole prefix was quadratic.
    return any(not _NEGATION.search(text[max(0, m.start() - 30):m.start()])
               for m in pattern.finditer(text))


def missing_disclosures(turns: list[Turn]) -> list[str]:
    """Names of the required disclosures absent from the opening agent turns."""
    opening = [t.text for t in turns if t.speaker == "agent"][:_OPENING_AGENT_TURNS]
    if not opening:
        return []
    text = clean(" . ".join(opening))
    missing = []
    if not _asserted(_RECORDING, text):
        missing.append("recording")
    if not _asserted(_AI_IDENTITY, text):
        missing.append("automated_identity")
    return missing
