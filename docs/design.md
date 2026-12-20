# Design

`rawblock-bench` keeps the microbenchmark from
[LMCache PR #7601](https://github.com/LMCache/LMCache/pull/7601) standalone and
puts an engine seam where the Rust extension used to be hard-coded.

## Layers

```text
cli.py            arguments -> BenchmarkConfig, prints JSON or key: value lines
benchmark.py      workload: payloads, round trips, checksum checks, statistics
engines/          RawBlockIO implementations and engine selection
  base.py         Protocol the workload calls
  lmcache.py      lmcache_rust_raw_block_io.RawBlockDevice (optional)
  python.py       stdlib os.pread / os.pwrite fallback (POSIX only)
```

`engines.base.RawBlockIO` mirrors the subset of
`lmcache_rust_raw_block_io.RawBlockDevice` used by the workload:

- `size_bytes()`
- `pwrite_from_buffer(offset, data, payload_len=None, total_len=None)`
- `pread_into(offset, out, payload_len, total_len=None)`
- `batched_write(offsets, buffers, total_lens) -> batch_id`
- `batched_read(offsets, buffers, total_lens) -> batch_id`
- `wait_iouring(batch_id) -> (ok, errors)`
- `close()`

The LMCache engine opens `RawBlockDevice(path, writable=True,
use_odirect=..., alignment=..., io_engine=backend,
iouring_queue_depth=...)`. The Python engine opens the file with `os.O_RDWR`
(plus `os.O_DIRECT` when asked) and stages O_DIRECT buffers through
page-aligned anonymous `mmap`s so unaligned Python objects do not make the
kernel reject the I/O.

## Workloads

- **posix**: per object, `pwrite_from_buffer` then `pread_into`, each timed with
  `time.perf_counter_ns()`. `measurement_unit` is `operation`.
- **io_uring**: chunks of `--batch-size` objects; `batched_write` +
  `wait_iouring`, then `batched_read` + `wait_iouring`; each batch round trip
  is timed. `measurement_unit` is `batch`.

Every round trip is checksum-verified: the 32-byte payload header carries
`round:index:offset`, and the rest is a deterministic per-object filler. Warmup
rounds are executed but excluded from samples and `verified_round_trips`.

## Result schema

Keep these keys stable when adapting the harness back into LMCache:
`backend`, `engine`, `path`, `block_bytes`, `alignment`, `objects`,
`warmup_rounds`, `rounds`, `batch_size`, `queue_depth`, `odirect`,
`measurement_unit`, `verified_round_trips`, `write_p50_ns`, `write_p99_ns`,
`read_p50_ns`, `read_p99_ns`, `write_mib_s`, `read_mib_s`.

`batch_size` is reported as 1 for `posix` (the unit is one operation).

## Adapting to LMCache

The harness is deliberately standalone: it has no L2 adapter state, no
`MemoryObj`, and no server path. `benchmarks/microbenchmark/raw_block_io_benchmark.py`
keeps the LMCache path so the entry point can be copied back unchanged.

When LMCache's raw-block device/engine split (phase 2a/2b/2c) moves, this harness
is a place to compare the public API before and after without building an adapter
or server. Candidate follow-ups:

1. Add an `io_uring_cmd` engine path (`use_uring_cmd`, `max_data_transfer_size`,
   NVMe namespace character device `/dev/ngXnY`).
2. Wrap LMCache's SPDK engine (`lmcache/v1/distributed/l2_adapters/raw_block/`
   `spdk_io_engine.py`, `spdk_ffi.py`) behind `RawBlockIO`.
3. Exercise `payload_len` / `total_len` padding and placement identifiers.
4. Run the same matrix over engines and devices and diff JSON results for
   regressions.

Non-goals: L2 adapter orchestration, slot headers, checkpointing, recovery —
those stay in LMCache.
