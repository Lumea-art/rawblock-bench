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
) -> tuple[RawBlockIO, str]:
    """Open the requested engine and return ``(device, engine_name)``.

    ``auto`` prefers the LMCache extension, since that is the API the harness
    was written against, and falls back to the stdlib POSIX engine only for
    ``--backend posix``.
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
        )
        return device, "lmcache"
    if backend == "io_uring":
        raise EngineUnavailable(
            "io_uring needs the lmcache engine ('lmcache_rust_raw_block_io'); "
            "install it or use --backend posix"
        )
    return PythonPosixEngine(path, odirect=odirect, alignment=alignment), "python"
