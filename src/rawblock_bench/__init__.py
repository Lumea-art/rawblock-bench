"""Standalone raw-block I/O benchmark harness."""

from .benchmark import BenchmarkConfig, run_benchmark
from .engines import open_engine
from .errors import BenchError, EngineUnavailable

__all__ = [
    "BenchError",
    "BenchmarkConfig",
    "EngineUnavailable",
    "open_engine",
    "run_benchmark",
]
__version__ = "0.1.0"
