from __future__ import annotations

import os

import pytest

from rawblock_bench.engines.python import PythonPosixEngine
from rawblock_bench.errors import BenchError, EngineUnavailable


def make_file(tmp_path, size: int):
    path = tmp_path / "blk.bin"
    with path.open("wb") as handle:
        handle.truncate(size)
    return path


def test_round_trip(tmp_path) -> None:
    path = make_file(tmp_path, 4096 * 3)
    engine = PythonPosixEngine(str(path))
    try:
        assert engine.size_bytes() == 4096 * 3
        payload = bytes(range(256)) * 16
        engine.pwrite_from_buffer(4096, payload, 4096, 4096)
        out = bytearray(4096)
        engine.pread_into(4096, out, 4096, 4096)
        assert bytes(out) == payload
    finally:
        engine.close()


def test_short_io_is_reported(tmp_path) -> None:
    path = make_file(tmp_path, 4096)
    engine = PythonPosixEngine(str(path))
    try:
        engine.pread_into(0, bytearray(4096), 4096, 4096)
        with pytest.raises(BenchError, match="short read"):
            engine.pread_into(4096, bytearray(4096), 4096, 4096)
    finally:
        engine.close()


def test_batching_is_rejected(tmp_path) -> None:
    engine = PythonPosixEngine(str(make_file(tmp_path, 4096)))
    try:
        with pytest.raises(EngineUnavailable, match="posix"):
            engine.batched_write([0], [b"\0" * 4096], [4096])
    finally:
        engine.close()


def test_auto_engine_falls_back_to_python(tmp_path, monkeypatch) -> None:
    import rawblock_bench.engines as engines

    path = make_file(tmp_path, 4096)
    monkeypatch.setattr(engines, "lmcache_available", lambda: False)
    device, name = engines.open_engine(str(path), backend="posix", engine="auto")
    device.close()
    assert name == "python"
    with pytest.raises(EngineUnavailable):
        engines.open_engine(str(path), backend="io_uring", engine="auto")
    with pytest.raises(EngineUnavailable):
        engines.open_engine(str(path), backend="io_uring", engine="python")


@pytest.mark.skipif(not hasattr(os, "O_DIRECT"), reason="O_DIRECT is Linux-only")
def test_odirect_round_trip(tmp_path) -> None:
    path = make_file(tmp_path, 4096 * 2)
    try:
        engine = PythonPosixEngine(str(path), odirect=True)
    except OSError as exc:
        pytest.skip(f"O_DIRECT is not supported here: {exc}")
    try:
        payload = b"\x5a" * 4096
        engine.pwrite_from_buffer(0, payload, 4096, 4096)
        out = bytearray(4096)
        engine.pread_into(0, out, 4096, 4096)
        assert bytes(out) == payload
        with pytest.raises(BenchError, match="aligned"):
            engine.pwrite_from_buffer(1, payload, 4096, 4096)
    finally:
        engine.close()
