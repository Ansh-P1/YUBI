# Branch `rag-retrieval`: semantic second opinion

Adds multilingual sentence embeddings and a labelled example bank (`retrieval/bank.tsv`, 105 lines).
It runs only on agent turns the Tier 2 model does not recognise. Numbers: [comparison.md](comparison.md).

## What it does
- **Suspects:** if a classifier on the embeddings and the nearest bank example agree, the call goes to
  review with that violation type (and to the LLM judge when one is on, with the closest examples).
- **Vouches:** drops the "unfamiliar" review reason when a turn is clearly compliant.
- **Never** removes a violation. A missing model means `NEEDS_REVIEW`.
- `auto_violation: true` in `config.yaml` turns suspicions into violations. Off by default.

## Versus main
| | main | this branch |
|---|---|---|
| Right type named, 30 fresh violations | 2 | 10 |
| Harmless new sentences passed (20 fresh + 16 earlier) | 0 of 36 | 11 of 36 |
| Violating fresh sentences passed | 0 of 30 | 0 of 30 |
| Detected automatically with auto-accuse, fresh | 0 | 9 of 30 |
| Sample throughput, one process | about 290 calls/s | about 31 calls/s |
| p95 latency per call | about 4 ms | about 70 ms |

Requirement: about 12 calls/s at a 10x peak. The branch meets it on this laptop, with much less headroom.
The 100,000-call stress run and `benchmark.md` describe main; they were not rerun with retrieval.

## How much to trust this
- 30 + 36 sentences are small samples, written by the same assistant that wrote the bank. The fresh set
  was committed before the bank existed, but this is not an independent test.
- Leave-one-out on the bank: suspicions are about 70% precise, which is why they do not accuse by default.
- The vouch rule cleared 0 of 65 violating bank lines. That is not a guarantee: it can turn a violating
  sentence into `PASS`, which main cannot do for unfamiliar wording.
- Romanised Hindi clusters by language more than meaning (two unrelated Hinglish lines scored 0.88).
- Restricting the tier to unfamiliar turns was decided after seeing a first comparison.
- The model (118 MB, Apache-2.0) is downloaded at image build from a pinned revision with a checksum.
  If Hugging Face is unreachable, the build fails.
