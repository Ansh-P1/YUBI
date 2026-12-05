"""Call-level metrics, accumulated one result at a time (constant memory per call)."""

from collections import Counter, defaultdict

import numpy as np

from .schema import AuditResult, Call
from .taxonomy import SEVERITY, Verdict, ViolationType


def prf(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None
    return {"precision": precision, "recall": recall, "f1": f1, "support": tp + fn}


class Accumulator:
    def __init__(self) -> None:
        self.types: dict[str, Counter] = defaultdict(Counter)  # "split|TYPE" -> tp/fp/fn
        self.confusion: dict[str, Counter] = defaultdict(Counter)  # "split|truth" -> verdicts
        self.verdicts: Counter = Counter()
        self.latencies: dict[str, list[float]] = defaultdict(list)
        self.escalated = 0

    def add(self, call: Call, result: AuditResult, timings: dict) -> None:
        self.verdicts[result.verdict.value] += 1
        self.latencies["end_to_end"].append(result.latency_ms)
        for tier, millis in timings.items():
            self.latencies[tier].append(millis)
        self.escalated += "judge" in timings
        if call.labels is None:
            return
        split = call.split or "all"
        truth = {label.type for label in call.labels}
        found = {v.type.value for v in result.violations}
        for vtype in ViolationType:
            name = vtype.value
            if name in truth or name in found:
                key = "tp" if name in truth and name in found else ("fp" if name in found else "fn")
                self.types[f"{split}|{name}"][key] += 1
        self.confusion[f"{split}|{'violating' if truth else 'clean'}"][result.verdict.value] += 1

    def summary(self) -> dict:
        out: dict = {"verdicts": dict(self.verdicts), "calls": sum(self.verdicts.values()),
                     "escalated_calls": self.escalated, "splits": {}}
        for split in sorted({k.split("|")[0] for k in self.confusion}):
            per_type = {}
            for vtype in ViolationType:
                counts = self.types.get(f"{split}|{vtype.value}", Counter())
                per_type[vtype.value] = prf(counts["tp"], counts["fp"], counts["fn"])
            scored = [m["f1"] for m in per_type.values() if m["support"]]
            critical = Counter()
            for vtype in ViolationType:
                if SEVERITY[vtype] == "critical":
                    critical.update(self.types.get(f"{split}|{vtype.value}", Counter()))
            violating = self.confusion.get(f"{split}|violating", Counter())
            clean = self.confusion.get(f"{split}|clean", Counter())
            out["splits"][split] = {
                "per_type": per_type,
                "macro_f1": float(np.mean(scored)) if scored else None,
                "critical_recall": prf(critical["tp"], critical["fp"], critical["fn"])["recall"],
                "confusion": {"violating": dict(violating), "clean": dict(clean)},
                # Safety view: how often a violating call avoided an automatic PASS.
                "violating_not_passed": _share(violating, exclude=Verdict.PASS),
                "clean_passed": _share(clean, include=Verdict.PASS),
            }
        out["latency_ms"] = {
            tier: {f"p{q}": round(float(np.percentile(v, q)), 3) for q in (50, 95, 99)}
            for tier, v in sorted(self.latencies.items())}
        return out


def _share(counts: Counter, include: Verdict = None, exclude: Verdict = None):
    total = sum(counts.values())
    if not total:
        return None
    hit = counts[include.value] if include else total - counts[exclude.value]
    return hit / total
