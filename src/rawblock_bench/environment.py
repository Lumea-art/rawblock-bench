"""Environment fingerprint recorded with every result."""

from __future__ import annotations

import os
import platform
import re
import stat

_OCTAL_ESCAPE = re.compile(r"\\([0-7]{3})")


def _unescape_mount(value: str) -> str:
    return _OCTAL_ESCAPE.sub(lambda match: chr(int(match.group(1), 8)), value)


def filesystem_type(path: str) -> str:
    """Filesystem type of the filesystem holding ``path``, from /proc/self/mounts."""
    absolute = os.path.abspath(path)
    best = ""
    found = "unknown"
    try:
        with open("/proc/self/mounts", encoding="utf-8") as handle:
            for line in handle:
                fields = line.split()
                if len(fields) < 3:
                    continue
                mountpoint = _unescape_mount(fields[1])
                prefix = mountpoint.rstrip("/")
                if mountpoint == "/":
                    matches = absolute.startswith("/")
                else:
                    matches = absolute == mountpoint or absolute.startswith(prefix + "/")
                if matches and len(mountpoint) >= len(best):
                    best = mountpoint
                    found = fields[2]
    except OSError:
        return "unknown"
    return found


def device_type(path: str) -> str:
    """What kind of thing ``path`` is: regular file, block device, character device…"""
    try:
        mode = os.stat(path).st_mode
    except OSError:
        return "missing"
    if stat.S_ISREG(mode):
        return "regular_file"
    if stat.S_ISBLK(mode):
        return "block_device"
    if stat.S_ISCHR(mode):
        return "character_device"
    return "other"


def kernel_version() -> tuple[int, ...] | None:
    match = re.match(r"(\d+)\.(\d+)", platform.release())
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)))


def io_uring_ring_kind() -> str:
    """Large-SQE ring only exists on Linux >= 5.19; LMCache falls back below that."""
    version = kernel_version()
    if version is None:
        return "unknown"
    return "big" if version >= (5, 19) else "standard"


def collect_environment(path: str, *, backend: str = "posix") -> dict[str, str]:
    env = {
        "python": platform.python_version(),
        "system": platform.system(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "fs_type": filesystem_type(path),
        "device_type": device_type(path),
    }
    if backend == "io_uring":
        env["io_uring_ring"] = io_uring_ring_kind()
    return env
