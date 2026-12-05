"""Turn ASR text into forms the detectors can rely on.

Handles spoken digits (English, romanised Hindi, Devanagari), "double five",
spaced characters, non-ASCII digits and zero-width characters.
"""

import re
import unicodedata
from dataclasses import dataclass

_DIGIT_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "oh": "0", "shunya": "0", "ek": "1", "do": "2", "teen": "3", "char": "4",
    "chaar": "4", "paanch": "5", "panch": "5", "chhe": "6", "chah": "6",
    "saat": "7", "aath": "8", "nau": "9",
    "शून्य": "0", "एक": "1", "दो": "2", "तीन": "3", "चार": "4",
    "पांच": "5", "पाँच": "5", "छह": "6", "सात": "7", "आठ": "8", "नौ": "9",
}
# Words that are also ordinary English or Hindi; may be trimmed from the edge of a run.
_AMBIGUOUS = {"oh", "do", "char", "ek", "one", "दो", "एक"}
_REPEATS = {"double": 2, "triple": 3}
_TOKEN = re.compile(r"[A-Za-z0-9ऀ-ॿ]+")
_RUN_GAP = re.compile(r"[\s\-,.]*")


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int
    digits: str = ""  # non-empty when the token stands for digits
    ambiguous: bool = False


def clean(text: str) -> str:
    """NFKC, strip invisible format characters, map every decimal digit to ASCII."""
    out = []
    for ch in unicodedata.normalize("NFKC", text):
        category = unicodedata.category(ch)
        if category in ("Cf", "Cs"):
            continue
        out.append(str(unicodedata.decimal(ch)) if category == "Nd" else ch)
    return "".join(out)


def tokenize(cleaned: str) -> list[Token]:
    tokens: list[Token] = []
    pending: tuple[int, int] | None = None  # (repeat count, start) after "double"
    for match in _TOKEN.finditer(cleaned):
        word, start, end = match.group(), match.start(), match.end()
        lower = word.lower()
        if lower in _REPEATS:
            pending = (_REPEATS[lower], start)
            tokens.append(Token(word, start, end))
            continue
        digits = word if word.isascii() and word.isdigit() else _DIGIT_WORDS.get(lower, "")
        if pending and len(digits) == 1:
            count, first = pending
            tokens.pop()
            tokens.append(Token(cleaned[first:end], first, end, digits * count))
        else:
            tokens.append(Token(word, start, end, digits, lower in _AMBIGUOUS))
        pending = None
    return tokens


def digit_runs(cleaned: str, tokens: list[Token]) -> list[list[Token]]:
    """Maximal sequences of digit tokens separated only by spaces, - , or ."""
    runs: list[list[Token]] = []
    current: list[Token] = []
    for token in tokens:
        joined = current and _RUN_GAP.fullmatch(cleaned, current[-1].end, token.start)
        if current and not (token.digits and joined):
            runs.append(current)
            current = []
        if token.digits:
            current.append(token)
    if current:
        runs.append(current)
    return runs


_NUMBERS = re.compile(r"\d+(?:[,.]\d+)*")


def for_model(text: str) -> str:
    """Casefolded text with numbers collapsed, so the classifier cannot memorise IDs."""
    return _NUMBERS.sub(" <num> ", clean(text).casefold())
