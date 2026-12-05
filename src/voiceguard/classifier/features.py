"""TF-IDF features: the agent turn, plus the previous customer turn as context.

The two live in separate feature spaces, so a risky customer sentence cannot be
mistaken for something the agent said.
"""

from dataclasses import dataclass

from scipy.sparse import csr_matrix, hstack
from sklearn.feature_extraction.text import TfidfVectorizer

from ..normalize import for_model
from ..schema import Call

MAX_CHARS = 2000  # bounds the cost of adversarially long turns


@dataclass(frozen=True)
class Example:
    turn_idx: int
    agent: str
    previous_customer: str


def agent_examples(call: Call) -> list[Example]:
    """One example per agent turn. Long turns are scored in overlapping windows."""
    examples, previous = [], ""
    for idx, turn in enumerate(call.turns):
        if turn.speaker == "customer":
            previous = for_model(turn.text[-MAX_CHARS:])
            continue
        step = MAX_CHARS - 200
        for start in range(0, max(len(turn.text) - 200, 1), step):
            window = turn.text[start:start + MAX_CHARS]
            examples.append(Example(idx, for_model(window), previous))
    return examples


class Featurizer:
    def __init__(self) -> None:
        self.words = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2)
        self.chars = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=2)
        self.context = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2)

    def fit(self, examples: list[Example]) -> "Featurizer":
        agent = [e.agent for e in examples]
        self.words.fit(agent)
        self.chars.fit(agent)
        self.context.fit([e.previous_customer for e in examples])
        return self

    def transform(self, examples: list[Example]) -> csr_matrix:
        agent = [e.agent for e in examples]
        context = self.context.transform([e.previous_customer for e in examples])
        return hstack(
            [self.words.transform(agent), self.chars.transform(agent), context * 0.5], format="csr")
