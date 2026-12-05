"""Fail-closed decisions used whenever the judge cannot give a valid answer."""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Decision:
    violation: Optional[bool]  # None means undecided: send to human review
    reason: str


class FallbackJudge:
    name = "fallback"

    def review(self, call, turn_idx: int, vtype: str) -> Decision:
        return Decision(None, "judge_unavailable")
