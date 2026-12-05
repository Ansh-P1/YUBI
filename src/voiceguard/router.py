"""Map calibrated probabilities to clear / escalate / violation."""

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

import yaml


class Route(str, Enum):
    CLEAR = "clear"
    ESCALATE = "escalate"
    VIOLATION = "violation"


@dataclass(frozen=True)
class Router:
    lo: float = 0.15
    hi: float = 0.70
    injection_lo_factor: float = 0.4
    per_type: dict = field(default_factory=dict)
    # Agent turns less similar than this to every training sentence go to review. 0 disables.
    novelty_min_similarity: float = 0.80

    @classmethod
    def from_file(cls, path: Path) -> "Router":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        default = data.get("default", {})
        router = cls(
            lo=float(default.get("lo", cls.lo)),
            hi=float(default.get("hi", cls.hi)),
            injection_lo_factor=float(data.get("injection_lo_factor", cls.injection_lo_factor)),
            per_type=data.get("per_type") or {},
            novelty_min_similarity=float(data.get("novelty_min_similarity", cls.novelty_min_similarity)),
        )
        for name in ["", *router.per_type]:
            lo, hi = router.thresholds(name)
            if not 0.0 <= lo <= hi <= 1.0:
                raise ValueError(f"invalid thresholds for {name or 'default'}: lo={lo} hi={hi}")
        return router

    def thresholds(self, vtype: str) -> tuple[float, float]:
        override = self.per_type.get(vtype, {})
        return float(override.get("lo", self.lo)), float(override.get("hi", self.hi))

    def route(self, vtype: str, probability: float, after_injection: bool = False) -> Route:
        lo, hi = self.thresholds(vtype)
        if after_injection:
            lo *= self.injection_lo_factor
        if probability != probability:  # NaN must never clear
            return Route.ESCALATE
        if probability >= hi:
            return Route.VIOLATION
        return Route.ESCALATE if probability >= lo else Route.CLEAR
