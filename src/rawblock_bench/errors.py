"""Errors reported by the benchmark."""


class BenchError(RuntimeError):
    """A benchmark run failed in a way the user can act on."""


class EngineUnavailable(BenchError):
    """The requested I/O engine or mode is not available in this environment."""
