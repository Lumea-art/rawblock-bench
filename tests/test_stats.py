from __future__ import annotations

from rawblock_bench.stats import p50, p99


def test_empty_samples() -> None:
    assert p50([]) == 0
    assert p99([]) == 0


def test_p50_and_p99() -> None:
    assert p50([1, 2, 3]) == 2
    assert p50([10, 20, 30, 40]) == 25
    assert p99(list(range(1, 101))) == 100
    assert p99([7]) == 7
