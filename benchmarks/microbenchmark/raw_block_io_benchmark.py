# SPDX-License-Identifier: Apache-2.0
"""Entry point matching the LMCache microbenchmark invocation.

    python benchmarks/microbenchmark/raw_block_io_benchmark.py \
        --path /tmp/rawblock.bin --backend posix --objects 64 --rounds 3 --json

The implementation lives in ``rawblock_bench``; this path is kept so the
harness can be copied into LMCache's ``benchmarks/microbenchmark/`` unchanged.
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from rawblock_bench.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
