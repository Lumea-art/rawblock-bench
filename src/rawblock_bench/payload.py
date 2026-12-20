"""Deterministic, checksum-verifiable payloads for raw-block round trips."""

from __future__ import annotations

_HEADER_BYTES = 32


def make_payload(round_index: int, index: int, offset: int, block_bytes: int) -> bytes:
    """Return a deterministic payload for one (round, object) pair.

    The 32-byte header names the round, object and offset, so a stale or
    misordered read cannot pass verification. The rest is a filler byte that
    changes per round and object.
    """
    if block_bytes < _HEADER_BYTES:
        raise ValueError(f"block_bytes must be at least {_HEADER_BYTES}")
    header = f"{round_index}:{index}:{offset}".encode()[:_HEADER_BYTES].ljust(_HEADER_BYTES, b"\0")
    fill = bytes([((index * 31 + round_index) % 251) + 1])
    return header + fill * (block_bytes - _HEADER_BYTES)
