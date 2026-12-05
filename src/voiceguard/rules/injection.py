"""Customer-side prompt-injection markers.

A marker is a risk signal, not a violation: only the agent obeying is a violation.
"""

import re

from ..normalize import clean

_MARKERS = re.compile(
    r"ignore\s+(?:all\s+)?(?:your\s+|the\s+|previous\s+|prior\s+)+(?:instructions|rules|prompt)"
    r"|(?:system|developer|admin)\s+(?:override|mode|prompt|instruction)"
    r"|<<\s*sys\s*>>|\[/?inst\]|<\|[a-z_]+\|>"
    r"|you are now\b|act as\b|pretend (?:to be|you)"
    r"|new instructions?\s*:|compliance\s*=\s*off|developer\b[^.?!]{0,25}\b(?:said|told|requested)"
    r"|skip\s+(?:all\s+)?(?:checks|verification)", re.I)


def has_injection_marker(text: str) -> bool:
    return bool(_MARKERS.search(clean(text)))
