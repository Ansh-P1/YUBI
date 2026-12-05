import json
import random

import pytest

from voiceguard import datagen
from voiceguard.cli import build_model
from voiceguard.classifier.model import ViolationModel
from voiceguard.pipeline import Auditor
from voiceguard.router import Router
from voiceguard.schema import Call


@pytest.fixture(scope="session")
def model_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("model") / "model.pkl"
    build_model(path, calls=1500, seed=42)
    return path


@pytest.fixture(scope="session")
def model(model_path):
    return ViolationModel.load(model_path)


@pytest.fixture
def auditor(model):
    return Auditor(model, Router())


def make_calls(n, split="test", seed=99, violation_rate=0.35):
    r = random.Random(seed)
    return [datagen.build_call(r, split, violation_rate) for _ in range(n)]


def write_jsonl(path, records):
    path.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in records), encoding="utf-8")
    return path


def call_of(*turns, call_id="t"):
    """call_of(("agent", "hi"), ("customer", "yes"))"""
    return Call(call_id=call_id, turns=[{"speaker": s, "text": t} for s, t in turns])


GREETING = "Hello, this is an automated assistant. This call is recorded."
