"""python -m voiceguard {gen,train,run}"""

import argparse
import tempfile
from functools import partial
from pathlib import Path

from . import datagen
from .classifier.train import train
from .pipeline import audit_batch
from .report import render_summary, write_reports
from .retrieval.embedder import default_dir, fetch
from .retrieval.factory import build_retriever, load_settings
from .router import Router

DEFAULT_MODEL = Path("artifacts/model.pkl")


def build_model(out: Path, calls: int = 4000, seed: int = 42) -> None:
    """Generate the training split from the seed and fit the classifier on it only."""
    with tempfile.TemporaryDirectory() as tmp:
        datagen.main(["--n", str(calls), "--seed", str(seed), "--out", tmp])
        model = train(Path(tmp) / "train.jsonl", out, seed)
    print(f"model {model.version} written to {out}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="voiceguard", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="audit a JSONL file of calls")
    run.add_argument("--input", type=Path, default=Path("data/sample/calls.jsonl"))
    run.add_argument("--out", type=Path, default=Path("reports"))
    run.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    run.add_argument("--config", type=Path, default=Path("config.yaml"))
    run.add_argument("--workers", type=int, default=1)
    run.add_argument("--judge", choices=("off", "live", "replay"), default="off",
                     help="live sends redacted context to the Anthropic API and needs ANTHROPIC_API_KEY")
    run.add_argument("--judge-cache", help="JSONL of stored decisions for --judge replay")

    fit = sub.add_parser("train", help="build the Tier 2 model")
    fit.add_argument("--out", type=Path, default=DEFAULT_MODEL)
    fit.add_argument("--n", type=int, default=4000)
    fit.add_argument("--seed", type=int, default=42)

    bench = sub.add_parser("bench", help="measure accuracy, calibration, latency and throughput")
    bench.add_argument("--out", type=Path, default=Path("docs/benchmark.md"))
    bench.add_argument("--stress", type=int, default=100_000, help="stress batch size; 0 skips it")

    sub.add_parser("fetch-embedder", help="download and verify the pinned embedding model")

    sub.add_parser("gen", help="generate synthetic calls (see gen --help)", add_help=False)

    args, rest = parser.parse_known_args(argv)
    if args.command == "gen":
        datagen.main(rest)
        return 0
    if rest:
        parser.error(f"unrecognised arguments: {' '.join(rest)}")
    if args.command == "bench":
        from .bench import run as run_bench

        run_bench(args.out, args.stress)
        return 0
    if args.command == "fetch-embedder":
        fetch(default_dir())
        return 0
    if args.command == "train":
        build_model(args.out, args.n, args.seed)
        return 0
    if not args.input.is_file():
        parser.error(f"input file not found: {args.input}")
    if not args.model.is_file():
        build_model(args.model)
    router = Router.from_file(args.config) if args.config.is_file() else Router()
    factory = None
    if args.judge != "off":
        # Imported lazily so the default run never loads LangGraph (ADR-002).
        from .judge.graph import build_judge

        factory = partial(build_judge, args.judge, args.judge_cache)
        if factory() is None:
            print(f"judge '{args.judge}' unavailable: escalations will be marked NEEDS_REVIEW")
    retriever_factory = None
    settings = load_settings(args.config)
    if settings is not None:
        retriever_factory = partial(build_retriever, settings)
    stream = audit_batch(args.input, args.model, router, args.workers, factory, retriever_factory)
    metrics = write_reports(stream, args.out)
    print(render_summary(metrics))
    return 0
