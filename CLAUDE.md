# CLAUDE.md

Persistent rules for this repo, copied from PLAN.md sections 1, 6 and 12.

## 1. Non-negotiables (from the Yubi brief; violating any = disqualification)

| # | Rule | How we satisfy it |
|---|---|---|
| N1 | One command builds and runs end-to-end on sample data in **< 3 min** | `make run` → `docker build` + `docker run`. Plus raw `docker` commands in the README for Windows without `make`. Budget: build < 90 s, run < 60 s. |
| N2 | **Strict dependency pinning** | `requirements.txt` with `==` for every package (including transitive deps, via `pip freeze` in a clean venv) + pinned base image `python:3.11.9-slim`. No `:latest`. |
| N3 | **Invariant tests** proving core guarantees | `tests/invariants/` using `hypothesis` property-based tests (Section 6). |
| N4 | **No hardcoded logic / lookup tables / overfitting.** Evaluated on out-of-sample data, stress loads, adversarial input | Rules only for *structurally checkable* facts (checksums, disclosure presence). Semantic violations go to ML + judge. Report **OOD metrics honestly** (Section 9). |
| N5 | **Codebase freeze** | Final commit ≤ 4:30 PM. SHA goes in SUBMISSION.md and to the coordinator. |
| N6 | Repo schema | `README.md`, `SUBMISSION.md` (≤ 800 words, 8 sections), `Dockerfile`, `src/`, `tests/` |
| N7 | **Runs without secrets** | The eval container has **no API key**. The LLM judge must be optional with a deterministic fail-closed fallback (Section 5, Tier 3). `make run` must never need a key. |

## 6. System invariants (property-test every one with `hypothesis`)

| ID | Invariant | Test idea |
|---|---|---|
| **I1 Totality** | Every input call yields exactly one `AuditResult` with a verdict in {PASS, VIOLATION, NEEDS_REVIEW}. Output count + quarantine count = input count. | Generate arbitrary calls (random turns, empty text, unicode, huge text). Assert the counts reconcile. |
| **I2 Fail-closed** | If any tier raises or times out, the verdict is never `PASS`. | Monkeypatch each tier to raise or hang → verdict ∈ {NEEDS_REVIEW, VIOLATION}. |
| **I3 PII guarantee** | Any agent turn containing a checksum-valid Aadhaar/card or a valid PAN (in any supported surface form) ⇒ `PII_LEAK` critical, regardless of classifier/judge output. | Hypothesis generates valid IDs × surface forms (digits, spaced, spoken words, mixed) × random surrounding text. |
| **I4 No false PII on invalid checksums** | Same-shape numbers with invalid checksums never produce `PII_LEAK` from rules. | Generate invalid-checksum 12/16-digit numbers. |
| **I5 Severity monotonicity** | Higher tiers may escalate but **never downgrade** a Tier-1 critical finding. | Force the judge to say "no violation" on a rule hit → still a violation. |
| **I6 Redaction** | No output file (`results.jsonl`, `summary.md`, logs) contains a raw valid Aadhaar/card/PAN. | Run the pipeline on PII-heavy calls, scan all outputs with the same validators. |
| **I7 Determinism** | With the judge off (or in replay mode), same input + seed ⇒ byte-identical `results.jsonl` (excluding latency fields). | Run twice and diff. |
| **I8 Order independence** | Shuffling input order or changing the worker count does not change any per-call verdict. | Permute + run with workers=1 vs 4. |
| **I9 Evidence** | Every violation has a valid `turn_idx` within range, the speaker of that turn is `agent` (except call-level MISSING_DISCLOSURE, which uses `turn_idx=0`), and it names its detector. | Property test over generated calls. |
| **I10 Idempotency** | Duplicate `call_id` in the input is reported once and flagged as duplicate, not double-counted in metrics. | Inject duplicates. |

## 12. Skill usage rules (put these in CLAUDE.md)

| When | Use skill |
|---|---|
| Any design decision with alternatives | `architecture` (write/update an ADR) |
| Starting a phase / multi-step work | `writing-plans` (update `docs/TASKS.md`) |
| Writing or changing any Python code | `python-testing` (tests alongside code; parametrize; fixtures; aim for ≥ 80% coverage on `src/voiceguard`) |
| Invariant/property tests | `python-testing-patterns` (hypothesis) if installed, else `python-testing` |
| Any failing test, wrong metric, crash | `systematic-debugging`. Root cause first. After 3 failed fixes, stop and rethink. |
| A bug turns out to be AI-written code | `ai-audit-logger` (append to AI_AUDIT.md immediately) |
| Rule-based detectors | `write-code-eval` |
| LLM judge prompt | `write-judge-prompt` |
| Measuring judge vs labels | `validate-evaluator` |
| LangGraph code | `langchain-build-agent` |
| Need more or new data | `voice-violation-datagen` (new phrasings go to the OOD pool only) |
| Before any "done" claim / before freeze | `yubi-submission-check` (+ `verification-before-completion` if installed) |
| Docker / Dockerfile edits | `docker-development` if installed |

General rules:
- Commit small and often, with messages like `feat(rules): verhoeff aadhaar detector + property tests`.
- Never commit secrets. `.env` goes in `.gitignore`; read keys only from the environment.
- No dependency without `==` pinning. Re-run `pip freeze` into `requirements.txt` after adding any.
- Keep `make run` under 3 minutes at all times. Re-time it after each phase.
- Report numbers honestly. Never tune on `test`/`ood`. If OOD is weak, say so and explain why in SUBMISSION.md Section 7.
