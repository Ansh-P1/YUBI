"""Semantic tier: compare each agent sentence with labelled policy examples.

Two signals over multilingual embeddings: the nearest labelled example, and a
logistic regression fitted on the same bank. A suspicion needs both to agree.
Neither alone is precise enough (see calibrate.py), so by default this tier only
sends turns to review or vouches for unfamiliar ones. It never removes a violation.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

from ..normalize import clean

BANK_PATH = Path(__file__).with_name("bank.tsv")
SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")
MAX_SENTENCES = 40
MAX_SENTENCE_CHARS = 400
OK = "OK"


@dataclass(frozen=True)
class Settings:
    """Values chosen by leave-one-out on the bank only (python -m voiceguard.retrieval.calibrate)."""

    suspect_probability: float = 0.50
    vouch_probability: float = 0.60
    vouch_margin: float = 0.10
    auto_violation: bool = False  # agreement is about 70% precise: too low to accuse by default


@dataclass(frozen=True)
class Suspicion:
    vtype: str
    probability: float
    similarity: float
    example: str


def load_bank(path: Path = BANK_PATH) -> list[tuple[str, str]]:
    rows = [line.split("\t", 1) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [(label, text) for label, text in rows]


def sentences(text: str) -> tuple[list[str], bool]:
    """Sentences to embed, and whether they cover the whole turn."""
    parts = [p.strip() for p in SENTENCE_END.split(clean(text)) if p.strip()]
    complete = len(parts) <= MAX_SENTENCES and all(len(p) <= MAX_SENTENCE_CHARS for p in parts)
    pieces = [p[i:i + MAX_SENTENCE_CHARS] for p in parts for i in range(0, len(p), MAX_SENTENCE_CHARS)]
    return pieces[:MAX_SENTENCES], complete


def fit_head(vectors: np.ndarray, labels: np.ndarray) -> LogisticRegression:
    return LogisticRegression(C=10, class_weight="balanced", max_iter=3000).fit(vectors, labels)


class Retriever:
    def __init__(self, embed, settings: Settings = Settings(), bank=None) -> None:
        self.embed = embed
        self.settings = settings
        self.bank = bank or load_bank()
        self.vectors = embed([text for _, text in self.bank])
        self.labels = np.array([label for label, _ in self.bank])
        self.head = fit_head(self.vectors, self.labels)

    def examples_for(self, text: str, vtype: str, k: int = 3) -> list[tuple[str, str]]:
        """The k closest violating and compliant examples, given to the LLM judge (RAG)."""
        similarity = self.vectors @ self.embed([clean(text)[:MAX_SENTENCE_CHARS]])[0]
        out = []
        for label in (vtype, OK):
            index = np.flatnonzero(self.labels == label)
            top = index[np.argsort(-similarity[index])][:k]
            out += [self.bank[i] for i in top]
        return out

    def assess(self, text: str) -> tuple[list[Suspicion], bool]:
        """(suspected violations, whether the whole turn is vouched for as compliant)."""
        pieces, complete = sentences(text)
        if not pieces:
            return [], False
        vectors = self.embed(pieces)
        probabilities = self.head.predict_proba(vectors)
        classes = list(self.head.classes_)
        compliant = self.labels == OK
        found: dict[str, Suspicion] = {}
        vouched = complete
        for similarity, row in zip(vectors @ self.vectors.T, probabilities):
            top = classes[int(np.argmax(row))]
            nearest = int(np.argmax(similarity))
            p_top, p_ok = float(row.max()), float(row[classes.index(OK)])
            if top != OK and self.labels[nearest] == top and p_top >= self.settings.suspect_probability:
                if top not in found or p_top > found[top].probability:
                    found[top] = Suspicion(top, p_top, float(similarity[nearest]), self.bank[nearest][1])
            margin = similarity[compliant].max() - similarity[~compliant].max()
            if p_ok < self.settings.vouch_probability or margin < self.settings.vouch_margin:
                vouched = False
        return list(found.values()), vouched and not found
