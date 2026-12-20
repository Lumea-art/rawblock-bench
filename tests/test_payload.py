from __future__ import annotations

import pytest

from rawblock_bench.payload import make_payload


def test_payload_is_deterministic_and_block_sized() -> None:
    first = make_payload(2, 5, 4096, 4096)
    assert len(first) == 4096
    assert first == make_payload(2, 5, 4096, 4096)
    assert first.startswith(b"2:5:4096")
    assert first != make_payload(2, 6, 4096, 4096)
    assert first != make_payload(3, 5, 4096, 4096)


def test_payload_requires_a_whole_header() -> None:
    with pytest.raises(ValueError):
        make_payload(0, 0, 0, 16)
