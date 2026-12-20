"""The raw-block device surface the benchmark drives.

It mirrors the subset of ``lmcache_rust_raw_block_io.RawBlockDevice`` that the
harness uses, so a new engine only has to satisfy these methods.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable


@runtime_checkable
class RawBlockIO(Protocol):
    """Methods the workload calls on an opened raw-block device."""

    def size_bytes(self) -> int: ...

    def pwrite_from_buffer(
        self,
        offset: int,
        data: bytes | bytearray | memoryview,
        payload_len: int | None = None,
        total_len: int | None = None,
    ) -> None: ...

    def pread_into(
        self,
        offset: int,
        out: bytearray | memoryview,
        payload_len: int,
        total_len: int | None = None,
    ) -> None: ...

    def batched_write(
        self,
        offsets: Sequence[int],
        buffers: Sequence[bytes | bytearray | memoryview],
        total_lens: Sequence[int],
    ) -> int: ...

    def batched_read(
        self,
        offsets: Sequence[int],
        buffers: Sequence[bytearray | memoryview],
        total_lens: Sequence[int],
    ) -> int: ...

    def wait_iouring(self, batch_id: int) -> tuple[Sequence[bool], Sequence[tuple[int, str]]]: ...

    def close(self) -> None: ...
