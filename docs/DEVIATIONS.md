# Where the build differs from PLAN.md

| Plan | Built | Why |
|---|---|---|
| Repo `yubi-challenge-submission` | `YUBI` | Requested by the candidate |
| Isotonic calibration | Sigmoid (Platt) with grouped folds | Few distinct positive sentences; isotonic overfits to 0/1 |
| Choose `lo`/`hi` for recall >= 0.95 on critical types | Fixed `lo=0.15`, `hi=0.70` | Validation data is templated and separable, so tuning on it would not mean anything |
| (not planned) | Novelty abstention | The classifier scored 0 recall on unseen phrasing for five types |
| (not planned) | `phrasebank.py` with more training phrasings | Two or three templates per type cannot train a model. Written after the OOD pool had been read |
| Disclosure uses synonyms plus classifier probability | Patterns only | No labelled disclosure variety to train on |
| Judge via Anthropic or OpenAI | Anthropic only, standard-library HTTP | Avoids new dependencies |
| `validate-evaluator` on judge | Not done | No API key and no human labels; judge accuracy is unmeasured |
| `pip freeze` in a clean venv | `uv pip compile` for Linux | Pins match the container platform |
| `reports/benchmark.md` | `docs/benchmark.md` | `reports/` is run output and git-ignored |
