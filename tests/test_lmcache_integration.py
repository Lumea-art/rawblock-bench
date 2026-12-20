"""Optional tests that exercise the real LMCache raw-block extension.

They are skipped unless ``lmcache_rust_raw_block_io`` is importable.
"""

from __future__ import annotations

import pytest

from rawblock_bench.benchmark import BenchmarkConfig, run_benchmark

pytest.importorskip("lmcache_rust_raw_block_io")


def _config(tmp_path, **overrides):
    parameters = dict(
        path=str(tmp_path / "raw.bin"),
        engine="lmcache",
        backend="posix",
        block_bytes=4096,
        objects=4,
        warmup=0,
        rounds=1,
        batch_size=2,
        queue_depth=16,
    )
    parameters.update(overrides)
    return BenchmarkConfig(**parameters)


def test_lmcache_posix_roundtrip(tmp_path) -> None:
    result = run_benchmark(_config(tmp_path))
    assert result["engine"] == "lmcache"
    assert result["verified_round_trips"] == 4


def test_lmcache_io_uring_and_fixed_buffers(tmp_path) -> None:
    try:
        result = run_benchmark(_config(tmp_path, backend="io_uring", fixed_buffers=True))
    except OSError as exc:
        pytest.skip(f"io_uring is not available here: {exc}")
    assert result["engine"] == "lmcache"
    assert result["verified_round_trips"] == 4
    assert result["engine_info"]["fixed_buffers"]["registered"] is True
    assert result["engine_info"]["fixed_buffers"]["registered_bytes"] == 2 * 4096
