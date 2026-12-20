"""Optional engine backed by LMCache's Rust raw-block extension."""

from __future__ import annotations

import importlib
import importlib.util
from typing import Any

from ..errors import EngineUnavailable

MODULE_NAME = "lmcache_rust_raw_block_io"


def lmcache_available() -> bool:
    """True when the LMCache raw-block extension can be imported."""
    return importlib.util.find_spec(MODULE_NAME) is not None


def open_lmcache_engine(
    path: str,
    *,
    backend: str,
    odirect: bool,
    alignment: int,
    queue_depth: int,
) -> Any:
    """Open an ``lmcache_rust_raw_block_io.RawBlockDevice`` lazily."""
    if not lmcache_available():
        raise EngineUnavailable(
            "the lmcache engine needs the 'lmcache_rust_raw_block_io' extension; "
            "build it from LMCache's rust/raw_block or use --engine python --backend posix"
        )
    module = importlib.import_module(MODULE_NAME)
    return module.RawBlockDevice(
        path,
        writable=True,
        use_odirect=odirect,
        alignment=alignment,
        io_engine=backend,
        iouring_queue_depth=queue_depth,
    )
