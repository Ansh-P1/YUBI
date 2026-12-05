# ADR-002: Plain Python hot path, LangGraph only for the judge

**Status:** Accepted  **Date:** 2026-12-06

## Context
Tier 1 and Tier 2 run on every call and must be deterministic and fast.
Tier 3 is a multi-step flow (judge, self-check, finalize) on a small fraction of calls.

## Options
- A. Whole pipeline as a LangGraph graph: uniform, but per-node overhead on every call and harder determinism.
- B. Plain functions plus multiprocessing for tiers 1 and 2; a small `StateGraph` for tier 3.
- C. No framework anywhere: least dependencies, but hand-rolled orchestration for tier 3.

## Decision
Option B. LangGraph is imported lazily, so the hot path never pays its import cost.

## Consequences
- One extra dependency tree (langgraph, langchain-core) in the image.
- The judge can gain steps (for example a second opinion) without touching the hot path.
