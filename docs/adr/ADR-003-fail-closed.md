# ADR-003: Fail closed

**Status:** Accepted  **Date:** 2026-12-06

## Context
In compliance auditing a false PASS is worse than an extra review.

## Options
- A. Fail open: skip a broken tier and pass the call. High throughput, silent breaches.
- B. Fail closed: any exception, missing judge or malformed judge output becomes `NEEDS_REVIEW`.
- C. Crash the batch: loud, but one bad call stops 100,000.

## Decision
Option B. Findings already made by an earlier tier are kept, so the verdict can still be `VIOLATION`.

## Consequences
- An outage shows up as a spike in review volume, which must be monitored.
- Unfamiliar input (no agent turns, unsupported script) is also sent to review.
