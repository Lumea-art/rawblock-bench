"""Latency summary helpers."""

from __future__ import annotations

import statistics
from collections.abc import Sequence


def p50(samples: Sequence[int]) -> int:
    """Median of the recorded samples, or 0 when there are none."""
    return int(statistics.median(samples)) if samples else 0


def p99(samples: Sequence[int]) -> int:
    """The nearest-rank 99th percentile, or 0 when there are none."""
    if not samples:
        return 0
    ordered = sorted(samples)
    return ordered[min(len(ordered) - 1, int(len(ordered) * 0.99))]
