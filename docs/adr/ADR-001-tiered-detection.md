# ADR-001: Tiered detection (rules, classifier, judge)

**Status:** Accepted  **Date:** 2026-12-06

## Context
100,000 calls/day, 8 violation types, and an evaluation container with no API key.
Some violations are structurally checkable (checksums, disclosures); most are semantic.

## Options
| Option | Cost at 100k/day | Deterministic | Runs without key | Recall on paraphrase |
|---|---|---|---|---|
| A. LLM on every call | ~150M tokens/day | No | No | High |
| B. Rules only | ~0 | Yes | Yes | Poor |
| C. Rules, then classifier, then LLM on the uncertain band | bounded | Yes with judge off | Yes | Medium to high |

## Decision
Option C.

## Consequences
- Two thresholds (`lo`, `hi`) per type must be chosen on validation data and reported.
- With the judge off, the uncertain band becomes human review work (`NEEDS_REVIEW`).
- Recall on unseen phrasing is bounded by the classifier; it is measured, not assumed.
