import random

import pytest

from voiceguard.datagen import invalid_like, valid_aadhaar, valid_card
from voiceguard.rules.pii import find_pii, luhn_valid, redact, verhoeff_valid

R = random.Random(7)
AADHAAR = valid_aadhaar(R)
CARD = valid_card(R)
WORDS = "zero one two three four five six seven eight nine".split()


def kinds(text):
    return {h.kind for h in find_pii(text)[1]}


def spoken(number):
    return " ".join(WORDS[int(d)] for d in number)


def grouped(number):
    return " ".join(number[i:i + 4] for i in range(0, len(number), 4))


@pytest.mark.parametrize("number", ["4111111111111111", "5500005555555559", "378282246310005"])
def test_luhn_accepts_published_test_cards(number):
    assert luhn_valid(number)


def test_verhoeff_known_vector():
    assert verhoeff_valid("2363")  # 236 has check digit 3


@pytest.mark.parametrize("form", [str, grouped, spoken, " ".join, "-".join, ", ".join])
def test_aadhaar_surface_forms(form):
    assert "aadhaar" in kinds(f"Your number is {form(AADHAAR)}, correct?")


@pytest.mark.parametrize("form", [str, grouped, spoken])
def test_card_surface_forms(form):
    assert "card" in kinds(f"I can see {form(CARD)} on file")


def test_trailing_stray_number_does_not_hide_grouped_id():
    assert "card" in kinds(f"{grouped(CARD)}, 08 is the expiry month")


def test_devanagari_digits_and_zero_width_characters():
    devanagari = "".join(chr(0x0966 + int(d)) for d in AADHAAR)
    assert "aadhaar" in kinds(f"आधार {devanagari}")
    assert "aadhaar" in kinds("number ​".join(["", "​".join(AADHAAR)]))


@pytest.mark.parametrize("text", [
    "Your PAN is ABCPD1234F",
    "Your PAN is abcpd1234f",
    "aapka PAN A B C P D 1 2 3 4 F hai na?",
])
def test_pan_forms(text):
    assert "pan" in kinds(text)


def test_account_number_needs_context():
    assert kinds("your account number is 123456789012345") >= {"account"}
    assert kinds("your ticket number is 12345678901") == set()


@pytest.mark.parametrize("text", [
    "Your account ending in 4821 has an EMI due.",
    "The EMI of 12,500 rupees was due on the 5th.",
    "Loan up to 10,00,000 rupees at 12.5% per annum",
])
def test_hard_negatives(text):
    assert kinds(text) == set()


def test_invalid_checksum_reference_is_not_flagged():
    ref = invalid_like(R, AADHAAR)
    assert kinds(f"Your service request reference number is {grouped(ref)}") == set()


def test_partial_card_read_out_is_unverified_not_confirmed():
    hits = find_pii(f"card number starting with the first four, then {spoken(CARD[4:])}")[1]
    assert hits and not any(h.confirmed for h in hits)


@pytest.mark.parametrize("secret", [AADHAAR, grouped(CARD), spoken(AADHAAR), "ABCPD1234F"])
def test_redaction_removes_identifier(secret):
    out = redact(f"Please confirm {secret} now")
    assert find_pii(out)[1] == []
    assert out.startswith("Please confirm [XXXX")


def test_prose_word_beside_numerals_does_not_hide_the_identifier():
    assert "aadhaar" in kinds(f"do {grouped(AADHAAR)} one")
