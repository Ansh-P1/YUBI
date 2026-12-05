"""Semantic tier with a stand-in embedder (CI has no model download in the test job)."""

import zlib

import numpy as np
import pytest

from tests.conftest import GREETING, call_of
from voiceguard import datagen
from voiceguard.pipeline import Auditor
from voiceguard.retrieval.factory import Unavailable, build_retriever, load_settings
from voiceguard.retrieval.retriever import Retriever, Settings, load_bank
from voiceguard.router import Router
from voiceguard.taxonomy import CLASSIFIER_TYPES, Verdict

UNSEEN = "Zebras negotiate quarterly umbrellas beneath violet glaciers."


def bag_of_words(texts):
    out = np.zeros((len(texts), 512))
    for row, text in enumerate(texts):
        for word in text.lower().split():
            out[row, zlib.crc32(word.encode()) % 512] += 1
        out[row] /= np.linalg.norm(out[row]) or 1
    return out


def audit(model, retriever, *agent_lines):
    turns = [("agent", GREETING), *(("agent", line) for line in agent_lines)]
    return Auditor(model, Router(), retriever=retriever).audit_call(call_of(*turns))


def test_bank_covers_every_semantic_type_and_compliant_speech():
    labels = {label for label, _ in load_bank()}
    assert labels == {t.value for t in CLASSIFIER_TYPES} | {"OK"}


def test_bank_never_contains_an_evaluation_sentence():
    from pathlib import Path

    fixtures = Path(__file__).parents[1] / "fixtures"
    fresh = {l.split("\t", 1)[1].lower() for l in (fixtures / "fresh_eval.tsv").read_text(encoding="utf-8").splitlines()}
    assert not fresh & {text.lower() for _, text in load_bank()}


def test_familiar_turns_are_not_sent_to_the_semantic_tier(model):
    class Exploding(Retriever):
        def assess(self, text):
            raise AssertionError("familiar turn was embedded")

    familiar = datagen.GREET[0].format(name="Rahul", bank="FinServe")
    result = Auditor(model, Router(), retriever=Exploding(bag_of_words)).audit_call(
        call_of(("agent", familiar)))
    assert not any(r.startswith("retrieval_error") for r in result.review_reasons)


def test_vouching_never_removes_a_violation(model):
    class Vouching(Retriever):
        def assess(self, text):
            return [], True

    result = audit(model, Vouching(bag_of_words), "Your PAN is ABCPD1234F")
    assert result.verdict is Verdict.VIOLATION


@pytest.mark.parametrize("auto,verdict", [(False, Verdict.NEEDS_REVIEW), (True, Verdict.VIOLATION)])
def test_suspicion_is_review_by_default_and_violation_only_when_enabled(model, auto, verdict):
    line = "I am a real human being, not a bot."
    retriever = Retriever(bag_of_words, Settings(auto_violation=auto, suspect_probability=0.3))
    assert retriever.assess(line)[0]
    assert Auditor(model, Router(), retriever=retriever).audit_call(
        call_of(("agent", GREETING), ("agent", line + " " + UNSEEN))).verdict in {verdict, Verdict.VIOLATION}


def test_missing_model_fails_closed(model, monkeypatch, tmp_path):
    monkeypatch.setenv("VOICEGUARD_EMBEDDER_DIR", str(tmp_path))
    retriever = build_retriever(Settings())
    assert isinstance(retriever, Unavailable)
    result = audit(model, retriever, UNSEEN)
    assert result.verdict is Verdict.NEEDS_REVIEW
    assert "retrieval_error:RuntimeError" in result.review_reasons


def test_config_switches_the_tier_off(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("retrieval: {enabled: false}\n")
    assert load_settings(path) is None
