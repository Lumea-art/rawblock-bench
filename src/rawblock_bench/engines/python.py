"""Stdlib-only POSIX engine for environments without the LMCache extension."""

from __future__ import annotations

import mmap
import os
from collections.abc import Sequence

from ..errors import BenchError, EngineUnavailable


class PythonPosixEngine:
    """Synchronous os.pread/os.pwrite engine; there is no io_uring support.

    When O_DIRECT is requested, buffers are staged through page-aligned
    anonymous mmaps so Python's unaligned buffers do not make the kernel
    reject the I/O.
    """

    def __init__(self, path: str, *, odirect: bool = False, alignment: int = 4096) -> None:
        if alignment <= 0 or alignment & (alignment - 1):
            raise BenchError("alignment must be a positive power of two")
        if odirect and not hasattr(os, "O_DIRECT"):
            raise EngineUnavailable("O_DIRECT is not available on this platform")
        flags = os.O_RDWR | (os.O_DIRECT if odirect else 0)
        self._fd = os.open(path, flags)
        self._odirect = odirect
        self._alignment = alignment

    def size_bytes(self) -> int:
        return os.fstat(self._fd).st_size

    def _check_aligned(self, offset: int, length: int) -> None:
        if offset % self._alignment or length % self._alignment:
            raise BenchError(f"O_DIRECT needs offset and length aligned to {self._alignment} bytes")

    def pwrite_from_buffer(
        self,
        offset: int,
        data: bytes | bytearray | memoryview,
        payload_len: int | None = None,
        total_len: int | None = None,
    ) -> None:
        view = memoryview(data)
        length = total_len if total_len is not None else len(view)
        if length > len(view):
            raise BenchError("total_len exceeds the payload buffer")
        if self._odirect:
            self._check_aligned(offset, length)
            buf = mmap.mmap(-1, length)
            try:
                staged = memoryview(buf)
                try:
                    staged[:length] = view[:length]
                    written = os.pwrite(self._fd, staged, offset)
                finally:
                    staged.release()
            finally:
                buf.close()
        else:
            written = os.pwrite(self._fd, view[:length], offset)
        if written != length:
            raise BenchError(f"short write: {written} of {length} bytes")

    def pread_into(
        self,
        offset: int,
        out: bytearray | memoryview,
        payload_len: int,
        total_len: int | None = None,
    ) -> None:
        view = memoryview(out)
        length = total_len if total_len is not None else payload_len
        if length > len(view):
            raise BenchError("total_len exceeds the output buffer")
        if self._odirect:
            self._check_aligned(offset, length)
            buf = mmap.mmap(-1, length)
            try:
                staged = memoryview(buf)
                try:
                    got = os.preadv(self._fd, [staged], offset)
                    if got != length:
                        raise BenchError(f"short read: {got} of {length} bytes")
                    view[:length] = staged
                finally:
                    staged.release()
            finally:
                buf.close()
        else:
            data = os.pread(self._fd, length, offset)
            if len(data) != length:
                raise BenchError(f"short read: {len(data)} of {length} bytes")
            view[:length] = data

    def batched_write(
        self,
        offsets: Sequence[int],
        buffers: Sequence[bytes | bytearray | memoryview],
        total_lens: Sequence[int],
    ) -> int:
        raise EngineUnavailable("the python engine supports only --backend posix")

    def batched_read(
        self,
        offsets: Sequence[int],
        buffers: Sequence[bytearray | memoryview],
        total_lens: Sequence[int],
    ) -> int:
        raise EngineUnavailable("the python engine supports only --backend posix")

    def wait_iouring(self, batch_id: int) -> tuple[Sequence[bool], Sequence[tuple[int, str]]]:
        raise EngineUnavailable("the python engine supports only --backend posix")

    def close(self) -> None:
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1
