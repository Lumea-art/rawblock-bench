"""Workloads, pattern planning and the result schema for rawblock-bench.

Kept free of LMCache state (no ``MemoryObj``, no L2 adapter, no server path) so
the harness can run against the LMCache Rust extension or a plain POSIX engine
and stays useful as a general checksummed raw-block I/O tool.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .engines import RawBlockIO, open_engine
from .environment import collect_environment
from .errors import BenchError
from .payload import make_payload
from .stats import p50, p99

SCHEMA_VERSION = 1
ALIGNMENT = 4096
BACKENDS = ("posix", "io_uring")
ENGINES = ("auto", "lmcache", "python")
PATTERNS = ("roundtrip", "write-read", "seq-write", "seq-read", "rand-read", "mixed")
DeviceFactory = Callable[["BenchmarkConfig", int], tuple[RawBlockIO, str]]


@dataclass(frozen=True)
class BenchmarkConfig:
    """One benchmark run."""

    path: str
    backend: str = "posix"
    engine: str = "auto"
    pattern: str = "roundtrip"
    block_bytes: int = 64 * 1024
    objects: int = 64
    warmup: int = 1
    rounds: int = 3
    batch_size: int = 16
    queue_depth: int = 64
    odirect: bool = False
    alignment: int = ALIGNMENT
    seed: int = 0
    fixed_buffers: bool = False
    placement_id: int | None = None

    def validate(self) -> None:
        if self.backend not in BACKENDS:
            raise BenchError(f"--backend must be one of {', '.join(BACKENDS)}")
        if self.engine not in ENGINES:
            raise BenchError(f"--engine must be one of {', '.join(ENGINES)}")
        if self.pattern not in PATTERNS:
            raise BenchError(f"--pattern must be one of {', '.join(PATTERNS)}")
        if self.alignment <= 0 or self.alignment & (self.alignment - 1):
            raise BenchError("--alignment must be a positive power of two")
        if self.block_bytes <= 0 or self.block_bytes % self.alignment:
            raise BenchError(f"--block-bytes must be a positive multiple of {self.alignment}")
        if self.objects <= 0 or self.rounds <= 0 or self.batch_size <= 0:
            raise BenchError("--objects, --rounds and --batch-size must be positive")
        if self.warmup < 0:
            raise BenchError("--warmup must be non-negative")
        if self.queue_depth <= 0:
            raise BenchError("--queue-depth must be positive")
        if self.seed < 0:
            raise BenchError("--seed must be non-negative")
        if self.fixed_buffers:
            if self.backend != "io_uring":
                raise BenchError("--fixed-buffers requires --backend io_uring")
            if self.engine == "python":
                raise BenchError("--fixed-buffers is only supported by the lmcache engine")
        if self.placement_id is not None and not 1 <= self.placement_id <= 0xFFFF:
            raise BenchError("--placement-id must be between 1 and 65535")


@dataclass(frozen=True)
class Action:
    """One timed (or setup) unit: a write or read of ``indexes``."""

    kind: str
    indexes: tuple[int, ...]


@dataclass(frozen=True)
class RoundPlan:
    seed: tuple[Action, ...] = ()
    measured: tuple[Action, ...] = ()
    verify: tuple[Action, ...] = ()


def _groups(order: list[int], size: int) -> list[tuple[int, ...]]:
    return [tuple(order[i : i + size]) for i in range(0, len(order), size)]


def _writes(order: list[int], batch: int) -> tuple[Action, ...]:
    return tuple(Action("write", group) for group in _groups(order, batch))


def _reads(order: list[int], batch: int) -> tuple[Action, ...]:
    return tuple(Action("read", group) for group in _groups(order, batch))


def _mixed_actions(config: BenchmarkConfig, round_index: int, batch: int) -> tuple[Action, ...]:
    writes = min(config.objects, max(1, round(config.objects * 0.3)))
    kinds = ["write"] * writes + ["read"] * (config.objects - writes)
    random.Random(config.seed * 1_000_003 + round_index).shuffle(kinds)
    actions: list[Action] = []
    current_kind: str | None = None
    current: list[int] = []
    for index, kind in enumerate(kinds):
        if kind != current_kind and current:
            actions.append(Action(current_kind or "read", tuple(current)))
            current = []
        current_kind = kind
        current.append(index)
        if len(current) == batch:
            actions.append(Action(kind, tuple(current)))
            current = []
            current_kind = None
    if current:
        actions.append(Action(current_kind or "read", tuple(current)))
    return tuple(actions)


def plan_round(config: BenchmarkConfig, round_index: int) -> RoundPlan:
    """Build the actions for one round.

    Seed writes are untimed setup (seq-read, rand-read, mixed); verify reads
    are untimed read-backs used to verify seq-write.
    """
    batch = config.batch_size if config.backend == "io_uring" else 1
    order = list(range(config.objects))
    if config.pattern == "roundtrip":
        actions: list[Action] = []
        for group in _groups(order, batch):
            actions.append(Action("write", group))
            actions.append(Action("read", group))
        return RoundPlan(measured=tuple(actions))
    if config.pattern == "write-read":
        return RoundPlan(measured=_writes(order, batch) + _reads(order, batch))
    if config.pattern == "seq-write":
        return RoundPlan(measured=_writes(order, batch), verify=_reads(order, batch))
    if config.pattern == "seq-read":
        return RoundPlan(seed=_writes(order, batch), measured=_reads(order, batch))
    if config.pattern == "rand-read":
        shuffled = order.copy()
        random.Random(config.seed + round_index).shuffle(shuffled)
        return RoundPlan(seed=_writes(order, batch), measured=_reads(shuffled, batch))
    return RoundPlan(
        seed=_writes(order, batch),
        measured=_mixed_actions(config, round_index, batch),
    )


def _prepare_file(path: Path, total_bytes: int) -> None:
    """Create or resize a regular file; never truncate a block/char device."""
    if path.exists() and not path.is_file():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.truncate(total_bytes)


def _prepare_write(
    device: RawBlockIO,
    config: BenchmarkConfig,
    round_index: int,
    indexes: tuple[int, ...],
    fixed: bool,
) -> tuple[list[int], list[Any], list[int]]:
    block_bytes = config.block_bytes
    offsets = [(index + 1) * block_bytes for index in indexes]
    payloads = [
        make_payload(round_index, index, offset, block_bytes)
        for index, offset in zip(indexes, offsets, strict=True)
    ]
    if fixed:
        buffers: list[Any] = []
        for slot, payload in enumerate(payloads):
            view = getattr(device, "fixed_buffer")(slot)
            view[:block_bytes] = payload
            buffers.append(view)
    else:
        buffers = payloads
    return offsets, buffers, [block_bytes] * len(offsets)


def _submit_write(
    device: RawBlockIO,
    config: BenchmarkConfig,
    offsets: list[int],
    buffers: list[Any],
    lengths: list[int],
) -> None:
    if config.backend == "io_uring":
        batch_id = device.batched_write(offsets, buffers, lengths)
        ok, errors = device.wait_iouring(batch_id)
        if errors or not all(ok):
            raise BenchError(f"io_uring write failed: {errors}")
    else:
        device.pwrite_from_buffer(offsets[0], buffers[0], config.block_bytes, config.block_bytes)


def _prepare_read(
    device: RawBlockIO,
    config: BenchmarkConfig,
    indexes: tuple[int, ...],
    fixed: bool,
) -> tuple[list[int], list[Any], list[int]]:
    block_bytes = config.block_bytes
    offsets = [(index + 1) * block_bytes for index in indexes]
    if fixed:
        outs: list[Any] = [getattr(device, "fixed_buffer")(slot) for slot in range(len(indexes))]
    else:
        outs = [bytearray(block_bytes) for _ in indexes]
    return offsets, outs, [block_bytes] * len(offsets)


def _submit_read(
    device: RawBlockIO,
    config: BenchmarkConfig,
    offsets: list[int],
    outs: list[Any],
    lengths: list[int],
) -> None:
    if config.backend == "io_uring":
        batch_id = device.batched_read(offsets, outs, lengths)
        ok, errors = device.wait_iouring(batch_id)
        if errors or not all(ok):
            raise BenchError(f"io_uring read failed: {errors}")
    else:
        device.pread_into(offsets[0], outs[0], config.block_bytes, config.block_bytes)


def _verify_reads(
    config: BenchmarkConfig,
    round_index: int,
    indexes: tuple[int, ...],
    offsets: list[int],
    outs: list[Any],
) -> int:
    block_bytes = config.block_bytes
    for index, offset, out in zip(indexes, offsets, outs, strict=True):
        expected = make_payload(round_index, index, offset, block_bytes)
        if bytes(memoryview(out)[:block_bytes]) != expected:
            raise BenchError(f"checksum mismatch at offset {offset}")
    return len(indexes)


def _run_rounds(
    device: RawBlockIO, config: BenchmarkConfig, clock: Callable[[], int]
) -> dict[str, Any]:
    write_samples: list[int] = []
    read_samples: list[int] = []
    verified = 0
    write_bytes = 0
    read_bytes = 0
    fixed = config.fixed_buffers
    block_bytes = config.block_bytes
    for round_index in range(config.warmup + config.rounds):
        measured = round_index >= config.warmup
        plan = plan_round(config, round_index)
        for action in plan.seed:
            offsets, buffers, lengths = _prepare_write(
                device, config, round_index, action.indexes, fixed
            )
            _submit_write(device, config, offsets, buffers, lengths)
        for action in plan.measured:
            if action.kind == "write":
                offsets, buffers, lengths = _prepare_write(
                    device, config, round_index, action.indexes, fixed
                )
                start = clock()
                _submit_write(device, config, offsets, buffers, lengths)
                done = clock()
                if measured:
                    write_samples.append(done - start)
                    write_bytes += len(action.indexes) * block_bytes
            else:
                offsets, outs, lengths = _prepare_read(device, config, action.indexes, fixed)
                start = clock()
                _submit_read(device, config, offsets, outs, lengths)
                done = clock()
                if measured:
                    read_samples.append(done - start)
                    read_bytes += len(action.indexes) * block_bytes
                count = _verify_reads(config, round_index, action.indexes, offsets, outs)
                if measured:
                    verified += count
        for action in plan.verify:
            offsets, outs, lengths = _prepare_read(device, config, action.indexes, fixed)
            _submit_read(device, config, offsets, outs, lengths)
            count = _verify_reads(config, round_index, action.indexes, offsets, outs)
            if measured:
                verified += count
    return {
        "write_samples": write_samples,
        "read_samples": read_samples,
        "verified": verified,
        "write_bytes": write_bytes,
        "read_bytes": read_bytes,
    }


def _default_factory(config: BenchmarkConfig, total_bytes: int) -> tuple[RawBlockIO, str]:
    return open_engine(
        config.path,
        backend=config.backend,
        engine=config.engine,
        odirect=config.odirect,
        alignment=config.alignment,
        queue_depth=config.queue_depth,
        fixed_buffer_count=config.batch_size if config.fixed_buffers else 0,
        block_bytes=config.block_bytes,
        placement_id=config.placement_id,
    )


def run_benchmark(
    config: BenchmarkConfig,
    *,
    device_factory: DeviceFactory | None = None,
    clock: Callable[[], int] = time.perf_counter_ns,
) -> dict[str, Any]:
    """Run one benchmark and return the JSON-ready result mapping."""
    config.validate()
    total_bytes = config.block_bytes * (config.objects + 1)
    path = Path(config.path)
    _prepare_file(path, total_bytes)

    factory = device_factory or _default_factory
    device, engine_name = factory(config, total_bytes)
    try:
        if device.size_bytes() < total_bytes:
            raise BenchError(f"device is too small: {device.size_bytes()} < {total_bytes} bytes")
        run = _run_rounds(device, config, clock)
        engine_info: dict[str, Any] = {}
        info = getattr(device, "benchmark_info", None)
        if callable(info):
            engine_info = dict(info())
    finally:
        device.close()

    unit = "batch" if config.backend == "io_uring" else "operation"
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "engine": engine_name,
        "backend": config.backend,
        "pattern": config.pattern,
        "path": config.path,
        "block_bytes": config.block_bytes,
        "alignment": config.alignment,
        "objects": config.objects,
        "warmup_rounds": config.warmup,
        "rounds": config.rounds,
        "batch_size": config.batch_size if config.backend == "io_uring" else 1,
        "queue_depth": config.queue_depth,
        "odirect": config.odirect,
        "seed": config.seed,
        "fixed_buffers": config.fixed_buffers,
        "placement_id": config.placement_id,
        "measurement_unit": unit,
        "verified_round_trips": run["verified"],
        "write_bytes": run["write_bytes"],
        "read_bytes": run["read_bytes"],
        "environment": collect_environment(config.path, backend=config.backend),
        "engine_info": engine_info,
    }
    write_samples = run["write_samples"]
    read_samples = run["read_samples"]
    if write_samples:
        write_seconds = sum(write_samples) / 1e9
        result["write_p50_ns"] = p50(write_samples)
        result["write_p99_ns"] = p99(write_samples)
        result["write_mib_s"] = (
            round(run["write_bytes"] / write_seconds / (1024**2), 2) if write_seconds > 0 else 0.0
        )
    if read_samples:
        read_seconds = sum(read_samples) / 1e9
        result["read_p50_ns"] = p50(read_samples)
        result["read_p99_ns"] = p99(read_samples)
        result["read_mib_s"] = (
            round(run["read_bytes"] / read_seconds / (1024**2), 2) if read_seconds > 0 else 0.0
        )
    return result
