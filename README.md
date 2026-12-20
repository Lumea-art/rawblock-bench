# rawblock-bench

**Checksummed raw-block I/O benchmark with pluggable engines.**

Measures offset-based block I/O (POSIX `pwrite`/`pread`, io_uring batches) with
checksum-verified round trips. Every read is verified against a deterministic
payload — the reported throughput is throughput of *correct* data, not just fast
data.

Engines: a stdlib POSIX engine (no dependencies), [LMCache](https://github.com/LMCache/LMCache)'s
Rust raw-block extension, and any device that implements the `RawBlockIO`
protocol. Compare two runs to gate a change on "no regression, or the difference
is explained".

## Why another I/O benchmark?

fio and dd measure how fast bytes move. Most of them never check whether the
bytes read back are the bytes that were written. rawblock-bench checks every
read against the payload for its `(round, object, offset)`, so a fast-but-wrong
path cannot look like a win. Reported numbers: `verified_round_trips`, latency
p50/p99, throughput of verified bytes.

It is small on purpose: one CLI, a few workload patterns, a JSON result with a
`schema_version` and environment fingerprint, and a `compare` gate.

## Install

```bash
python -m pip install -e .            # or: uv pip install -e .
python -m pip install -e ".[dev]"     # pytest + ruff
```

The LMCache engine needs `lmcache_rust_raw_block_io`, built from LMCache's
`rust/raw_block` (maturin) or installed from a released wheel. Without it,
`--engine auto` uses the stdlib POSIX engine.

## Quick start

```bash
# POSIX, stdlib engine, roundtrip verification (default)
rawblock-bench --path /tmp/rawblock.bin --backend posix --objects 64 --rounds 3 --json

# non-page-cache-hot reads: write all, then read all back
rawblock-bench --path /tmp/rawblock.bin --pattern write-read --objects 256 --rounds 3 --json

# io_uring batches (needs the LMCache engine)
rawblock-bench --path /tmp/rawblock.bin --backend io_uring --engine lmcache \
  --objects 64 --batch-size 16 --rounds 3 --json

# the PR-compatible script path
python benchmarks/microbenchmark/raw_block_io_benchmark.py --path /tmp/rawblock.bin --json

# regression gate against a previous run
rawblock-bench compare baseline.json candidate.json --tolerance 5
```

## Flags

| Flag | Default | Meaning |
| --- | --- | --- |
| `--path` | required | regular file or block/char device |
| `--backend` | `posix` | workload engine: `posix` (per-object) or `io_uring` (batched) |
| `--engine` | `auto` | implementation: `auto`, `lmcache`, `python` |
| `--pattern` | `roundtrip` | workload pattern, see below |
| `--block-bytes` | 65536 | payload size; multiple of `--alignment` |
| `--alignment` | 4096 | I/O alignment in bytes (power of two) |
| `--objects` | 64 | objects per round (offset `(index + 1) * block_bytes`) |
| `--warmup` | 1 | warmup rounds, excluded from every statistic |
| `--rounds` | 3 | measured rounds |
| `--batch-size` | 16 | objects per io_uring batch |
| `--queue-depth` | 64 | io_uring queue depth |
| `--odirect` | off | use O_DIRECT (aligned path) |
| `--seed` | 0 | seed for `rand-read` and `mixed` ordering |
| `--fixed-buffers` | off | register fixed buffers (lmcache engine, io_uring only) |
| `--placement-id` | unset | NVMe FDP placement hint (lmcache engine, io_uring writes, FDP hardware only) |
| `--json` | off | print one JSON object instead of `key: value` lines |

The harness truncates only regular files. It never truncates a block/char
device; it checks `size_bytes()` against the offsets it needs and fails cleanly
when the device is too small.

## Patterns

| `--pattern` | What it does | Metrics present |
| --- | --- | --- |
| `roundtrip` (default) | per object/batch: write, then read back and verify | write + read |
| `write-read` | write all objects, then read all back | write + read |
| `seq-write` | write all objects sequentially; verify with untimed read-backs | write only |
| `seq-read` | untimed seed writes, then sequential read-back verification | read only |
| `rand-read` | untimed seed writes, then read objects in a seeded random order | read only |
| `mixed` | untimed seed writes, then 30% writes / 70% reads per object in seeded order | write + read |

- POSIX reports per-operation latency (`measurement_unit: "operation"`); io_uring
  reports per-batch latency (`"batch"`). Do not compare p50/p99 across those
  units; throughput and verified round trips are comparable.
- `seq-write` verifies by reading back outside the timed region.
- `verified_round_trips` counts read-backs whose bytes matched the payload for
  that `(round, object, offset)` in measured rounds.
- `write_bytes` / `read_bytes` are the byte counts in the timed region, so
  `write_mib_s` / `read_mib_s` are throughput of verified data (not estimates).
- `mixed` picks `round(objects * 0.3)` writes (at least one) per round; the
  sequence is deterministic for a given `--seed` and round.

## Compare: the regression gate

```bash
rawblock-bench compare baseline.json candidate.json --tolerance 5
```

- Compares `write_p50_ns`, `write_p99_ns`, `read_p50_ns`, `read_p99_ns`
  (lower is better) and `write_mib_s`, `read_mib_s` (higher is better).
- Prints `delta%` per metric; exits **1** when any metric regressed beyond
  `--tolerance` percent, **0** otherwise, **2** for unreadable/invalid input.
- Environment differences (kernel, filesystem type, device type, Python) and
  config differences are printed as warnings instead of failures, so a machine
  change is not mistaken for a code regression.
- `--json` prints the comparison as JSON for dashboards; metrics missing from
  either side are skipped with a warning.

```text
tolerance: 5%
metric                baseline    candidate      delta  status
write_p50_ns              1000         1100    +10.00%  regression
write_p99_ns              1500         1600     +6.67%  regression
read_p50_ns                800          820     +2.50%  ok
read_p99_ns               1200         1210     +0.83%  ok
write_mib_s              500.0        495.0     -1.00%  ok
read_mib_s               600.0        620.0     +3.33%  ok
result: 2 regression(s) beyond tolerance: write_p50_ns, write_p99_ns
```

## Result JSON

- `schema_version` (currently `1`) lets scripts consume results across releases.
- `environment`: `python`, `system`, `kernel`, `machine`, `fs_type`,
  `device_type`, plus `io_uring_ring` (`big` on Linux >= 5.19, `standard` below,
  `unknown` otherwise) when `--backend io_uring`.
- `engine_info`: engine-specific details. For the LMCache engine with
  `--fixed-buffers`: `{"fixed_buffers": {"registered": true,
  "registered_bytes": N, "buffers": K}}`; with `--placement-id`: the id used.
- Metrics keys appear only for the phases the pattern measures (see the table
  above). `batch_size` is reported as 1 for `posix`.

## Engines

| `--engine` | `--backend posix` | `--backend io_uring` | Notes |
| --- | --- | --- | --- |
| `auto` (default) | `lmcache` if installed, else `python` | `lmcache` | picks the best available engine |
| `lmcache` | yes | yes | `lmcache_rust_raw_block_io.RawBlockDevice`: O_DIRECT, queue depth, batches, fixed buffers, placement ids |
| `python` | yes | no | stdlib `os.pread`/`os.pwrite`; O_DIRECT via aligned mmap; no batching |

LMCache-specific options:

- `--fixed-buffers` (lmcache engine, io_uring only): allocates page-aligned
  buffers, registers them with `register_fixed_buffers()` and passes them to
  `pwrite_from_buffer` / `pread_into` / `batched_write` / `batched_read`, which
  selects the kernel fixed-buffer (ReadFixed/WriteFixed) path. Requires the
  LMCache extension; the python engine reports it as unsupported. Registration
  status is recorded in `engine_info.fixed_buffers`.
- `--placement-id N` (1..65535): passed as `placement_ids` to each
  `batched_write` for NVMe FDP placement hints. Only meaningful on FDP-capable
  hardware (and only the batched io_uring path); ignored by the python engine.
- `io_uring_cmd` NVMe passthrough and SPDK engines are not wired up yet; see
  the roadmap in [docs/design.md](docs/design.md).

## Custom engines

The `RawBlockIO` protocol is the minimal interface for offset-based block I/O.
Any storage system that can read and write at byte offsets can be adapted —
LMCache's `RawBlockDevice` happens to implement it natively. To add your own
engine, implement these 7 methods:

```python
class RawBlockIO(Protocol):
    def size_bytes(self) -> int: ...
    def pwrite_from_buffer(self, offset, data, payload_len=None, total_len=None) -> None: ...
    def pread_into(self, offset, out, payload_len, total_len=None) -> None: ...
    def batched_write(self, offsets, buffers, total_lens) -> int: ...
    def batched_read(self, offsets, buffers, total_lens) -> int: ...
    def wait_iouring(self, batch_id) -> tuple[Sequence[bool], Sequence[tuple[int, str]]]: ...
    def close(self) -> None: ...
```

See [docs/custom-engine.md](docs/custom-engine.md) for a worked ~20-line adapter
example and how to run it (a `device_factory` or an entry in
`rawblock_bench.engines.open_engine`).

## Sample numbers

From the original LMCache PR (WSL2, regular file, default workload
`--block-bytes 65536 --objects 64 --batch-size 16 --queue-depth 64 --warmup 1
--rounds 3`, median of 3 runs). Harness sanity numbers, not an NVMe baseline.

| backend | odirect | write p50 | read p50 | write MiB/s | read MiB/s |
| --- | --- | ---: | ---: | ---: | ---: |
| posix | off | 0.002 ms | 0.002 ms | 27,530 | 39,694 |
| posix | on | 0.113 ms | 0.204 ms | 536 | 297 |
| io_uring | off | 0.147 ms | 0.090 ms | 6,383 | 10,634 |
| io_uring | on | 1.006 ms | 0.633 ms | 992 | 1,505 |

## Development

```bash
python -m pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest -q
```

`tests/test_lmcache_integration.py` runs the real LMCache extension (POSIX,
io_uring and fixed buffers) when `lmcache_rust_raw_block_io` is importable and
is skipped in CI where it is not.

## Origins and acknowledgments

rawblock-bench began as the standalone raw-block workload harness in
[LMCache PR #7601](https://github.com/LMCache/LMCache/pull/7601), where it
compared the raw-block public API before and after the device/engine split.
It is now independent of LMCache's release or acceptance process; LMCache is
one supported engine (and the source of the original workload). LMCache is
Apache-2.0 licensed; this project is Apache-2.0 too.

## License

Apache-2.0. See [LICENSE](LICENSE).
