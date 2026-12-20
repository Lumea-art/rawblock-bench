from __future__ import annotations

from rawblock_bench.engines.lmcache import LmcacheEngine


class StubDevice:
    """Stand-in for RawBlockDevice that records the optional LMCache paths."""

    def __init__(self) -> None:
        self.registered: tuple[list[int], list[int]] | None = None
        self.placement_ids: list[int] | None = None
        self.closed = False
        self.data = bytearray(4096 * 4)

    def register_fixed_buffers(self, pointers: list[int], sizes: list[int]) -> None:
        self.registered = (pointers, sizes)

    def fixed_buffer_status(self) -> tuple[bool, int]:
        if self.registered is None:
            return False, 0
        return True, sum(self.registered[1])

    def batched_write(self, offsets, buffers, total_lens, placement_ids=None, payload_lens=None):
        self.placement_ids = placement_ids
        for offset, buf, length in zip(offsets, buffers, total_lens, strict=True):
            self.data[offset : offset + length] = bytes(buf)[:length]
        return 1

    def batched_read(self, offsets, buffers, total_lens):
        for offset, out, length in zip(offsets, buffers, total_lens, strict=True):
            out[:length] = self.data[offset : offset + length]
        return 2

    def wait_iouring(self, batch_id):
        return [True], []

    def size_bytes(self) -> int:
        return len(self.data)

    def close(self) -> None:
        self.closed = True


def test_fixed_buffers_are_registered_and_reported() -> None:
    stub = StubDevice()
    engine = LmcacheEngine(stub, fixed_buffer_count=2, block_bytes=4096, alignment=4096)
    try:
        assert stub.registered is not None
        pointers, sizes = stub.registered
        assert len(pointers) == 2
        assert sizes == [4096, 4096]
        assert engine.benchmark_info()["fixed_buffers"] == {
            "registered": True,
            "registered_bytes": 8192,
            "buffers": 2,
        }
        view = engine.fixed_buffer(0)
        view[:4] = b"abcd"
    finally:
        engine.close()
    assert stub.closed is True


def test_placement_id_is_passed_to_batched_write() -> None:
    stub = StubDevice()
    engine = LmcacheEngine(stub, placement_id=7)
    try:
        engine.batched_write([0, 4096], [b"a" * 4096, b"b" * 4096], [4096, 4096])
        assert stub.placement_ids == [7, 7]
        assert engine.benchmark_info() == {"placement_id": 7}
    finally:
        engine.close()


def test_without_options_info_is_empty() -> None:
    engine = LmcacheEngine(StubDevice())
    try:
        assert engine.benchmark_info() == {}
    finally:
        engine.close()
