from __future__ import annotations

import pytest

from rawblock_bench.benchmark import BenchmarkConfig, run_benchmark
from rawblock_bench.errors import BenchError


class FakeDevice:
    """In-memory stand-in for RawBlockDevice."""

    def __init__(self, size: int) -> None:
        self._data = bytearray(max(size, 0))
        self._batches: dict[int, list[bool]] = {}
        self._next_batch = 0
        self.closed = False
        self.corrupt_reads = False

    def size_bytes(self) -> int:
        return len(self._data)

    def pwrite_from_buffer(self, offset, data, payload_len=None, total_len=None):
        length = total_len if total_len is not None else len(data)
        self._data[offset : offset + length] = bytes(data)[:length]

    def pread_into(self, offset, out, payload_len, total_len=None):
        length = total_len if total_len is not None else payload_len
        out[:length] = self._data[offset : offset + length]
        if self.corrupt_reads and length:
            out[0] ^= 0xFF

    def batched_write(self, offsets, buffers, total_lens):
        self._next_batch += 1
        for offset, buf, length in zip(offsets, buffers, total_lens, strict=True):
            self._data[offset : offset + length] = bytes(buf)[:length]
        self._batches[self._next_batch] = [True] * len(offsets)
        return self._next_batch

    def batched_read(self, offsets, buffers, total_lens):
        self._next_batch += 1
        for offset, out, length in zip(offsets, buffers, total_lens, strict=True):
            out[:length] = self._data[offset : offset + length]
        self._batches[self._next_batch] = [True] * len(offsets)
        return self._next_batch

    def wait_iouring(self, batch_id):
        return self._batches.pop(batch_id), []

    def close(self):
        self.closed = True


def make_factory(*, corrupt_reads: bool = False, short: bool = False):
    def factory(config, total_bytes):
        device = FakeDevice(total_bytes - (config.block_bytes if short else 0))
        device.corrupt_reads = corrupt_reads
        return device, "fake"

    return factory


def make_config(tmp_path, **overrides) -> BenchmarkConfig:
    parameters = dict(
        path=str(tmp_path / "raw.bin"),
        backend="posix",
        engine="python",
        block_bytes=4096,
        objects=3,
        warmup=0,
        rounds=1,
        batch_size=2,
        queue_depth=8,
        odirect=False,
    )
    parameters.update(overrides)
    return BenchmarkConfig(**parameters)


def test_posix_round_reports_verified_counts(tmp_path) -> None:
    result = run_benchmark(make_config(tmp_path), device_factory=make_factory())
    assert result["backend"] == "posix"
    assert result["engine"] == "fake"
    assert result["measurement_unit"] == "operation"
    assert result["batch_size"] == 1
    assert result["verified_round_trips"] == 3
    assert result["write_p50_ns"] >= 0
    assert result["read_p50_ns"] >= 0
    assert result["write_mib_s"] >= 0
    assert result["read_mib_s"] >= 0


def test_warmup_rounds_are_excluded(tmp_path) -> None:
    result = run_benchmark(
        make_config(tmp_path, warmup=1, rounds=1, objects=2), device_factory=make_factory()
    )
    assert result["verified_round_trips"] == 2
    assert result["warmup_rounds"] == 1


def test_io_uring_counts_every_object_in_a_batch(tmp_path) -> None:
    result = run_benchmark(
        make_config(tmp_path, backend="io_uring", objects=5, batch_size=2),
        device_factory=make_factory(),
    )
    assert result["measurement_unit"] == "batch"
    assert result["batch_size"] == 2
    assert result["verified_round_trips"] == 5


def test_checksum_mismatch_is_reported(tmp_path) -> None:
    with pytest.raises(BenchError, match="checksum mismatch"):
        run_benchmark(make_config(tmp_path), device_factory=make_factory(corrupt_reads=True))


def test_device_too_small_is_reported(tmp_path) -> None:
    with pytest.raises(BenchError, match="too small"):
        run_benchmark(make_config(tmp_path), device_factory=make_factory(short=True))


@pytest.mark.parametrize(
    "overrides",
    [
        {"block_bytes": 1000},
        {"objects": 0},
        {"rounds": 0},
        {"batch_size": 0},
        {"warmup": -1},
        {"queue_depth": 0},
        {"alignment": 0},
        {"backend": "nope"},
        {"engine": "nope"},
    ],
)
def test_invalid_config_is_rejected(tmp_path, overrides) -> None:
    with pytest.raises(BenchError):
        run_benchmark(make_config(tmp_path, **overrides), device_factory=make_factory())
