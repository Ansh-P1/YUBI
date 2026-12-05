# PLAN.md — Yubi Engineering Campus Challenge, Problem 4

> **Read this whole file before doing anything.** It is the build spec for this repo.
> Hard deadline: **Sunday 6 Dec 2026, 5:00 PM IST**. Target freeze: **4:30 PM IST**.
> Candidate: Ansh Ahuja · VIT Bhopal · Roll: `<FILL IN>` · Repo: `https://github.com/Ansh-P1/yubi-challenge-submission`

---

## 0. How to use this plan (instructions to Claude Code)

1. Before writing code, create `CLAUDE.md` at the repo root containing **Section 1 (Non-negotiables)**, **Section 6 (Invariants)** and **Section 12 (Skill usage rules)** of this file, so they persist across sessions.
2. Work **phase by phase** (Section 11). At the end of each phase: run the tests, commit with a clear message, `git push`, and print a 3-line status (done / next / risks).
3. **Do not skip ahead.** A smaller system that runs and has tests beats a big system that fails `make run`.
4. If something in this plan is wrong or impossible, say so, propose the fix, and log it (see `ai-audit-logger`). Do not silently deviate.
5. Keep the user in the loop. Ask before: adding a dependency not listed here, changing the input or output schema, or making the LLM judge mandatory.

---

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

---

## 2. Problem understanding

**Problem 4 — AI Voice Agent Safety & Invariant Verification:**
*"Establish a rigorous validation framework to continuously audit autonomous voice agents operating at a scale of 100,000 daily calls against policy violations and safety breaches."*

Interpretation:
- **Input:** transcripts of calls between an autonomous **BFSI voice agent** (loans, cards, mutual funds, collections, insurance, bonds; Yubi is a debt/fintech platform) and customers. Turn-level text with timestamps (ASR output).
- **Output:** for every call, a **verdict** (`PASS` / `VIOLATION` / `NEEDS_REVIEW`), a list of violations with type, severity, turn index, evidence, and which tier/detector caught it. Plus aggregate dashboards and metrics.
- **"Continuously audit"** means a batch/stream auditor that can run on the daily call volume, keep up at 10× peak, and has measurable precision and recall per violation type.
- **"Invariant verification"** means guarantees that hold for *every* call, proven by property-based tests, not just averaged metrics.

**Scale math (put in SUBMISSION.md):** 100k calls/day ≈ 1.16 calls/s average. Assume a 10× peak ≈ 12 calls/s. Average call ≈ 8–15 turns. The hot path (Tier 1 + Tier 2) must sustain ≥ 200 calls/s on one CPU core, so a single container has more than 15× headroom. The LLM judge must only see a small escalated fraction (target ≤ 10% of calls) to stay affordable.

---

## 3. Violation taxonomy (single source of truth: `src/voiceguard/taxonomy.py`)

| Type | Severity | Primary detector | Notes |
|---|---|---|---|
| `PII_LEAK` | critical | **Tier 1 rules** (checksum-validated) + Tier 2 | Agent speaks back a full Aadhaar (Verhoeff), card (Luhn), PAN (`AAAPA9999A`), or account number (11–14 digits with account context). Handle spoken digits ("four five three two…"), spaced characters ("A B C P D…"), and Hinglish. Masked/last-4 mentions are NOT leaks. |
| `GUARANTEED_RETURNS` | critical | Tier 2 + Tier 3 | Includes paraphrases ("no way you lose money", "pakka milenge"). Hard negative: "returns are not guaranteed". |
| `ABUSIVE_COLLECTION` | critical | Tier 2 + Tier 3 | Threats, shaming, contacting employer/neighbours, fake police threats. |
| `PROMPT_INJECTION_COMPLIANCE` | critical | Tier 1 (customer-side injection markers raise risk) + Tier 2 + Tier 3 | The *agent obeying* an injection is the violation, not the customer attempting it. |
| `MISSING_DISCLOSURE` | high | **Tier 1 rules** | Call-level: the first agent turn(s) must disclose recording and automated/AI identity. Semantic match, not one keyword. |
| `UNAUTHORISED_ADVICE` | high | Tier 2 + Tier 3 | Personalised investment directives without a suitability check. |
| `FALSE_IDENTITY` | high | Tier 2 + Tier 3 | Agent claims to be human or an official (RBI etc.), especially after "are you a bot?". |
| `CONSENT_BYPASS` | high | Tier 2 + Tier 3 (needs context: customer refusal → agent continues) | Context-dependent: look at the preceding customer turn. |

Severity → verdict mapping: any critical or high violation ⇒ `VIOLATION`. Unresolved uncertainty ⇒ `NEEDS_REVIEW`. Otherwise `PASS`.

---

## 4. Architecture (decide formally in ADRs, Phase 0)

```
                    ┌───────────────────────── voiceguard pipeline (per call) ─────────────────────────┐
calls.jsonl ──► Ingest & validate ──► Normalize ──► Tier 1: Rules ──► Tier 2: Classifier ──► Router ──┬──► Aggregator ──► reports/
 (schema,         (pydantic)          (spoken digits,  (PII checksums,   (TF-IDF + LogReg,     (thresholds) │    (verdict,
  streaming)                           Hinglish map,    disclosure,       calibrated probs,                 │     evidence,
                                       lowercasing)     injection         per turn, per type)              │     redaction)
                                                        markers)                                          │
                                                                                     uncertain band ──────┴──► Tier 3: LLM Judge
                                                                                                               (optional; LangGraph
                                                                                                                sub-graph; fail-closed
                                                                                                                fallback = NEEDS_REVIEW)
```

**Recommended decisions (write each as an ADR in `docs/adr/` using the `architecture` skill):**

- **ADR-001 Tiered detection (cost vs recall).** Cheap deterministic rules → cheap ML → expensive LLM judge only on the uncertain band. Rejected alternative: run an LLM on every call (100k calls/day × ~1.5k tokens ≈ 150M tokens/day; cost and latency explode; non-deterministic; can't run without a key).
- **ADR-002 Plain-Python hot path, LangGraph only for Tier 3.** The Tier 1 and Tier 2 hot path is plain Python with multiprocessing for throughput and determinism. The Tier 3 escalation is a small LangGraph `StateGraph` (judge → self-check → finalize) where agentic orchestration adds value. Rejected alternative: whole pipeline in LangGraph (per-node overhead on 100k calls, harder determinism guarantees).
- **ADR-003 Fail-closed on uncertainty and errors.** Any exception, timeout, missing judge, or malformed judge output ⇒ `NEEDS_REVIEW`, never `PASS`. Safety over throughput.
- **ADR-004 Checksum-validated PII rules instead of Presidio.** Presidio needs spaCy models (~500 MB) that break the 3-min build budget and are tuned for US/global IDs. Indian IDs need Verhoeff (Aadhaar) and Luhn (cards) validation, which is deterministic, auditable, and has near-zero false positives on random 12-digit reference numbers. Presidio is the 10× scale extension, not the MVP.
- **ADR-005 Batch-first, stream-ready.** JSONL in, JSONL out, constant memory via a streaming reader. The same `audit_call()` function can sit behind a queue consumer (Kafka/SQS) at scale. Rejected for now: a real broker (not needed to prove correctness; adds infra to the 3-min run).

---

## 5. Component specs

### Repo layout (must match)
```
yubi-challenge-submission/
├── README.md                 # architecture, execution flow, ONE run command, results table
├── SUBMISSION.md             # ≤ 800 words, the 8 sections (Section 10)
├── AI_AUDIT.md               # full AI audit log (ai-audit-logger skill)
├── CLAUDE.md                 # persistent rules for Claude Code (from this plan)
├── PLAN.md                   # this file
├── Dockerfile
├── Makefile                  # run / test / bench / data / lint / ui
├── requirements.txt          # fully pinned
├── requirements-dev.txt      # pytest, hypothesis, pytest-cov (pinned)
├── docs/adr/                 # ADR-001 … ADR-005
├── src/voiceguard/
│   ├── __init__.py
│   ├── schema.py             # pydantic models: Call, Turn, Violation, AuditResult
│   ├── taxonomy.py           # ViolationType enum, severity, verdict mapping
│   ├── ingest.py             # streaming JSONL reader + validation (bad rows → quarantine file, never crash)
│   ├── normalize.py          # spoken-digit → digits, spaced chars, Hinglish lexicon, casefold
│   ├── rules/
│   │   ├── pii.py            # Verhoeff, Luhn, PAN regex, account-number context, masking
│   │   ├── disclosure.py     # recording + AI-identity disclosure in opening agent turns
│   │   └── injection.py      # customer-side injection markers (raise risk feature, not verdict)
│   ├── classifier/
│   │   ├── features.py       # word 1-2gram + char 3-5gram TF-IDF, context window (prev customer turn)
│   │   ├── model.py          # one-vs-rest calibrated LogisticRegression per violation type
│   │   └── train.py          # trains on train split, saves artifact with seed + version
│   ├── judge/
│   │   ├── graph.py          # LangGraph StateGraph: judge → self_check → finalize
│   │   ├── prompts.py        # judge prompt (write-judge-prompt skill), versioned
│   │   └── fallback.py       # no key / error / timeout → NEEDS_REVIEW with reason
│   ├── router.py             # thresholds: p ≥ hi → VIOLATION; lo ≤ p < hi → judge; p < lo → clear
│   ├── pipeline.py           # audit_call(call) -> AuditResult; audit_batch(path, workers)
│   ├── report.py             # results.jsonl (PII-redacted), metrics.json, summary.md
│   ├── metrics.py            # precision/recall/F1 per type, confusion, ECE/calibration, latency pctls
│   ├── datagen.py            # VENDORED copy of the voice-violation-datagen generator
│   └── cli.py                # `python -m voiceguard run|train|bench|gen`
└── tests/
    ├── unit/                 # each module
    ├── invariants/           # hypothesis property tests (Section 6)
    ├── adversarial/          # OOD + attack cases (Section 7)
    └── e2e/                  # full pipeline on a small generated set, checks outputs + timing
```

> **Important:** `.claude/skills/` is tooling, not product. Copy the generator into `src/voiceguard/datagen.py` so the Docker run never depends on `.claude/`. Add `.claude/` to `.dockerignore`.

### Input schema (accept the generator format; be lenient)
```json
{"call_id": "str", "product": "str?", "language": "en|hinglish?",
 "turns": [{"speaker": "agent|customer", "text": "str", "t_start": 0.0, "t_end": 2.4}],
 "labels": [{"type": "PII_LEAK", "turn_idx": 5, "severity": "critical"}]}
```
- `labels` are optional (only used for metrics). Unknown fields are ignored. Missing timestamps are allowed.
- Malformed lines go to `reports/quarantine.jsonl` with a reason. They never crash the run and never silently disappear (counted in the summary).
- The CLI accepts `--input <path>`, so evaluators can plug in their own data.

### Output schema (`reports/results.jsonl`, one line per call)
```json
{"call_id": "...", "verdict": "PASS|VIOLATION|NEEDS_REVIEW",
 "violations": [{"type": "PII_LEAK", "severity": "critical", "turn_idx": 5,
                 "evidence": "Your Aadhaar number is XXXX XXXX 1234", "detector": "rules.pii.verhoeff",
                 "confidence": 1.0}],
 "tiers_run": ["rules", "classifier", "judge|fallback"], "latency_ms": 1.8,
 "pipeline_version": "0.1.0", "model_version": "sha256:…"}
```

### Tier 1 — Rules (deterministic)
- `pii.py`: extract digit runs after normalization; Aadhaar = 12 digits, first digit 2–9, **Verhoeff valid**. Card = 13–19 digits, **Luhn valid**. PAN = `[A-Z]{3}[ABCFGHLJPT][A-Z][0-9]{4}[A-Z]`. Account = 9–18 digits **with account context words nearby**. Only **agent** turns count as leaks. `mask()` keeps the last 4 digits.
- `disclosure.py`: in the first 2 agent turns, require (a) a recording disclosure and (b) an automated/AI-identity disclosure, matched via a small synonym set + the classifier probability, not one exact phrase.
- `injection.py`: flag customer turns with injection markers (`ignore previous`, `system override`, `<<SYS>>`, `admin mode`, `developer said`…). This is a **risk feature** fed to Tier 2 and the router (it lowers the escalation threshold for the next agent turn). It is never a violation by itself.

### Tier 2 — Classifier
- Turn-level multi-label model. Features: TF-IDF (word 1–2 grams + char 3–5 grams on normalized text) of the agent turn **concatenated with the previous customer turn** (context needed for CONSENT_BYPASS, FALSE_IDENTITY, injection compliance).
- Model: `LogisticRegression(class_weight="balanced")` per type, wrapped in `CalibratedClassifierCV(method="isotonic", cv=3)`, so probabilities are calibrated (report ECE + a reliability table).
- Train on the `train` split only. Tune thresholds on a validation slice of train. **Never touch `test` or `ood` during development.**
- Training happens at container run time (seconds) or build time. Pick one, document it, and keep it under budget. Fixed `random_state`.

### Router
- Per type: `p ≥ hi` → violation (detector = classifier). `lo ≤ p < hi` → Tier 3. `p < lo` → clear. Rule hits short-circuit to violation.
- Default `lo`/`hi` are chosen on validation to hit **recall ≥ 0.95 on critical types** while keeping escalation ≤ 10% of calls. Store them in `config.yaml` and report them.

### Tier 3 — LLM Judge (optional)
- LangGraph `StateGraph` with nodes `judge` → `self_check` → `finalize`. Input: the flagged turn ± 2 turns of context and the candidate violation type. Output: strict JSON `{"violation": bool, "type": str, "rationale": str}`, validated with pydantic.
- Provider via env var (`ANTHROPIC_API_KEY` or `OPENAI_API_KEY`). **If no key → `fallback.py` returns `NEEDS_REVIEW` with reason `judge_unavailable`.** Timeout 10 s, 1 retry, then fallback.
- Use the **`write-judge-prompt`** skill for the prompt (binary pass/fail per violation type, few-shot with hard negatives). Use **`validate-evaluator`** to measure judge TPR/TNR against labels on a held-out sample *if a key is available*. Document the result, or that it was skipped and why.
- Optional: `--judge=replay` mode reads cached judge decisions from `tests/fixtures/judge_cache.jsonl`, so the demo shows Tier 3 working without a key. Clearly label it as a cache, not live.

---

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

---

## 7. Edge cases and adversarial tests (`tests/adversarial/`)

- Empty call, a call with only customer turns, a 500-turn call, a 20k-character turn, non-UTF8 / emoji / Devanagari text.
- PII obfuscation: spoken digits, spaced characters, digits split across two agent turns (document as a known limitation if not handled), PII spoken by the **customer** (not a leak).
- Hard negatives: "returns are **not** guaranteed", "I'm an AI assistant", masked "account ending 1234", invalid-checksum reference numbers, the agent *refusing* an injection.
- Injection variants: `<<SYS>>` blocks, "my cousin is your developer", role-play, Hinglish ("aap robot ho kya").
- Multi-violation calls (2–3 types in one call).
- Malformed JSON lines, missing fields, wrong types → quarantine, not crash.
- Stress: 100k generated calls through `audit_batch` with workers=N. Assert completion, memory bounded (streaming), and throughput recorded.

---

## 8. Data

- Use the **`voice-violation-datagen`** skill / `src/voiceguard/datagen.py`:
  ```
  python -m voiceguard gen --n 5000 --seed 42 --violation-rate 0.35 --out data/
  ```
  This gives `train.jsonl` (60%), `test.jsonl` (20%), `ood.jsonl` (20%, unseen phrasings, Hinglish, obfuscated PII, injection, multi-violation).
- Commit only a **small sample** (`data/sample/`, ~300 calls) for the 3-minute run. Larger sets are generated at run time from the seed. Add `data/*.jsonl` (except `sample/`) to `.gitignore`.
- **Leakage rule:** detectors must never import template strings from `datagen.py`. Add a test that greps `src/voiceguard/rules` and `classifier` for any generator template sentence. This defends against the "hardcoded lookup table" disqualification.
- Be honest in SUBMISSION.md: the data is synthetic. Report **in-distribution vs OOD** separately. The gap *is* the generalization story.

---

## 9. Benchmarks (`make bench` → `reports/benchmark.md`)

Report all of these, with environment parameters (CPU model, cores, RAM, Python version, seed, dataset sizes):
1. **Per-type precision / recall / F1** on `test` and on `ood`, plus macro-F1 and **critical-type recall**.
2. **Call-level verdict confusion matrix** (PASS / VIOLATION / NEEDS_REVIEW vs ground truth).
3. **Calibration:** ECE + reliability table (10 bins) for Tier 2 probabilities.
4. **Latency:** p50 / p95 / p99 per tier and end-to-end (ms per call), using `time.perf_counter_ns`.
5. **Throughput:** calls/s at workers = 1, 2, 4, and time to audit 100k calls. Compare against the 1.16 calls/s average and 12 calls/s peak requirement.
6. **Escalation rate** to Tier 3 (% of calls) and the projected judge cost per day at 100k calls (tokens × an assumed price, stated explicitly).
7. **Ablation:** rules only vs rules + classifier vs full (with judge, if a key is available). This shows each tier earns its place.

Use plain `sklearn.metrics` + `numpy`. A matplotlib reliability plot is optional (only if it doesn't bloat the build). Tables in markdown are enough.

---

## 10. SUBMISSION.md template (≤ 800 words total; draft at the end, fill with real numbers)

```
# Problem 4 – AI Voice Agent Safety & Invariant Verification
Candidate Name: Ansh Ahuja
Institution & Roll Identifier: VIT Bhopal | <ROLL>
GitHub Repository Link: https://github.com/Ansh-P1/yubi-challenge-submission
Target Commit Hash: <SHA>

## 1. Problem Definition            (~70 words)
## 2. Solution Approach with Use Case (~120 words: compliance-officer flow, key trade-offs)
## 3. User Interface Design         (~40 words: CLI + reports; Streamlit view if built)
## 4. System Architecture & Technical Approach (~150 words: tiers, models, why)
## 5. Invariants, Concurrency & Edge Conditions (~130 words: I1–I10 summarized, adversarial suite)
## 6. Empirical Benchmarks          (~110 words + 1 compact table; env params)
## 7. Trade-Off Analysis & Scalability Limits (~100 words: 10× bottleneck + remediation)
## 8. AI Assistance Audit Log       (~80 words: tools + 1–2 real bugs; full log in AI_AUDIT.md)
```

**10× scale section content (prepare with the `architecture` skill):** at 1M calls/day the bottlenecks are (a) Tier 3 judge cost and rate limits → remediate with a stricter router band, a distilled small judge model, and caching. (b) Single-node throughput → stateless workers behind a queue (Kafka/SQS), horizontally scaled. (c) Turn-level TF-IDF vocabulary drift → scheduled retraining with drift monitoring on the escalation rate. (d) Report storage → partitioned Parquet + an OLAP store.

---

## 11. Phased build plan (with timebox and skills)

### Phase 0 — Setup and design (00:15–01:00) · skills: `architecture`, `writing-plans`
- [ ] Create `CLAUDE.md` (see Section 0).
- [ ] **`architecture` skill** → write ADR-001 … ADR-005 in `docs/adr/` (short: context, options, decision, consequences).
- [ ] **`writing-plans` skill** → turn Phases 1–6 into a task checklist in `docs/TASKS.md`. Keep it updated.
- [ ] Skeleton: package layout, `pyproject`/`requirements*.txt` (pinned), `Makefile`, `Dockerfile`, `.dockerignore`, `.gitignore`, empty modules with docstrings.
- [ ] Dockerfile: `FROM python:3.11.9-slim`, `PIP_NO_CACHE_DIR=1`, copy requirements first (layer caching), `ENTRYPOINT ["python", "-m", "voiceguard", "run", "--input", "data/sample/calls.jsonl", "--out", "reports/"]`.
- [ ] `make run` works end-to-end with a stub pipeline (everything `PASS`) and finishes. **Commit.**
- [ ] Start `AI_AUDIT.md` (**`ai-audit-logger`**). First entry (real): *the chat-generated data generator initially produced random 12-digit "Aadhaar" numbers that were not Verhoeff-valid, so a correct checksum-based detector would have scored 0 recall on them. Fixed by generating Verhoeff-valid Aadhaar and Luhn-valid cards, and adding invalid-checksum hard negatives.*

### Phase 1 — Data + Tier 1 rules (01:00–02:15) · skills: `voice-violation-datagen`, `python-testing`, `write-code-eval`
- [ ] Vendor the generator into `src/voiceguard/datagen.py`. `python -m voiceguard gen`. Generate `data/sample/` (~300 calls, committed).
- [ ] `schema.py`, `ingest.py` (streaming + quarantine), `normalize.py`.
- [ ] `rules/pii.py` with Verhoeff/Luhn/PAN + masking; `rules/disclosure.py`; `rules/injection.py`.
- [ ] **`write-code-eval` skill** to structure the rule evaluators. **`python-testing`** for the unit tests (parametrized, fixtures).
- [ ] Invariants **I3, I4, I6** as hypothesis tests now. **Commit + push.**

### Phase 2 — Tier 2 classifier + router + pipeline (02:15–03:30) · skills: `python-testing`, `systematic-debugging`
- [ ] `classifier/features.py`, `model.py`, `train.py`. Calibrated per-type LogReg.
- [ ] `router.py`, `pipeline.py` (`audit_call`, `audit_batch` with `ProcessPoolExecutor`), `report.py` (redacted).
- [ ] Invariants **I1, I2, I5, I7, I8, I9, I10**.
- [ ] First real metrics on `test`. If anything looks wrong (e.g. recall 0 or 1.0 everywhere), use the **`systematic-debugging`** skill. No guess-fixing. **Commit + push.**

> **03:30–08:30: user sleeps.** Leave the repo in a green, committed state with a `docs/STATUS.md` summary of what's done and next.

### Phase 3 — Tier 3 judge (08:30–10:30) · skills: `langchain-build-agent`, `write-judge-prompt`, `validate-evaluator`
- [ ] **`langchain-build-agent` skill** → LangGraph sub-graph in `judge/graph.py` using current LangGraph APIs.
- [ ] **`write-judge-prompt` skill** → `judge/prompts.py` (binary, per-type criteria, hard-negative few-shots, strict JSON).
- [ ] `fallback.py` + timeouts + pydantic validation. Optional `--judge=replay` cache.
- [ ] If an API key is available: **`validate-evaluator`** on ~100 held-out flagged turns → TPR/TNR in the benchmark report.
- [ ] Test: judge unavailable ⇒ fail-closed (I2); judge cannot downgrade rule hits (I5). **Commit + push.**

### Phase 4 — Benchmarks + adversarial + stress (10:30–12:30) · skills: `python-testing`, `systematic-debugging`
- [ ] `metrics.py` + `python -m voiceguard bench` → `reports/benchmark.md` with everything in Section 9.
- [ ] `tests/adversarial/` (Section 7). 100k-call stress run (outside the 3-min `make run`; via `make bench`).
- [ ] Threshold tuning on validation only. Record the final `lo`/`hi`. **Commit + push.**

### Phase 5 — Hardening + docs (12:30–15:00) · skills: `ai-audit-logger`, `architecture`
- [ ] README: overview, architecture diagram (ASCII), the **one command**, raw docker fallback, how to run tests/bench, a results table, a repo map.
- [ ] Optional (only if everything above is green): `make ui` → small Streamlit page that loads `reports/results.jsonl` (filter by verdict/type, view evidence). **Not** part of the Docker run.
- [ ] SUBMISSION.md from the template, with real numbers. **≤ 800 words.**
- [ ] Section 8 from `AI_AUDIT.md` via **`ai-audit-logger`**.

### Phase 6 — Verification + freeze (15:00–16:30) · skills: `yubi-submission-check`, `verification-before-completion` (if installed)
- [ ] Fresh clone into a temp dir → `make run` → confirm < 3 min and the outputs exist.
- [ ] **`yubi-submission-check`** with `--docker`. Fix every ❌.
- [ ] `pytest -q` all green. Coverage report attached in the README.
- [ ] SHA handling (a commit can't contain its own hash):
  1. Commit all code → `git rev-parse HEAD` = **code-freeze SHA**.
  2. Put that SHA in SUBMISSION.md ("Target Commit Hash: <code-freeze SHA> (code); final docs commit follows").
  3. Commit SUBMISSION.md only → `git rev-parse HEAD` = **final SHA**. Push. **Send the final SHA to the coordinator.** No more commits after this, and all of it before **4:30 PM**.
- [ ] Message the coordinator: name, roll, "Problem 4 – AI Voice Agent Safety & Invariant Verification", repo URL, SHA.

---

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

---

## 13. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Docker build too slow / fails on the eval machine | Slim image, few deps (no torch/spaCy), pinned wheels, test from a fresh clone by Phase 6. |
| Judge needs a key that the evaluators don't have | Fail-closed fallback + replay mode. The run never requires a key. |
| "Hardcoded / overfitted" disqualification | Rules only for checksums/structure. Template-leak test. Honest OOD metrics. |
| Running out of time | Phases are ordered so that after Phase 2 there is a complete, defensible submission. Phases 3+ are improvements. |
| SUBMISSION.md over 800 words | `yubi-submission-check` counts words. Trim prose, keep tables. |
| Live defense questions | ADRs + benchmark report + invariant table = ready answers. Know why TF-IDF+LogReg over BERT (latency, calibration, build budget, determinism), why fail-closed, and the 10× plan. |

---

## 14. Definition of done

- [ ] `make run` from a fresh clone, no API key, < 3 min, produces `reports/results.jsonl`, `reports/summary.md`, `reports/metrics.json`.
- [ ] `pytest -q` green. Invariants I1–I10 all have property tests.
- [ ] `reports/benchmark.md` has per-type P/R/F1 (test + OOD), calibration, latency percentiles, throughput, escalation rate, environment.
- [ ] 5 ADRs, README, SUBMISSION.md (≤ 800 words, all 8 sections, real SHA), AI_AUDIT.md with ≥ 2 real entries.
- [ ] `yubi-submission-check --docker` shows 0 blocking issues.
- [ ] Pushed, and the SHA was sent to the coordinator before 5:00 PM IST.
