"""Engine backed by LMCache's Rust raw-block extension.

The extension is optional; ``auto`` falls back to the stdlib POSIX engine when
it is not installed. ``LmcacheEngine`` wraps ``RawBlockDevice`` to add the
optional LMCache-specific paths this harness exposes: fixed-buffer registration
for the zero-copy io_uring path and NVMe FDP placement hints.
"""

from __future__ import annotations

import ctypes
import importlib
import importlib.util
import mmap
from collections.abc import Sequence
from typing import Any

from ..errors import EngineUnavailable

MODULE_NAME = "lmcache_rust_raw_block_io"


def lmcache_available() -> bool:
    """True when the LMCache raw-block extension can be imported."""
    return importlib.util.find_spec(MODULE_NAME) is not None


class LmcacheEngine:
    """RawBlockDevice proxy with optional fixed buffers and placement ids."""

    def __init__(
        self,
        device: Any,
        *,
        placement_id: int | None = None,
        fixed_buffer_count: int = 0,
        block_bytes: int = 0,
        alignment: int = 4096,
    ) -> None:
        self._device = device
        self._placement_id = placement_id
        self._fixed_mmaps: list[mmap.mmap] = []
        self._fixed_views: list[memoryview] = []
        if fixed_buffer_count:
            if block_bytes <= 0 or block_bytes % alignment:
                raise ValueError("fixed buffers need a block size aligned to the buffer alignment")
            for _ in range(fixed_buffer_count):
                buf = mmap.mmap(-1, block_bytes)
                self._fixed_mmaps.append(buf)
                self._fixed_views.append(memoryview(buf))
            pointers = [
                ctypes.addressof(ctypes.c_char.from_buffer(buf)) for buf in self._fixed_mmaps
            ]
            sizes = [block_bytes] * len(self._fixed_mmaps)
            try:
                self._device.register_fixed_buffers(pointers, sizes)
            except Exception:
                self._release_fixed_buffers()
                raise

    def _release_fixed_buffers(self) -> None:
        for view in self._fixed_views:
            view.release()
        self._fixed_views.clear()
        for buf in self._fixed_mmaps:
            buf.close()
        self._fixed_mmaps.clear()

    def size_bytes(self) -> int:
        return self._device.size_bytes()

    def pwrite_from_buffer(
        self,
        offset: int,
        data: bytes | bytearray | memoryview,
        payload_len: int | None = None,
        total_len: int | None = None,
    ) -> None:
        self._device.pwrite_from_buffer(offset, data, payload_len, total_len)

    def pread_into(
        self,
        offset: int,
        out: bytearray | memoryview,
        payload_len: int,
        total_len: int | None = None,
    ) -> None:
        self._device.pread_into(offset, out, payload_len, total_len)

    def batched_write(
        self,
        offsets: Sequence[int],
        buffers: Sequence[bytes | bytearray | memoryview],
        total_lens: Sequence[int],
    ) -> int:
        placement_ids = None
        if self._placement_id is not None:
            placement_ids = [self._placement_id] * len(offsets)
        return self._device.batched_write(offsets, buffers, total_lens, placement_ids=placement_ids)

    def batched_read(
        self,
        offsets: Sequence[int],
        buffers: Sequence[bytearray | memoryview],
        total_lens: Sequence[int],
    ) -> int:
        return self._device.batched_read(offsets, buffers, total_lens)

    def wait_iouring(self, batch_id: int) -> tuple[Sequence[bool], Sequence[tuple[int, str]]]:
        return self._device.wait_iouring(batch_id)

    def fixed_buffer(self, slot: int) -> memoryview:
        """A registered buffer, used by the workload when --fixed-buffers is set."""
        return self._fixed_views[slot]

    def benchmark_info(self) -> dict[str, Any]:
        info: dict[str, Any] = {}
        if self._fixed_views:
            registered, registered_bytes = self._device.fixed_buffer_status()
            info["fixed_buffers"] = {
                "registered": bool(registered),
                "registered_bytes": int(registered_bytes),
                "buffers": len(self._fixed_views),
            }
        if self._placement_id is not None:
            info["placement_id"] = self._placement_id
        return info

    def close(self) -> None:
        try:
            self._device.close()
        finally:
            self._release_fixed_buffers()


def open_lmcache_engine(
    path: str,
    *,
    backend: str,
    odirect: bool,
    alignment: int,
    queue_depth: int,
    fixed_buffer_count: int = 0,
    block_bytes: int = 0,
    placement_id: int | None = None,
) -> LmcacheEngine:
    """Open an ``lmcache_rust_raw_block_io.RawBlockDevice`` lazily."""
    if not lmcache_available():
        raise EngineUnavailable(
            "the lmcache engine needs the 'lmcache_rust_raw_block_io' extension; "
            "build it from LMCache's rust/raw_block or use --engine python --backend posix"
        )
    module = importlib.import_module(MODULE_NAME)
    device = module.RawBlockDevice(
        path,
        writable=True,
        use_odirect=odirect,
        alignment=alignment,
        io_engine=backend,
        iouring_queue_depth=queue_depth,
    )
    try:
        return LmcacheEngine(
            device,
            placement_id=placement_id,
            fixed_buffer_count=fixed_buffer_count,
            block_bytes=block_bytes,
            alignment=alignment,
        )
    except Exception:
        device.close()
        raise
