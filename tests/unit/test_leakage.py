"""Detectors must not contain generator sentences (guards against lookup tables)."""

from pathlib import Path

from voiceguard import datagen, phrasebank

SRC = Path(datagen.__file__).parent
DETECTORS = [p for p in SRC.rglob("*.py") if p.name not in ("datagen.py", "phrasebank.py")]


def sentences():
    for _, templates in datagen.VIOLATIONS_ID.values():
        yield from templates
    for templates in datagen.VIOLATIONS_OOD.values():
        yield from templates
    for claims, _ in phrasebank.FRAMES.values():
        yield from claims
    yield from datagen.HARD_NEGATIVES


def test_no_detector_contains_a_generator_sentence():
    code = " ".join(p.read_text(encoding="utf-8").lower() for p in DETECTORS)
    leaked = [s for s in sentences() if len(s) > 20 and s.lower() in code]
    assert leaked == []


def test_ood_phrasings_never_appear_in_training_pool():
    train = {c.lower() for claims, _ in phrasebank.FRAMES.values() for c in claims}
    for templates in datagen.VIOLATIONS_OOD.values():
        for template in templates:
            assert not any(c in template.lower() for c in train)
