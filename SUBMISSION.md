# Problem 4 – AI Voice Agent Safety & Invariant Verification

Candidate Name: Ansh Ahuja
Institution & Roll Identifier: VIT Bhopal | 23BAI11401
GitHub Repository Link: https://github.com/Ansh-P1/YUBI-AuditVox
Target Commit Hash: 929ae34f871c2d82307caadae8f7e2a549720cd6 (code freeze; one docs-only commit follows)

## 1. Problem Definition

A BFSI voice agent handling 100,000 calls a day can leak identifiers, promise returns, threaten borrowers or obey injected instructions. No team can listen to every call. The auditor must label each call, show evidence, keep pace (1.2 calls/s average, about 12 at peak) and never silently pass what it could not check.

## 2. Solution Approach with Use Case

A compliance officer:
1. Drops the day's transcripts (JSONL) into one command.
2. Gets `PASS`, `VIOLATION` or `NEEDS_REVIEW` per call.
3. Works the queue: offending turn, masked evidence, detector, confidence.
4. Sees quarantined rows and counts that reconcile with the input.

Main trade-off: an LLM on every call would cost about 150M tokens a day and be non-deterministic. Cheap tiers run on everything; the LLM sees only uncertain turns, and is optional.

## 3. User Interface Design

CLI plus markdown/JSON reports. An optional Streamlit app offers a filterable review queue and a paste-a-transcript audit.

## 4. System Architecture & Technical Approach

Formulation: multi-label detection over agent turns with three outcomes, where abstention is preferred to a false clear.

- **Ingest:** streaming reader; only small digests and timings are retained per call.
- **Rules:** Verhoeff (Aadhaar), Luhn (cards), PAN shape and account context over normalised ASR text (spoken and Hindi digits), plus opening disclosures.
- **Classifier:** word and character TF-IDF with the previous customer turn in a separate space; one calibrated logistic regression per type. Coefficients are compiled into one matrix, 4.1× faster than scikit-learn with identical probabilities.
- **Abstention:** low cosine similarity to every training sentence sends the turn to review.
- **Judge:** LangGraph `judge → self_check → finalize` on redacted context.

## 5. Invariants, Concurrency & Edge Conditions

Property and integration tests enforce: one result per call; any tier failure never yields `PASS`; valid identifiers are always flagged and invalid checksums never confirmed; the judge cannot remove a rule finding; no output holds a raw identifier; results are deterministic and independent of order and worker count; duplicates are counted once.

Concurrency: a process pool with bounded in-flight chunks and ordered output.

Adversarial tests cover spoken and obfuscated PII, injection aimed at the auditor, 500-turn and 20k-character calls, malformed and non-UTF-8 rows, Devanagari, and refusals that must not be accused.

## 6. Empirical Benchmarks

Intel (family 6, model 154), 16 threads, Windows 11, Python 3.11.9, scikit-learn 1.5.2. Synthetic data: trained on seed 42, evaluated on 1,500 calls per split (seed 7), 35% violation rate.

| Metric | In-distribution | OOD |
|---|---|---|
| Macro F1 | 0.997 | 0.321 |
| Critical recall | 0.996 | 0.292 |
| Violating calls not passed | 1.000 | 1.000 |
| NEEDS_REVIEW rate | 0.1% | 20.1% |

Latency p50/p95/p99: 3.3/4.2/5.3 ms. Throughput: 290 calls/s (one process), 981 (four); 100k calls in 1.7 minutes. Details, calibration and ablation: `docs/benchmark.md`.

## 7. Trade-Off Analysis & Scalability Limits

Be careful with these numbers. In-distribution data is templated. OOD recall is poor; safety there comes from abstention (without it, 82% not passed). All 16 unseen harmless sentences also went to review, so on real traffic review volume would be very high until the model is retrained on labelled real calls. The OOD phrasings had been read by the author, so they are not a blind test.

At 10× (1M calls/day) compute is fine; the bottlenecks are human review and judge rate limits. Remedies: labelled review outcomes fed back into training, a distilled encoder for Tier 2, cached judge decisions, stateless workers behind Kafka or SQS, and partitioned Parquet storage.

## 8. AI Assistance Audit Log

Tools: Claude Code (Claude Sonnet 5.5) for implementation and tests; a chat assistant for the initial plan and data generator.

- **False card leak:** AI code trimmed "one" from spoken digits as ordinary English. A Hypothesis test found an invalid card whose remaining 15 digits passed Luhn. Fix: trim only beside numerals; counterexample pinned.
- **Fail-closed gap:** a call-ID check ran outside the error handler, so a rule failure crashed the audit. The I2 test caught it.
- **Wrong labels:** a "compliant" greeting lacked the AI disclosure.

Full log: `AI_AUDIT.md`.
