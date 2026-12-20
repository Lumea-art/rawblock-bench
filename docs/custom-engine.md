# Writing a custom engine

The `RawBlockIO` protocol is the minimal interface for offset-based block I/O.
Any storage system that can read and write at byte offsets can be adapted by
implementing these 7 methods (LMCache's `RawBlockDevice` happens to implement
them natively):

```python
from collections.abc import Sequence
from typing import Protocol, runtime_checkable


@runtime_checkable
class RawBlockIO(Protocol):
    def size_bytes(self) -> int: ...
    def pwrite_from_buffer(
        self, offset: int, data, payload_len: int | None = None, total_len: int | None = None
    ) -> None: ...
    def pread_into(
        self, offset: int, out, payload_len: int, total_len: int | None = None
    ) -> None: ...
    def batched_write(self, offsets: Sequence[int], buffers, total_lens) -> int: ...
    def batched_read(self, offsets: Sequence[int], buffers, total_lens) -> int: ...
    def wait_iouring(self, batch_id: int) -> tuple[Sequence[bool], Sequence[tuple[int, str]]]: ...
    def close(self) -> None: ...
```

`batched_*` / `wait_iouring` only need to do something when the engine
advertises batching (use `--backend io_uring`); a POSIX-only engine can raise
for them, like `rawblock_bench.engines.python.PythonPosixEngine`.

## Example: a ~20-line SPDK-like adapter

Suppose a native library exposes `open`, `read_at`, `write_at` and `close`.
The adapter is just a translation:

```python
from rawblock_bench.errors import EngineUnavailable


class MySpdkDevice:
    """Adapt a native block device to the RawBlockIO protocol."""

    def __init__(self, path: str, *, block_bytes: int = 0) -> None:
        self._handle = my_spdk.open(path)  # your native open
        self._size = my_spdk.size(self._handle)

    def size_bytes(self) -> int:
        return self._size

    def pwrite_from_buffer(self, offset, data, payload_len=None, total_len=None):
        my_spdk.write_at(self._handle, offset, memoryview(data)[: total_len or len(data)])

    def pread_into(self, offset, out, payload_len, total_len=None):
        length = total_len or payload_len
        view = memoryview(out)
        view[:length] = my_spdk.read_at(self._handle, offset, length)

    def batched_write(self, offsets, buffers, total_lens):
        raise EngineUnavailable("this engine has no batch path")

    def batched_read(self, offsets, buffers, total_lens):
        raise EngineUnavailable("this engine has no batch path")

    def wait_iouring(self, batch_id):
        raise EngineUnavailable("this engine has no batch path")

    def close(self):
        my_spdk.close(self._handle)
```

## Running it

Two ways, depending on whether the engine is built into the package or used
from a script:

1. **From Python**: pass a `device_factory` to `run_benchmark`. The factory
   receives the `BenchmarkConfig` and the total bytes needed, and returns
   `(device, engine_name)`:

   ```python
   from rawblock_bench.benchmark import BenchmarkConfig, run_benchmark

   config = BenchmarkConfig(path="/dev/my-nvme0", backend="posix", engine="auto")
   result = run_benchmark(
       config,
       device_factory=lambda cfg, total: (MySpdkDevice(cfg.path), "my-spdk"),
   )
   print(result)
   ```

   The harness still creates/truncates regular files and calls `close()`; keep
   the adapter idempotent.

2. **In the CLI**: add a branch to `open_engine` in
   `rawblock_bench/engines/__init__.py` and a choice to `--engine`, then open
   the device there.

If the engine has a fixed-buffer path, expose `fixed_buffer(slot)` returning a
writable buffer view and `benchmark_info()` returning a dict; that is optional
and only used with `--fixed-buffers` (currently the LMCache engine).
