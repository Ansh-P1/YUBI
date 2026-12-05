# ADR-005: Batch first, stream ready

**Status:** Accepted  **Date:** 2026-12-06

## Context
"Continuous" auditing at 100k calls/day, with a one-command run on sample data.

## Options
- A. Kafka/SQS consumer now: realistic, but adds infrastructure to a 3 minute run.
- B. Streaming JSONL batch around a pure `audit_call()` function.
- C. Load the whole file into memory: simplest, unbounded memory.

## Decision
Option B. A queue consumer would call the same `audit_call()`.

## Consequences
- Calls are never all held in memory. What still grows per call: two 16-byte digests (duplicate
  detection) and a few latency samples for percentiles. At 10x scale both would move to sketches.
- Back-pressure and delivery guarantees are out of scope until a broker is added.
