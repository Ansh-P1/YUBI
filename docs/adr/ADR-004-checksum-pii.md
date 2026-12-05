# ADR-004: Checksum-validated PII rules instead of Presidio

**Status:** Accepted  **Date:** 2026-12-06

## Context
Agents must never read back Aadhaar, card, PAN or account numbers. Calls also contain
look-alike reference numbers, and ASR output spells digits out in words.

## Options
- A. Presidio + spaCy: broad coverage, but large models threaten the 3 minute budget and it is not tuned for Indian IDs.
- B. Regex only: small, but flags every 12-digit reference number.
- C. Own normalizer + Verhoeff (Aadhaar), Luhn (cards), PAN shape, context words for account numbers.

## Decision
Option C.

## Consequences
- Deterministic and auditable; the guarantee can be property-tested.
- About 1 in 10 random 12-digit numbers passes Verhoeff by chance, so a chance reference number can still be flagged.
- New ID types need new code. Presidio is the later extension.
