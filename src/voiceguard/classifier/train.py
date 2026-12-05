"""Train the Tier 2 model from a labelled JSONL file (train split only)."""

from pathlib import Path

from ..ingest import Quarantine, read_calls
from .features import agent_examples
from .model import ViolationModel


def load_examples(path: Path):
    examples, labels = [], []
    for call in read_calls(path):
        if isinstance(call, Quarantine):
            continue
        by_turn: dict[int, set[str]] = {}
        for label in call.labels or []:
            by_turn.setdefault(label.turn_idx, set()).add(label.type)
        for example in agent_examples(call):
            examples.append(example)
            labels.append(by_turn.get(example.turn_idx, set()))
    return examples, labels


def train(train_path: Path, out_path: Path, seed: int = 42) -> ViolationModel:
    examples, labels = load_examples(train_path)
    model = ViolationModel(seed).fit(examples, labels)
    model.save(out_path)
    return ViolationModel.load(out_path)
