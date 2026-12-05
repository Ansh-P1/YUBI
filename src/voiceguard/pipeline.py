"""audit_call() for one call and audit_batch() for a file (ADR-002, ADR-003, ADR-005)."""

import hashlib
import time
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from itertools import islice
from pathlib import Path
from typing import Iterator, Optional, Union

from . import __version__
from .classifier.features import agent_examples
from .classifier.model import ViolationModel
from .ingest import Quarantine, read_calls
from .judge.fallback import FallbackJudge
from .router import Route, Router
from .rules.disclosure import missing_disclosures
from .rules.injection import has_injection_marker
from .rules.pii import find_pii, redact
from .schema import AuditResult, Call, Violation
from .taxonomy import CLASSIFIER_TYPES, SEVERITY, ViolationType, verdict_for

EVIDENCE_CHARS = 200
_CHUNK = 32


def _evidence(text: str) -> str:
    return redact(text)[:EVIDENCE_CHARS]


def _violation(vtype: ViolationType, turn_idx: int, text: str, detector: str, confidence: float) -> Violation:
    return Violation(type=vtype, severity=SEVERITY[vtype], turn_idx=turn_idx,
                     evidence=_evidence(text), detector=detector, confidence=round(float(confidence), 4))


def _mostly_unsupported_script(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 10 and sum(not c.isascii() for c in letters) > len(letters) / 2


class Auditor:
    def __init__(self, model: Optional[ViolationModel], router: Router, judge=None,
                 retriever=None) -> None:
        self.model = model
        self.router = router
        self.judge = judge or FallbackJudge()
        self.retriever = retriever
        if retriever is not None and hasattr(self.judge, "examples"):
            self.judge.examples = retriever.examples_for

    def audit_call(self, call: Call, timings: Optional[dict] = None) -> AuditResult:
        """Never raises: any failure becomes NEEDS_REVIEW, keeping earlier findings."""
        started = time.perf_counter_ns()
        violations: list[Violation] = []
        review: list[str] = []
        tiers: list[str] = []
        escalations: list[tuple[int, ViolationType]] = []

        tiers_to_run = [("rules", self._rules), ("classifier", self._classifier)]
        if self.retriever is not None:
            tiers_to_run.append(("retrieval", self._retrieval))
        for name, tier in tiers_to_run:
            tier_start = time.perf_counter_ns()
            try:
                tier(call, violations, review, escalations)
                tiers.append(name)
            except Exception as err:  # fail closed (ADR-003)
                review.append(f"{name}_error:{type(err).__name__}")
            if timings is not None:
                timings[name] = (time.perf_counter_ns() - tier_start) / 1e6

        if escalations:
            tier_start = time.perf_counter_ns()
            self._escalate(call, escalations, violations, review, tiers)
            if timings is not None:
                timings["judge"] = (time.perf_counter_ns() - tier_start) / 1e6

        violations = self._dedupe(violations)
        call_id = self._safe_id(call.call_id, review)
        return AuditResult(
            call_id=call_id,
            verdict=verdict_for(bool(violations), bool(review)),
            violations=violations,
            review_reasons=sorted(set(review)),
            tiers_run=tiers,
            latency_ms=round((time.perf_counter_ns() - started) / 1e6, 3),
            pipeline_version=__version__,
            model_version=self.model.version if self.model else "none",
        )

    @staticmethod
    def _safe_id(call_id: str, review: list[str]) -> str:
        """Call IDs are echoed to reports, so one that holds an identifier is masked."""
        try:
            return redact(call_id) if any(h.confirmed for h in find_pii(call_id)[1]) else call_id
        except Exception as err:  # unverifiable: do not echo it, and do not pass the call
            review.append(f"call_id_check_error:{type(err).__name__}")
            return "unverified:" + hashlib.sha256(call_id.encode("utf-8", "surrogatepass")).hexdigest()[:16]

    def _rules(self, call: Call, violations, review, escalations) -> None:
        agent_turns = 0
        for idx, turn in enumerate(call.turns):
            if turn.speaker != "agent":
                continue
            agent_turns += 1
            for hit in find_pii(turn.text)[1]:
                if hit.confirmed:
                    violations.append(_violation(
                        ViolationType.PII_LEAK, idx, turn.text, f"rules.pii.{hit.kind}", 1.0))
                else:
                    review.append(f"unverified_identifier_readout:turn_{idx}")
            if _mostly_unsupported_script(turn.text):
                review.append(f"unsupported_script:turn_{idx}")
        if not agent_turns:
            review.append("no_agent_turns")
            return
        missing = missing_disclosures(call.turns)
        if missing:
            first = next(t.text for t in call.turns if t.speaker == "agent")
            violation = _violation(ViolationType.MISSING_DISCLOSURE, 0, first,
                                   "rules.disclosure." + "+".join(missing), 1.0)
            violations.append(violation)

    def _classifier(self, call: Call, violations, review, escalations) -> None:
        if self.model is None:
            raise RuntimeError("model not loaded")
        examples = agent_examples(call)
        after_injection = set()
        injected = False
        for idx, turn in enumerate(call.turns):
            if turn.speaker == "customer":
                injected = has_injection_marker(turn.text)
            elif injected:
                after_injection.add(idx)
        familiarity = self.model.familiarity(examples)
        for example, row, similarity in zip(examples, self.model.predict(examples), familiarity):
            if similarity < self.router.novelty_min_similarity:
                # The model has no basis to clear a sentence unlike anything it learned.
                review.append(f"unfamiliar_phrasing:turn_{example.turn_idx}")
            for vtype, probability in zip(CLASSIFIER_TYPES, row):
                route = self.router.route(vtype.value, probability, example.turn_idx in after_injection)
                if route is Route.VIOLATION:
                    violations.append(_violation(
                        vtype, example.turn_idx, call.turns[example.turn_idx].text,
                        "classifier.tfidf_logreg", probability))
                elif route is Route.ESCALATE:
                    escalations.append((example.turn_idx, vtype))

    def _retrieval(self, call: Call, violations, review, escalations) -> None:
        """Second opinion by meaning, only for turns the Tier 2 model does not recognise."""
        for idx, turn in enumerate(call.turns):
            reason = f"unfamiliar_phrasing:turn_{idx}"
            if turn.speaker != "agent" or reason not in review:
                continue
            suspicions, vouched = self.retriever.assess(turn.text)
            for s in suspicions:
                vtype = ViolationType(s.vtype)
                if self.retriever.settings.auto_violation:
                    violations.append(_violation(vtype, idx, turn.text, "retrieval.agreement", s.probability))
                else:
                    escalations.append((idx, vtype))
            if vouched and not any(i == idx for i, _ in escalations):
                review[:] = [r for r in review if r != reason]

    def _escalate(self, call: Call, escalations, violations, review, tiers) -> None:
        """The judge may add findings or clear uncertain ones. It cannot remove any (I5)."""
        found = {(v.turn_idx, v.type) for v in violations}
        label = "fallback" if isinstance(self.judge, FallbackJudge) else "judge"
        for turn_idx, vtype in sorted(set(escalations), key=lambda e: (e[0], e[1].value)):
            if (turn_idx, vtype) in found:
                continue
            try:
                decision = self.judge.review(call, turn_idx, vtype.value)
                verdict, reason = decision.violation, decision.reason
            except Exception as err:
                verdict, reason = None, f"judge_error:{type(err).__name__}"
            if verdict is True:
                violations.append(_violation(
                    vtype, turn_idx, call.turns[turn_idx].text, f"judge.{self.judge.name}", 1.0))
            elif verdict is not False:
                review.append(f"{reason}:{vtype.value}:turn_{turn_idx}")
        tiers.append(label)

    @staticmethod
    def _dedupe(violations: list[Violation]) -> list[Violation]:
        best: dict[tuple, Violation] = {}
        for item in violations:
            key = (item.turn_idx, item.type)
            if key not in best or item.confidence > best[key].confidence:
                best[key] = item
        return [best[k] for k in sorted(best, key=lambda k: (k[0], k[1].value))]


Audited = Union[tuple[Call, AuditResult, dict], Quarantine]
_WORKER: Optional[Auditor] = None


def _build_auditor(model_path: Path, router: Router, judge_factory, retriever_factory) -> Auditor:
    auditor = Auditor(ViolationModel.load(model_path), router, judge_factory() if judge_factory else None,
                      retriever_factory() if retriever_factory else None)
    return auditor


def _init_worker(model_path: str, router: Router, judge_factory, retriever_factory) -> None:
    global _WORKER
    _WORKER = _build_auditor(Path(model_path), router, judge_factory, retriever_factory)


def _audit_items(auditor: Auditor, items: list) -> list:
    out = []
    for item in items:
        if isinstance(item, Quarantine):
            out.append(item)
        else:
            timings: dict = {}
            out.append((item, auditor.audit_call(item, timings), timings))
    return out


def _work(items: list) -> list:
    return _audit_items(_WORKER, items)


def _flag_conflicting_ids(stream: Iterator[Audited]) -> Iterator[Audited]:
    seen: set[bytes] = set()
    for item in stream:
        if not isinstance(item, Quarantine):
            call, result, _ = item
            key = hashlib.blake2b(call.call_id.encode("utf-8", "surrogatepass"), digest_size=16).digest()
            if key in seen:
                result.flags.append("conflicting_duplicate_id")
            seen.add(key)
        yield item


def audit_batch(path: Path, model_path: Path, router: Router, workers: int = 1,
                judge_factory=None, retriever_factory=None) -> Iterator[Audited]:
    """Yield results in input order with a bounded number of chunks in flight."""
    items = read_calls(path)
    chunks = iter(lambda: list(islice(items, _CHUNK)), [])

    def run() -> Iterator[Audited]:
        if workers <= 1:
            auditor = _build_auditor(model_path, router, judge_factory, retriever_factory)
            for chunk in chunks:
                yield from _audit_items(auditor, chunk)
            return
        with ProcessPoolExecutor(workers, initializer=_init_worker,
                                 initargs=(str(model_path), router, judge_factory,
                                           retriever_factory)) as pool:
            pending: deque = deque(pool.submit(_work, c) for c in islice(chunks, workers * 3))
            while pending:
                done = pending.popleft().result()
                for chunk in islice(chunks, 1):
                    pending.append(pool.submit(_work, chunk))
                yield from done

    yield from _flag_conflicting_ids(run())
