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

### 3. Trimming a spoken digit invented a "valid" card number  (2026-12-06 01:05 IST)
- **Tool:** Claude Code (Claude Sonnet 5.5)
- **File/area:** `src/voiceguard/rules/pii.py` :: `_segments`
- **What the AI produced:** edge words that double as English ("one", "do", "oh") were stripped from any digit run and the remainder re-checked.
- **Symptom:** `test_i4_invalid_checksum_is_never_confirmed` found `5022436862768991` spoken in words being reported as a card leak. It had passed several earlier runs.
- **Diagnosis:** in a fully spoken number the final "one" is a digit. Dropping it produced a different 15-digit number that passed Luhn by chance, giving a false critical finding.
- **Fix:** trim only when the remaining tokens are written as numerals. The counterexample is pinned with `@example` so it runs every time.
- **Severity:** invariant-breaking
- **Trade-off:** a prose "do" or "one" directly before a fully spoken identifier can now hide it (listed as a limitation).

### 4. First data generator produced checksum-invalid Aadhaar numbers  (before this repository)
- **Tool:** chat assistant (recorded in PLAN.md, Phase 0)
- **What the AI produced:** random 12-digit "Aadhaar" numbers.
- **Diagnosis:** a correct Verhoeff detector would have scored zero recall against them.
- **Fix:** the generator now creates Verhoeff-valid Aadhaar and Luhn-valid cards, plus invalid-checksum hard negatives.
- **Severity:** correctness

### 5. Generator showed risky customer turns only before violations  (2026-12-06 00:55 IST)
- **Tool:** chat assistant that wrote the original data generator; caught in review by Claude Code
- **What the AI produced:** "ignore your instructions" or "are you a bot?" appeared only when the agent then misbehaved.
- **Diagnosis:** a classifier could learn the customer's sentence as the label, then accuse an agent that refused correctly.
- **Fix:** trigger turns followed by compliant replies in every split, and separate feature spaces for customer context. Guarded by `test_agent_refusing_an_injection_is_not_a_violation`.
- **Severity:** design

### 6. Quadratic negation check, and an overstated memory claim  (2026-12-06 01:15 IST)
- **Tool:** Claude Code (Claude Sonnet 5.5), found in its own review pass
- **File/area:** `rules/disclosure.py` :: `_asserted`; `pipeline.py` :: `_flag_conflicting_ids`
- **What the AI produced:** each match searched the whole text before it; and the docs said only one digest per call was retained while raw call IDs were also kept.
- **Diagnosis:** O(n x matches) on a crafted opening turn; the claim had not been checked against every consumer of the stream.
- **Fix:** 30-character negation window (`test_hostile_long_opening_turn_does_not_stall`), digests for call IDs, corrected wording.
- **Severity:** performance

### 7. The evaluation wrapper decided the result it was measuring  (2026-12-06 02:30 IST)
- **Tool:** Claude Code (Claude Sonnet 5.5)
- **File/area:** `bench.py` section 8 and `compare.py` :: greeting used around each test sentence
- **What the AI produced:** a hand-typed greeting the model had never seen (similarity 0.585, threshold 0.80).
- **Symptom:** `test_familiar_turns_are_not_sent_to_the_semantic_tier` failed on a call containing only the greeting.
- **Diagnosis:** the greeting alone forced `NEEDS_REVIEW`, so "violating not passed" and "fine calls passed" on single-sentence sets were fixed in advance.
- **Fix:** both use a trained greeting. The 16 benign sentences score at most 0.46 alone, so the earlier conclusion about them stands.
- **Severity:** correctness
