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

### 2. "Never raises" audit function could crash after all tiers had run  (2026-12-06 02:00 IST)
- **Tool:** Claude Code (Claude Sonnet 5.5)
- **File/area:** `src/voiceguard/pipeline.py` :: `Auditor.audit_call`
- **What the AI produced:** each tier wrapped in `try`, but the call-ID redaction that runs `find_pii` was left outside it, under a docstring saying "Never raises".
- **Symptom:** `test_i2_any_tier_failure_is_never_a_pass[rules]` raised `ZeroDivisionError` out of `audit_call`.
- **Diagnosis:** a second call site of the faulted function bypassed the fail-closed wrapper; in a batch, one bad call would have aborted the whole run.
- **Fix:** `_safe_id` catches the error, replaces the ID with a hash and adds a review reason. Guarded by the same I2 test.
- **Severity:** invariant-breaking
