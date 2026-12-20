"""Command-line interface for rawblock-bench."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from .benchmark import BACKENDS, ENGINES, PATTERNS, BenchmarkConfig, run_benchmark
from .compare import compare_results, load_result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rawblock-bench",
        description=(
            "Checksummed raw-block I/O benchmark: POSIX pwrite/pread and io_uring batches "
            "with every read verified against a deterministic payload."
        ),
        epilog=(
            "'rawblock-bench compare baseline.json candidate.json' compares two JSON results. "
            "See 'rawblock-bench compare --help'."
        ),
    )
    parser.add_argument("--path", required=True, help="regular file or block device")
    parser.add_argument("--backend", choices=BACKENDS, default="posix")
    parser.add_argument(
        "--engine",
        choices=ENGINES,
        default="auto",
        help="implementation: auto, lmcache or python (default: auto)",
    )
    parser.add_argument(
        "--pattern",
        choices=PATTERNS,
        default="roundtrip",
        help="workload pattern (default: roundtrip)",
    )
    parser.add_argument("--block-bytes", type=int, default=64 * 1024)
    parser.add_argument("--alignment", type=int, default=4096, help="I/O alignment in bytes")
    parser.add_argument("--objects", type=int, default=64)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--queue-depth", type=int, default=64)
    parser.add_argument("--odirect", action="store_true")
    parser.add_argument("--seed", type=int, default=0, help="seed for rand-read and mixed order")
    parser.add_argument(
        "--fixed-buffers",
        action="store_true",
        help="register fixed buffers (lmcache engine, io_uring only)",
    )
    parser.add_argument(
        "--placement-id",
        type=int,
        default=None,
        help="NVMe FDP placement id (lmcache engine, io_uring batched writes, FDP hardware only)",
    )
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    return parser


def build_compare_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rawblock-bench compare",
        description=(
            "Compare two rawblock-bench JSON results and exit 1 when a metric regressed "
            "beyond --tolerance."
        ),
    )
    parser.add_argument("baseline", help="baseline result JSON")
    parser.add_argument("candidate", help="candidate result JSON")
    parser.add_argument(
        "--tolerance",
        type=float,
        default=5.0,
        help="allowed change in percent (default: 5)",
    )
    parser.add_argument("--json", action="store_true", help="print the comparison as JSON")
    return parser


def _format_delta(delta: float | None) -> str:
    return "n/a" if delta is None else f"{delta:+.2f}%"


def run_main(argv: Sequence[str]) -> int:
    args = build_parser().parse_args(argv)
    config = BenchmarkConfig(
        path=args.path,
        backend=args.backend,
        engine=args.engine,
        pattern=args.pattern,
        block_bytes=args.block_bytes,
        objects=args.objects,
        warmup=args.warmup,
        rounds=args.rounds,
        batch_size=args.batch_size,
        queue_depth=args.queue_depth,
        odirect=args.odirect,
        alignment=args.alignment,
        seed=args.seed,
        fixed_buffers=args.fixed_buffers,
        placement_id=args.placement_id,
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


def compare_main(argv: Sequence[str] | None = None) -> int:
    args = build_compare_parser().parse_args(argv)
    try:
        if args.tolerance < 0:
            raise ValueError("--tolerance must be non-negative")
        report = compare_results(
            load_result(args.baseline), load_result(args.candidate), tolerance=args.tolerance
        )
    except (OSError, ValueError) as exc:
        print(f"rawblock-bench compare failed: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"tolerance: {report['tolerance_pct']:g}%")
        print(f"{'metric':<18} {'baseline':>14} {'candidate':>14} {'delta':>10}  status")
        for name, row in report["metrics"].items():
            print(
                f"{name:<18} {row['baseline']:>14} {row['candidate']:>14} "
                f"{_format_delta(row['delta_pct']):>10}  {row['status']}"
            )
        for warning in report["warnings"]:
            print(f"warning: {warning}")
        if report["regressions"]:
            print(
                f"result: {len(report['regressions'])} regression(s) beyond tolerance: "
                f"{', '.join(report['regressions'])}"
            )
        else:
            print("result: no regression beyond tolerance")
    return 0 if report["ok"] else 1


def main(argv: Sequence[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if args_list and args_list[0] == "compare":
        return compare_main(args_list[1:])
    if args_list and args_list[0] == "run":
        args_list = args_list[1:]
    return run_main(args_list)
