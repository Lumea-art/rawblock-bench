"""Command-line interface for rawblock-bench."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from .benchmark import BACKENDS, ENGINES, BenchmarkConfig, run_benchmark


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rawblock-bench",
        description="Benchmark raw-block POSIX/io_uring round trips with checksum verification.",
    )
    parser.add_argument("--path", required=True, help="regular file or block device")
    parser.add_argument("--backend", choices=BACKENDS, default="posix")
    parser.add_argument(
        "--engine",
        choices=ENGINES,
        default="auto",
        help="implementation: auto, lmcache or python (default: auto)",
    )
    parser.add_argument("--block-bytes", type=int, default=64 * 1024)
    parser.add_argument("--alignment", type=int, default=4096, help="I/O alignment in bytes")
    parser.add_argument("--objects", type=int, default=64)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--queue-depth", type=int, default=64)
    parser.add_argument("--odirect", action="store_true")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = BenchmarkConfig(
        path=args.path,
        backend=args.backend,
        engine=args.engine,
        block_bytes=args.block_bytes,
        objects=args.objects,
        warmup=args.warmup,
        rounds=args.rounds,
        batch_size=args.batch_size,
        queue_depth=args.queue_depth,
        odirect=args.odirect,
        alignment=args.alignment,
    )
    try:
        result = run_benchmark(config)
    except Exception as exc:  # noqa: BLE001 - the CLI prints a clean error
        print(f"rawblock-bench failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for key, value in result.items():
            print(f"{key}: {value}")
    return 0
