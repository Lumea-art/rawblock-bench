from __future__ import annotations

from rawblock_bench.environment import (
    collect_environment,
    device_type,
    filesystem_type,
    io_uring_ring_kind,
)


def test_collect_environment(tmp_path) -> None:
    path = tmp_path / "blk.bin"
    path.write_bytes(b"")
    env = collect_environment(str(path))
    for key in ("python", "system", "kernel", "machine", "fs_type", "device_type"):
        assert key in env and env[key]
    assert env["device_type"] == "regular_file"
    assert "io_uring_ring" not in env
    env_uring = collect_environment(str(path), backend="io_uring")
    assert env_uring["io_uring_ring"] in ("big", "standard", "unknown")


def test_device_type_missing(tmp_path) -> None:
    assert device_type(str(tmp_path / "missing")) == "missing"


def test_filesystem_type_of_root() -> None:
    assert filesystem_type("/") != ""


def test_ring_kind_is_string() -> None:
    assert io_uring_ring_kind() in ("big", "standard", "unknown")
