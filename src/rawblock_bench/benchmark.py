"""The raw-block workload and its result schema.

Kept intentionally standalone: no LMCache state, no Python ``MemoryObj`` and no
server path, so the same harness runs against the LMCache Rust extension or a
plain POSIX engine and stays useful as a regression tool.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .engines import RawBlockIO, open_engine
from .errors import BenchError
from .payload import make_payload
from .stats import p50, p99

ALIGNMENT = 4096
BACKENDS = ("posix", "io_uring")
ENGINES = ("auto", "lmcache", "python")
DeviceFactory = Callable[["BenchmarkConfig", int], tuple[RawBlockIO, str]]


@dataclass(frozen=True)
class BenchmarkConfig:
    """One benchmark run."""

    path: str
    backend: str = "posix"
    engine: str = "auto"
    block_bytes: int = 64 * 1024
    objects: int = 64
    warmup: int = 1
    rounds: int = 3
    batch_size: int = 16
    queue_depth: int = 64
    odirect: bool = False
    alignment: int = ALIGNMENT

    def validate(self) -> None:
        if self.backend not in BACKENDS:
            raise BenchError(f"--backend must be one of {', '.join(BACKENDS)}")
        if self.engine not in ENGINES:
            raise BenchError(f"--engine must be one of {', '.join(ENGINES)}")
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


def _prepare_file(path: Path, total_bytes: int) -> None:
    """Create or resize a regular file; never truncate a block/char device."""
    if path.exists() and not path.is_file():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.truncate(total_bytes)


def _run_posix(
    device: RawBlockIO, config: BenchmarkConfig, clock: Callable[[], int]
) -> tuple[list[int], list[int], int]:
    write_samples: list[int] = []
    read_samples: list[int] = []
    verified = 0
    for round_index in range(config.warmup + config.rounds):
        measured = round_index >= config.warmup
        for index in range(config.objects):
            offset = (index + 1) * config.block_bytes
            payload = make_payload(round_index, index, offset, config.block_bytes)
            start = clock()
            device.pwrite_from_buffer(offset, payload, config.block_bytes, config.block_bytes)
            write_done = clock()
            if measured:
                write_samples.append(write_done - start)
            out = bytearray(config.block_bytes)
            start = clock()
            device.pread_into(offset, out, config.block_bytes, config.block_bytes)
            read_done = clock()
            if measured:
                read_samples.append(read_done - start)
            if bytes(out) != payload:
                raise BenchError(f"checksum mismatch at offset {offset}")
            if measured:
                verified += 1
    return write_samples, read_samples, verified


def _run_uring(
    device: RawBlockIO, config: BenchmarkConfig, clock: Callable[[], int]
) -> tuple[list[int], list[int], int]:
    write_samples: list[int] = []
    read_samples: list[int] = []
    verified = 0
    for round_index in range(config.warmup + config.rounds):
        measured = round_index >= config.warmup
        for batch_start in range(0, config.objects, config.batch_size):
            batch_end = min(batch_start + config.batch_size, config.objects)
            indexes = range(batch_start, batch_end)
            offsets = [(index + 1) * config.block_bytes for index in indexes]
            payloads = [
                make_payload(
                    round_index, index, (index + 1) * config.block_bytes, config.block_bytes
                )
                for index in indexes
            ]
            lengths = [config.block_bytes] * len(offsets)

            start = clock()
            batch_id = device.batched_write(offsets, payloads, lengths)
            ok, errors = device.wait_iouring(batch_id)
            write_done = clock()
            if measured:
                write_samples.append(write_done - start)
            if errors or not all(ok):
                raise BenchError(f"io_uring write failed: {errors}")

            outputs = [bytearray(config.block_bytes) for _ in offsets]
            start = clock()
            batch_id = device.batched_read(offsets, outputs, lengths)
            ok, errors = device.wait_iouring(batch_id)
            read_done = clock()
            if measured:
                read_samples.append(read_done - start)
            if errors or not all(ok):
                raise BenchError(f"io_uring read failed: {errors}")
            for payload, out in zip(payloads, outputs, strict=True):
                if bytes(out) != payload:
                    raise BenchError("checksum mismatch in io_uring batch")
            if measured:
                verified += len(offsets)
    return write_samples, read_samples, verified


def _default_factory(config: BenchmarkConfig, total_bytes: int) -> tuple[RawBlockIO, str]:
    return open_engine(
        config.path,
        backend=config.backend,
        engine=config.engine,
        odirect=config.odirect,
        alignment=config.alignment,
        queue_depth=config.queue_depth,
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
        if config.backend == "io_uring":
            write_samples, read_samples, verified = _run_uring(device, config, clock)
            unit = "batch"
        else:
            write_samples, read_samples, verified = _run_posix(device, config, clock)
            unit = "operation"
    finally:
        device.close()

    write_seconds = sum(write_samples) / 1e9
    read_seconds = sum(read_samples) / 1e9
    bytes_moved = verified * config.block_bytes
    return {
        "backend": config.backend,
        "engine": engine_name,
        "path": config.path,
        "block_bytes": config.block_bytes,
        "alignment": config.alignment,
        "objects": config.objects,
        "warmup_rounds": config.warmup,
        "rounds": config.rounds,
        "batch_size": config.batch_size if config.backend == "io_uring" else 1,
        "queue_depth": config.queue_depth,
        "odirect": config.odirect,
        "measurement_unit": unit,
        "verified_round_trips": verified,
        "write_p50_ns": p50(write_samples),
        "write_p99_ns": p99(write_samples),
        "read_p50_ns": p50(read_samples),
        "read_p99_ns": p99(read_samples),
        "write_mib_s": (
            round(bytes_moved / write_seconds / (1024**2), 2) if write_seconds > 0 else 0.0
        ),
        "read_mib_s": (
            round(bytes_moved / read_seconds / (1024**2), 2) if read_seconds > 0 else 0.0
        ),
    }
