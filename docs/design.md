# Design

`rawblock-bench` is a checksummed raw-block I/O benchmark with pluggable
engines. It started as the standalone harness in
[LMCache PR #7601](https://github.com/LMCache/LMCache/pull/7601); that origin is
an implementation detail now, not the project's boundary.

## Layers

```text
cli.py            run flags -> BenchmarkConfig; `compare` subcommand -> gate
benchmark.py      pattern planning, timed actions, checksum verification, result schema
environment.py    kernel / fs_type / device_type / io_uring ring fingerprint
compare.py        two results -> metric deltas, warnings, regression verdict
engines/          RawBlockIO implementations and engine selection
  base.py         Protocol the workload calls (mirrors LMCache RawBlockDevice)
  lmcache.py      lmcache_rust_raw_block_io.RawBlockDevice wrapper (optional)
  python.py       stdlib os.pread / os.pwrite fallback (POSIX only)
```

## The RawBlockIO protocol

The protocol is the minimal interface for offset-based block I/O. It mirrors
the subset of `lmcache_rust_raw_block_io.RawBlockDevice` used by the workload:

- `size_bytes()`
- `pwrite_from_buffer(offset, data, payload_len=None, total_len=None)`
- `pread_into(offset, out, payload_len, total_len=None)`
- `batched_write(offsets, buffers, total_lens) -> batch_id`
- `batched_read(offsets, buffers, total_lens) -> batch_id`
- `wait_iouring(batch_id) -> (ok, errors)`
- `close()`

Any storage system that can read and write at byte offsets can be adapted by
implementing these methods (see [custom-engine.md](custom-engine.md)). The
protocol shape stays fixed; LMCache's `RawBlockDevice` satisfies it natively.

Optional capabilities, discovered by duck typing and not required by the
protocol:

- `fixed_buffer(slot)` returns a registered buffer view; `benchmark_info()`
  returns engine details for the JSON result. Used by `--fixed-buffers` with the
  LMCache engine.
- `--placement-id` is applied inside the LMCache wrapper (batched writes).

## Patterns and timing

`plan_round(config, round_index)` produces three action lists per round:

- `seed`: untimed writes that lay down the round's payloads (seq-read,
  rand-read, mixed);
- `measured`: actions timed with `time.perf_counter_ns()` (when not a warmup
  round) and included in statistics;
- `verify`: untimed read-backs used to verify writes (seq-write).

Each action is `write` or `read` over one or more object indexes. For `posix`
the unit is one object; for `io_uring` consecutive actions are grouped up to
`--batch-size` objects and each cycle is one `batched_*` + `wait_iouring` round
trip (`measurement_unit: "batch"`).

| pattern | seed | measured | verify | notes |
| --- | --- | --- | --- | --- |
| `roundtrip` | - | write, read per group | - | default; immediate read-back |
| `write-read` | - | all writes, then all reads | - | reads are not just-written-page-cache-hot when data > RAM |
| `seq-write` | - | all writes | all reads | read-back outside the timed region verifies the writes |
| `seq-read` | all writes | all reads | - | seed is untimed; only reads are measured |
| `rand-read` | all writes | reads in seeded shuffled order | - | deterministic per `--seed` + round |
| `mixed` | all writes | seeded 30% writes / 70% reads | - | write/read bytes counted separately |

Every read (measured or untimed) is checked against
`make_payload(round, index, offset, block_bytes)` and a mismatch raises. Warmup
rounds execute fully but contribute nothing to samples or
`verified_round_trips`.

Payloads: a 32-byte header `round:index:offset` plus a deterministic per-object
filler. Verifying reads regenerates the payload, so the harness stores no data
for verification.

## Environment fingerprint and compare

Each result includes `schema_version` (1) and `environment`: `python`, `system`,
`kernel`, `machine`, `fs_type`, `device_type`, plus `io_uring_ring` for io_uring
(`big` on Linux >= 5.19, `standard` below, `unknown` otherwise). `compare`
reports metric deltas against `--tolerance`; a regression is latency up or
throughput down beyond tolerance. Config/environment differences are warnings,
not failures, so a kernel or filesystem change is explained rather than
reported as a regression. Missing metrics are skipped with a warning.

Output keys: `schema_version`, `engine`, `backend`, `pattern`, `path`,
`block_bytes`, `alignment`, `objects`, `warmup_rounds`, `rounds`, `batch_size`,
`queue_depth`, `odirect`, `seed`, `fixed_buffers`, `placement_id`,
`measurement_unit`, `verified_round_trips`, `write_bytes`, `read_bytes`,
`environment`, `engine_info`, and the metrics the pattern measures.

## Engines

`auto` uses the LMCache extension when importable, else the stdlib POSIX
engine for `--backend posix` (io_uring requires LMCache). The Python engine uses
`os.O_RDWR` and stages O_DIRECT buffers through page-aligned anonymous `mmap`s.
The LMCache wrapper adds optional fixed-buffer registration for io_uring
(`--fixed-buffers`, path `ReadFixed`/`WriteFixed`) and NVMe FDP placement hints
(`--placement-id` → `placement_ids` on `batched_write`).

## Roadmap and non-goals

- Candidate engines: LMCache SPDK (`spdk_io_engine.py` / `spdk_ffi.py`),
  `io_uring_cmd` NVMe passthrough (`use_uring_cmd`, `max_data_transfer_size`,
  `/dev/ngXnY`), and `payload_len`/`total_len` padding workloads.
- More patterns (e.g. random write, mixed ratios) can be added the same way as
  `_mixed_actions`, but the harness is not trying to become fio. Keep the
  protocol shape stable.
- Out of scope: L2 adapter orchestration, slot headers, checkpointing, recovery
  — those belong to the storage system being measured.
