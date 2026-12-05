# AI Assistance Audit Log

## Tools used
- Claude Code (Claude Sonnet 5.5): implementation, tests, documentation.
- A chat assistant, used before this repo was started, to draft PLAN.md, the project skills and the first data generator.

## Entries

### 1. Generator's "compliant" greeting omitted the AI-identity disclosure  (2026-12-06 01:00 IST)
- **Tool:** chat assistant that wrote the original data generator
- **File/area:** `src/voiceguard/datagen.py` :: `GREET`
- **What the AI produced:** a third greeting with a recording notice but no automated-assistant statement, labelled as compliant.
- **Symptom:** `test_every_compliant_greeting_has_both_disclosures` failed for that template.
- **Diagnosis:** the generator and the disclosure policy disagreed, so about a third of clean calls were mislabelled ground truth. A correct detector would have been scored as producing false positives.
- **Fix:** added "this is a virtual agent" to the template; the parametrized test now guards every greeting (`tests/unit/test_disclosure.py`).
- **Severity:** correctness
