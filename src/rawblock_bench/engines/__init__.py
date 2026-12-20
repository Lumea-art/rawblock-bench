"""Engine selection for the benchmark."""

from __future__ import annotations

from ..errors import BenchError, EngineUnavailable
from .base import RawBlockIO
from .lmcache import lmcache_available, open_lmcache_engine
from .python import PythonPosixEngine

__all__ = [
    "BenchError",
    "EngineUnavailable",
    "RawBlockIO",
    "lmcache_available",
    "open_engine",
]

_BACKENDS = ("posix", "io_uring")
_ENGINES = ("auto", "lmcache", "python")


def open_engine(
    path: str,
    *,
    backend: str = "posix",
    engine: str = "auto",
    odirect: bool = False,
    alignment: int = 4096,
    queue_depth: int = 64,
    fixed_buffer_count: int = 0,
    block_bytes: int = 65536,
    placement_id: int | None = None,
) -> tuple[RawBlockIO, str]:
    """Open the requested engine and return ``(device, engine_name)``.

    ``auto`` prefers the LMCache extension when it is installed (it is the API
    the harness was written against) and otherwise uses the stdlib POSIX engine
    for ``--backend posix``.
    """
    if backend not in _BACKENDS:
        raise BenchError(f"unsupported backend: {backend!r}")
    if engine not in _ENGINES:
        raise BenchError(f"unsupported engine: {engine!r}")

    available = lmcache_available()
    if engine == "lmcache" and not available:
        raise EngineUnavailable(
            "the lmcache engine needs the 'lmcache_rust_raw_block_io' extension; "
            "build it from LMCache's rust/raw_block or use --engine python --backend posix"
        )
    if engine == "python":
        if fixed_buffer_count:
            raise EngineUnavailable("--fixed-buffers is only supported by the lmcache engine")
        if backend != "posix":
            raise EngineUnavailable(
                "the python engine supports only --backend posix; use --engine lmcache for io_uring"
            )
        return PythonPosixEngine(path, odirect=odirect, alignment=alignment), "python"
    if available:
        device = open_lmcache_engine(
            path,
            backend=backend,
            odirect=odirect,
            alignment=alignment,
            queue_depth=queue_depth,
            fixed_buffer_count=fixed_buffer_count,
            block_bytes=block_bytes,
            placement_id=placement_id,
        )
        return device, "lmcache"
    if backend == "io_uring":
        raise EngineUnavailable(
            "io_uring needs the lmcache engine ('lmcache_rust_raw_block_io'); "
            "install it or use --backend posix"
        )
    if fixed_buffer_count:
        raise EngineUnavailable("--fixed-buffers is only supported by the lmcache engine")
    return PythonPosixEngine(path, odirect=odirect, alignment=alignment), "python"
