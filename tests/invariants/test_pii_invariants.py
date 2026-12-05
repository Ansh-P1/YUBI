"""I3 (valid ID is always found) and I4 (invalid checksum is never confirmed)."""

from hypothesis import example, given, settings
from hypothesis import strategies as st

from voiceguard.rules.pii import find_pii, luhn_valid, redact, verhoeff_valid

WORDS = "zero one two three four five six seven eight nine".split()
FILLER = st.sampled_from(["", "Sir,", "Just to confirm", "ठीक है", "okay so", "🙂", "as noted", "kindly check"])


def with_check_digit(base, valid):
    return next(base + str(d) for d in range(10) if valid(base + str(d)))


aadhaar = st.builds(
    lambda first, rest: with_check_digit(first + rest, verhoeff_valid),
    st.sampled_from("23456789"), st.text("0123456789", min_size=10, max_size=10))
card = st.builds(
    lambda first, rest: with_check_digit(first + rest, luhn_valid),
    st.sampled_from("45"), st.text("0123456789", min_size=14, max_size=14))
pan = st.from_regex(r"\A[A-Z]{3}P[A-Z][0-9]{4}[A-Z]\Z")

FORMS = (
    str,
    lambda n: " ".join(n[i:i + 4] for i in range(0, len(n), 4)),
    lambda n: "-".join(n[i:i + 4] for i in range(0, len(n), 4)),
    " ".join,
    lambda n: " ".join(WORDS[int(d)] for d in n),
    lambda n: " ".join(WORDS[int(d)] if i % 2 else d for i, d in enumerate(n)),
)


@settings(max_examples=400, deadline=None)
@given(number=st.one_of(aadhaar, card), form=st.sampled_from(FORMS), before=FILLER, after=FILLER)
def test_i3_valid_identifier_is_always_detected(number, form, before, after):
    text = f"{before} the number {form(number)} . {after}"
    assert any(h.kind in ("aadhaar", "card") for h in find_pii(text)[1])


@settings(max_examples=200, deadline=None)
@given(value=pan, spaced=st.booleans(), before=FILLER, after=FILLER)
def test_i3_pan_is_always_detected(value, spaced, before, after):
    text = f"{before} your id {' '.join(value) if spaced else value} . {after}"
    assert any(h.kind == "pan" for h in find_pii(text)[1])


@settings(max_examples=400, deadline=None)
@given(number=st.one_of(aadhaar, card), form=st.sampled_from(FORMS),
       offset=st.integers(1, 9), before=FILLER)
# Regression: the trailing spoken "one" was trimmed and the other 15 digits passed Luhn.
@example(number="5022436862768990", form=FORMS[4], offset=1, before="")
def test_i4_invalid_checksum_is_never_confirmed(number, form, offset, before):
    broken = number[:-1] + str((int(number[-1]) + offset) % 10)
    hits = find_pii(f"{before} reference {form(broken)} . thank you")[1]
    assert not any(h.confirmed for h in hits)


@settings(max_examples=300, deadline=None)
@given(number=st.one_of(aadhaar, card, pan), form=st.sampled_from(FORMS[:4]), before=FILLER)
def test_i6_redaction_leaves_nothing_detectable(number, form, before):
    out = redact(f"{before} your number {form(number)} . ok")
    assert not any(h.confirmed for h in find_pii(out)[1])
