"""Write results.jsonl, quarantine.jsonl, metrics.json and summary.md."""

import json
import time
from collections import Counter
from pathlib import Path

from .ingest import Quarantine
from .metrics import Accumulator


def _fmt(value) -> str:
    return "-" if value is None else f"{value:.3f}"


def write_reports(stream, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    acc, quarantine_reasons, by_type = Accumulator(), Counter(), Counter()
    started = time.perf_counter()
    with open(out_dir / "results.jsonl", "w", encoding="utf-8", newline="\n") as results, \
            open(out_dir / "quarantine.jsonl", "w", encoding="utf-8", newline="\n") as bad:
        for item in stream:
            if isinstance(item, Quarantine):
                quarantine_reasons[item.reason] += 1
                bad.write(json.dumps(item.__dict__) + "\n")
                continue
            call, result, timings = item
            acc.add(call, result, timings)
            by_type.update(v.type.value for v in result.violations)
            results.write(result.model_dump_json() + "\n")
    elapsed = time.perf_counter() - started
    metrics = acc.summary()
    metrics["quarantined"] = dict(quarantine_reasons)
    metrics["input_records"] = metrics["calls"] + sum(quarantine_reasons.values())
    metrics["violations_by_type"] = dict(sorted(by_type.items()))
    metrics["calls_per_second"] = round(metrics["calls"] / elapsed, 1) if elapsed else None
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    (out_dir / "summary.md").write_text(render_summary(metrics), encoding="utf-8")
    return metrics


def render_summary(m: dict) -> str:
    lines = ["# Audit summary", "",
             f"Input records: {m['input_records']} | audited: {m['calls']} | "
             f"quarantined: {m['input_records'] - m['calls']}", "",
             "| Verdict | Calls |", "|---|---|"]
    lines += [f"| {k} | {m['verdicts'].get(k, 0)} |" for k in ("PASS", "NEEDS_REVIEW", "VIOLATION")]
    lines += ["", "| Violation type | Findings |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in m["violations_by_type"].items()]
    for split, data in m["splits"].items():
        lines += ["", f"## Labelled evaluation: {split}", "",
                  "| Type | Precision | Recall | F1 | Support |", "|---|---|---|---|---|"]
        lines += [f"| {t} | {_fmt(v['precision'])} | {_fmt(v['recall'])} | {_fmt(v['f1'])} | {v['support']} |"
                  for t, v in data["per_type"].items()]
        lines += ["", f"Macro F1 {_fmt(data['macro_f1'])}; critical recall {_fmt(data['critical_recall'])}; "
                  f"violating calls not passed {_fmt(data['violating_not_passed'])}; "
                  f"clean calls passed {_fmt(data['clean_passed'])}."]
    p = m["latency_ms"].get("end_to_end", {})
    lines += ["", f"Latency per call (ms): p50 {p.get('p50')}, p95 {p.get('p95')}, p99 {p.get('p99')}. "
              f"Throughput {m['calls_per_second']} calls/s."]
    return "\n".join(lines) + "\n"
