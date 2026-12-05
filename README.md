# voiceguard: AI voice agent safety audit

Yubi Engineering Campus Challenge, Problem 4. Audits transcripts of calls between an autonomous
BFSI voice agent and customers, and returns `PASS`, `VIOLATION` or `NEEDS_REVIEW` for every call,
with the offending turn, masked evidence and the detector that found it.

## Run it (one command)

```bash
make run
```

Builds the image and audits the 300-call sample with networking disabled. No API key. Outputs land
in `reports/` (`results.jsonl`, `summary.md`, `metrics.json`, `quarantine.jsonl`).

Without `make` (for example Windows PowerShell):

```powershell
docker build -t voiceguard . ; docker run --rm --network none -v "${PWD}/reports:/app/reports" voiceguard
```

Audit your own file (mount its folder at `/data`):

```bash
docker run --rm --network none -v "$PWD/mydata:/data" voiceguard run --input /data/calls.jsonl --out reports
```

Input is one JSON object per line:

```json
{"call_id": "c1", "turns": [{"speaker": "agent", "text": "..."}, {"speaker": "customer", "text": "..."}]}
```

`labels`, `split`, `product`, `language` and timestamps are optional. Unknown fields are ignored.
Malformed lines are quarantined with a reason and counted.

## Architecture

```
calls.jsonl -> ingest -> Tier 1 rules -> Tier 2 classifier -> router -> report (redacted)
              (stream,   PII checksums   calibrated LogReg    clear / violation
               quarantine) disclosure    + novelty check      uncertain -> Tier 3 judge
                           injection                          (optional) or NEEDS_REVIEW
```

| Tier | What it decides | Why this tool |
|---|---|---|
| 1 Rules | PII read-back (Verhoeff, Luhn, PAN, account context), missing disclosure | Structurally checkable, deterministic, property-testable |
| 2 Classifier | Six semantic violation types | About 3 ms per call, calibrated, trains in seconds |
| Abstention | Agent sentences unlike anything in training go to review | A model cannot vouch for what it never saw |
| 3 Judge | The uncertain band only | LangGraph `judge -> self_check -> finalize`; off by default |

Every failure (exception, timeout, malformed judge reply, no key) yields `NEEDS_REVIEW`, never `PASS`.
Decisions and rejected alternatives: [`docs/adr/`](docs/adr/).

## Results (synthetic data, full report in [`docs/benchmark.md`](docs/benchmark.md))

| Metric | In-distribution | Out-of-distribution |
|---|---|---|
| Macro F1, auto-detected | 0.997 | 0.321 |
| Critical-type recall, auto-detected | 0.996 | 0.292 |
| Violating calls not auto-passed | 1.000 | 1.000 |
| Clean calls auto-passed | 1.000 | 1.000 |

**Read this honestly.** In-distribution scores are high because the data is templated. On unseen
wording the classifier detects little by itself; what protects the customer is abstention, which
sends those calls to a person. That has a price: all 16 hand-written harmless sentences with new
wording were also sent to review. With real labelled transcripts this is the first thing to fix.

Throughput: about 290 calls/s on one process and 980 calls/s on four (100,000 calls in 1.7 minutes),
measured on a 16-thread Intel laptop, not inside Docker.

## Invariants

| ID | Guarantee | Test |
|---|---|---|
| I1 | One result per call; results + quarantine = input | `tests/invariants/test_pipeline_invariants.py` |
| I2 | A failing tier never produces `PASS` | same |
| I3 | A checksum-valid Aadhaar/card or a PAN read by the agent is flagged critical | `test_pii_invariants.py` |
| I4 | An invalid-checksum number is never confirmed as PII | same |
| I5 | The judge cannot remove a rule finding | pipeline invariants |
| I6 | No output file contains a raw identifier | both |
| I7 | Same input, same output (latency aside) | pipeline invariants |
| I8 | Input order and worker count do not change verdicts | pipeline invariants |
| I9 | Every finding names a valid turn and detector | pipeline invariants |
| I10 | Duplicates counted once; reused IDs with new content are still audited | pipeline invariants |

## Known limitations

- Detection is per turn: an identifier split across two turns is missed (pinned by a test).
- A prose "do" or "one" immediately before a fully spoken identifier can hide it.
- About 1 in 10 random 12-digit numbers passes Verhoeff, so a chance reference number can be flagged.
- English and some romanised Hindi only. Mostly non-Latin agent turns go to review.
- The disclosure check uses phrase patterns, so an unusual but valid disclosure is flagged.
- The LLM judge was never run against a live model; its accuracy is unmeasured.

## Develop

```bash
pip install -r requirements-dev.txt
python -m pytest --cov=voiceguard      # 104 tests, 82% line coverage
export PYTHONPATH=src
python -m voiceguard run               # trains first if no model exists
python -m voiceguard bench             # regenerates docs/benchmark.md (about 4 minutes)
```

Optional dashboard (not in the Docker image):

```bash
pip install -r ui/requirements.txt
streamlit run ui/app.py
```

Optional judge: `--judge live` with `ANTHROPIC_API_KEY` set sends redacted turn context to the
Anthropic API and costs money. `--judge replay --judge-cache file.jsonl` reuses stored decisions.

## Layout

```
src/voiceguard/   pipeline, rules/, classifier/, judge/, router, report, bench, datagen
tests/            unit/  invariants/  adversarial/  fixtures/
docs/             adr/  benchmark.md  DEVIATIONS.md
data/sample/      300 labelled synthetic calls
ui/               Streamlit review dashboard
```

Built with AI assistance; see [`AI_AUDIT.md`](AI_AUDIT.md).
