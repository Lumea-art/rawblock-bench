"""Standalone raw-block I/O benchmark harness."""

from .benchmark import BenchmarkConfig, run_benchmark
from .compare import compare_results
from .engines import open_engine
from .errors import BenchError, EngineUnavailable

__all__ = [
    "BenchError",
    "BenchmarkConfig",
    "compare_results",
    "EngineUnavailable",
    "open_engine",
    "run_benchmark",
]
__version__ = "0.2.0"
