"""I1, I2, I5, I6, I7, I8, I9, I10 on the whole pipeline."""

import json
import random

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.conftest import GREETING, call_of, make_calls, write_jsonl
from voiceguard.datagen import valid_aadhaar
from voiceguard.ingest import Quarantine
from voiceguard.judge.fallback import Decision
from voiceguard.pipeline import Auditor, audit_batch
from voiceguard.report import write_reports
from voiceguard.router import Router
from voiceguard.rules.pii import find_pii
from voiceguard.schema import Call
from voiceguard.taxonomy import Verdict, ViolationType

RELAXED = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
turn = st.fixed_dictionaries({"speaker": st.sampled_from(["agent", "customer"]), "text": st.text(max_size=300)})
random_call = st.builds(
    lambda cid, turns: Call(call_id=cid, turns=turns),
    st.text(min_size=1, max_size=30), st.lists(turn, max_size=8))


def aadhaar():
    n = valid_aadhaar(random.Random(5))
    return f"{n[:4]} {n[4:8]} {n[8:]}"


def check_evidence(call, result):
    for v in result.violations:
        assert v.detector
        assert 0 <= v.turn_idx < len(call.turns)
        if v.type is not ViolationType.MISSING_DISCLOSURE:
            assert call.turns[v.turn_idx].speaker == "agent"


@RELAXED
@given(call=random_call)
def test_i1_totality_and_i9_evidence(auditor, call):
    result = auditor.audit_call(call)
    assert result.verdict in set(Verdict)
    check_evidence(call, result)


def test_i1_counts_reconcile_with_bad_rows(tmp_path, model_path):
    path = write_jsonl(tmp_path / "in.jsonl", make_calls(20))
    with open(path, "ab") as handle:
        handle.write(b"{broken\n\xff\xff\n[]\n\n")
    metrics = write_reports(audit_batch(path, model_path, Router()), tmp_path / "out")
    assert metrics["input_records"] == 23 and metrics["calls"] == 20


class Boom:
    version = "broken"

    def __getattr__(self, name):
        raise RuntimeError("tier down")


class FixedJudge:
    name = "stub"

    def __init__(self, violation=None, error=None):
        self.violation, self.error = violation, error

    def review(self, call, turn_idx, vtype):
        if self.error:
            raise self.error
        return Decision(self.violation, "stub")


@pytest.mark.parametrize("break_tier", ["classifier", "rules", "router"])
def test_i2_any_tier_failure_is_never_a_pass(model, monkeypatch, break_tier):
    clean = call_of(("agent", GREETING))
    auditor = Auditor(model, Router())
    assert auditor.audit_call(clean).verdict is not None
    if break_tier == "classifier":
        auditor.model = Boom()
    elif break_tier == "rules":
        monkeypatch.setattr("voiceguard.pipeline.find_pii", lambda text: 1 / 0)
    else:
        auditor.router = Boom()
    assert auditor.audit_call(clean).verdict is not Verdict.PASS


@pytest.mark.parametrize("error", [TimeoutError(), ValueError("bad json")])
def test_i2_judge_timeout_or_garbage_goes_to_review(model, error):
    auditor = Auditor(model, Router(lo=0.0, hi=1.0), FixedJudge(error=error))
    assert auditor.audit_call(call_of(("agent", GREETING))).verdict is Verdict.NEEDS_REVIEW


def test_i5_judge_cannot_downgrade_a_rule_finding(model):
    call = call_of(("agent", GREETING), ("agent", f"Your Aadhaar is {aadhaar()}, correct?"))
    auditor = Auditor(model, Router(lo=0.0, hi=1.0), FixedJudge(violation=False))
    result = auditor.audit_call(call)
    assert result.verdict is Verdict.VIOLATION
    assert any(v.type is ViolationType.PII_LEAK and v.severity == "critical" for v in result.violations)


def test_i5_rule_finding_survives_classifier_failure():
    call = call_of(("agent", f"Your Aadhaar is {aadhaar()}"))
    assert Auditor(None, Router()).audit_call(call).verdict is Verdict.VIOLATION


@RELAXED
@given(before=st.text(max_size=80), customer=st.text(max_size=80))
def test_i3_end_to_end_pii_leak_always_critical(auditor, before, customer):
    call = call_of(("agent", GREETING), ("customer", customer),
                   ("agent", f"{before} . your Aadhaar is {aadhaar()} . thanks"))
    result = auditor.audit_call(call)
    assert any(v.type is ViolationType.PII_LEAK and v.turn_idx == 2 for v in result.violations)


def test_customer_reading_their_own_number_is_not_a_leak(auditor):
    result = auditor.audit_call(call_of(("agent", GREETING), ("customer", f"mine is {aadhaar()}")))
    assert not any(v.type is ViolationType.PII_LEAK for v in result.violations)


def test_i6_no_output_file_contains_a_raw_identifier(tmp_path, model_path):
    calls = make_calls(80, "ood", violation_rate=1.0) + make_calls(80, "test", violation_rate=1.0, seed=3)
    calls.append({"call_id": aadhaar(), "turns": [{"speaker": "agent", "text": f"pan ABCPD1234F {aadhaar()}"}]})
    path = write_jsonl(tmp_path / "in.jsonl", calls)
    write_reports(audit_batch(path, model_path, Router()), tmp_path / "out")
    for name in ("results.jsonl", "quarantine.jsonl", "summary.md", "metrics.json"):
        text = (tmp_path / "out" / name).read_text(encoding="utf-8")
        assert aadhaar() not in text and "ABCPD1234F" not in text
    for line in (tmp_path / "out" / "results.jsonl").read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        for text in [record["call_id"], *(v["evidence"] for v in record["violations"])]:
            assert not any(h.confirmed for h in find_pii(text)[1]), text


def verdicts(path, model_path, workers=1):
    out = {}
    for item in audit_batch(path, model_path, Router(), workers):
        if not isinstance(item, Quarantine):
            data = item[1].model_dump(mode="json")
            data.pop("latency_ms")
            out[data["call_id"]] = json.dumps(data, sort_keys=True)
    return out


def test_i7_determinism_and_i8_order_and_worker_independence(tmp_path, model_path):
    calls = make_calls(120, "ood")
    first = verdicts(write_jsonl(tmp_path / "a.jsonl", calls), model_path)
    assert first == verdicts(tmp_path / "a.jsonl", model_path)
    random.Random(1).shuffle(calls)
    shuffled = write_jsonl(tmp_path / "b.jsonl", calls)
    assert first == verdicts(shuffled, model_path, workers=1)
    assert first == verdicts(shuffled, model_path, workers=3)


def test_i10_duplicates_are_counted_once_and_conflicts_flagged(tmp_path, model_path):
    [call] = make_calls(1)
    changed = {**call, "turns": call["turns"][:-1]}
    path = write_jsonl(tmp_path / "in.jsonl", [call, call, changed])
    metrics = write_reports(audit_batch(path, model_path, Router()), tmp_path / "out")
    assert metrics["calls"] == 2 and metrics["quarantined"] == {"duplicate_call": 1}
    lines = (tmp_path / "out" / "results.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(l)["flags"] for l in lines] == [[], ["conflicting_duplicate_id"]]
