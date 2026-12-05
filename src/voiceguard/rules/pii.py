"""Checksum-validated PII detection and redaction (ADR-004)."""

import re
from dataclasses import dataclass

from ..normalize import Token, clean, digit_runs, tokenize

_D = ((0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
      (2, 3, 4, 0, 1, 7, 8, 9, 5, 6), (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
      (4, 0, 1, 2, 3, 9, 5, 6, 7, 8), (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
      (6, 5, 9, 8, 7, 1, 0, 4, 3, 2), (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
      (8, 7, 6, 5, 9, 3, 2, 1, 0, 4), (9, 8, 7, 6, 5, 4, 3, 2, 1, 0))
_P = ((0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
      (5, 8, 0, 3, 7, 9, 6, 1, 4, 2), (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
      (9, 4, 5, 3, 1, 2, 6, 8, 7, 0), (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
      (2, 7, 9, 3, 8, 0, 6, 4, 1, 5), (7, 0, 4, 6, 9, 1, 3, 2, 5, 8))

_PAN = re.compile(r"[A-Z]{3}[ABCFGHLJPT][A-Z][0-9]{4}[A-Z]")
_ACCOUNT_CONTEXT = re.compile(r"\b(?:account|a/c|acct|khata)\b|खाता", re.I)
_ID_CONTEXT = re.compile(r"\b(?:aadhaa?r|adhaar|card|cvv|pan)\b|आधार|कार्ड", re.I)
_CARD_PREFIXES = "234568"
_CONTEXT_CHARS = 60
_REDACT_MIN_DIGITS = 6
_MAX_STRAY_DIGITS = 2  # digits allowed to be left over beside a grouped identifier


def verhoeff_valid(number: str) -> bool:
    check = 0
    for i, digit in enumerate(reversed(number)):
        check = _D[check][_P[i % 8][int(digit)]]
    return check == 0


def luhn_valid(number: str) -> bool:
    total = 0
    for i, digit in enumerate(reversed(number)):
        value = int(digit) * (2 if i % 2 else 1)
        total += value - 9 if value > 9 else value
    return total % 10 == 0


@dataclass(frozen=True)
class PiiHit:
    kind: str  # aadhaar | card | pan | account | unverified
    start: int
    end: int

    @property
    def confirmed(self) -> bool:
        return self.kind != "unverified"


def _checksum_kind(digits: str) -> str:
    if len(digits) == 12 and digits[0] not in "01" and verhoeff_valid(digits):
        return "aadhaar"
    if 13 <= len(digits) <= 19 and digits[0] in _CARD_PREFIXES and luhn_valid(digits):
        return "card"
    return ""


def _segments(text: str, run: list[Token]) -> list[list[Token]]:
    """The whole run, its punctuation-separated parts, and edge-trimmed variants."""
    parts: list[list[Token]] = [[run[0]]]
    for prev, token in zip(run, run[1:]):
        if any(c in ",." for c in text[prev.end:token.start]):
            parts.append([])
        parts[-1].append(token)
    candidates = [run] + (parts if len(parts) > 1 else [])
    trimmed = []
    for segment in candidates:
        lo, hi = 0, len(segment)
        while lo < hi and segment[lo].ambiguous:
            lo += 1
        while hi > lo and segment[hi - 1].ambiguous:
            hi -= 1
        # Only treat an edge word as prose when what remains is written in numerals.
        # In a fully spoken number, "one" is a digit and dropping it invents a new number.
        numerals = all(t.text.isdigit() for t in segment[lo:hi])
        if (lo, hi) != (0, len(segment)) and lo < hi and numerals:
            trimmed.append(segment[lo:hi])
    return candidates + trimmed


def _find_checksum_ids(text: str, run: list[Token]) -> list[PiiHit]:
    hits: list[PiiHit] = []
    for segment in _segments(text, run):
        total = sum(len(t.digits) for t in segment)
        before = 0
        for i, first in enumerate(segment):
            digits = ""
            for j in range(i, len(segment)):
                digits += segment[j].digits
                if len(digits) > 19:
                    break
                whole = i == 0 and j == len(segment) - 1
                grouped = all(len(t.digits) >= 3 for t in segment[i:j + 1])
                after = total - before - len(digits)
                stray_ok = grouped and max(before, after) <= _MAX_STRAY_DIGITS
                kind = _checksum_kind(digits) if (whole or stray_ok) else ""
                if kind:
                    hits.append(PiiHit(kind, first.start, segment[j].end))
            before += len(first.digits)
    return hits


def _find_pans(text: str, tokens: list[Token]) -> list[PiiHit]:
    """PAN written compactly, spaced letter by letter, or with spoken digits."""
    pieces: list[str] = []
    for token in tokens:
        raw = token.digits or token.text
        # A lower or mixed case word of 2+ letters is prose, not part of a PAN.
        prose = raw.isalpha() and len(raw) > 1 and not raw.isupper()
        pieces.append("" if prose or not raw.isascii() else raw.upper())
    hits = []
    for i in range(len(tokens)):
        joined = ""
        for j in range(i, len(tokens)):
            if not pieces[j]:
                break
            joined += pieces[j]
            if len(joined) >= 10:
                if len(joined) == 10 and _PAN.fullmatch(joined):
                    hits.append(PiiHit("pan", tokens[i].start, tokens[j].end))
                break
    return hits


def find_pii(text: str) -> tuple[str, list[PiiHit]]:
    """Return the cleaned text and the PII hits (offsets refer to the cleaned text)."""
    cleaned = clean(text)
    tokens = tokenize(cleaned)
    hits = _find_pans(cleaned, tokens)
    for run in digit_runs(cleaned, tokens):
        found = _find_checksum_ids(cleaned, run)
        if not found:
            length = sum(len(t.digits) for t in run)
            start, end = run[0].start, run[-1].end
            before = cleaned[max(0, start - _CONTEXT_CHARS):start]
            if 9 <= length <= 18 and _ACCOUNT_CONTEXT.search(before):
                found = [PiiHit("account", start, end)]
            elif length >= 9 and _ID_CONTEXT.search(before):
                # Looks like an identifier being read out, but cannot be verified.
                found = [PiiHit("unverified", start, end)]
        hits.extend(found)
    return cleaned, sorted(set(hits), key=lambda h: (h.start, h.end, h.kind))


def redact(text: str) -> str:
    """Mask every PAN and long digit run, keeping the last four characters.

    Deliberately broader than detection: over-redacting is safe, leaking is not.
    """
    cleaned = clean(text)
    tokens = tokenize(cleaned)
    spans = [(h.start, h.end) for h in _find_pans(cleaned, tokens)]
    for run in digit_runs(cleaned, tokens):
        if sum(len(t.digits) for t in run) >= _REDACT_MIN_DIGITS:
            spans.append((run[0].start, run[-1].end))
    merged: list[list[int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    for start, end in reversed(merged):
        original = tokenize(cleaned[start:end])
        compact = "".join(t.digits or t.text for t in original)
        cleaned = f"{cleaned[:start]}[XXXX{compact[-4:]}]{cleaned[end:]}"
    return cleaned
