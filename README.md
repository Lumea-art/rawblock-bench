# rawblock-bench

Standalone raw-block I/O benchmark harness extracted from
[LMCache PR #7601](https://github.com/LMCache/LMCache/pull/7601). It measures the
raw-block device API (`pwrite_from_buffer` / `pread_into`, and the
`batched_write` / `batched_read` + `wait_iouring` io_uring path) with
checksum-verified round trips, without an LMCache L2 adapter or server.

The harness keeps the PR's CLI and JSON result schema. It adds an engine seam so
it runs without the LMCache Rust extension (a stdlib-only POSIX engine) and so
other engines (SPDK, `io_uring_cmd`, future LMCache backends) can be plugged in
without touching the workload.

## Engines

| `--engine` | `--backend posix` | `--backend io_uring` | Notes |
| --- | --- | --- | --- |
| `auto` (default) | `lmcache` if installed, else `python` | `lmcache` | picks the best available engine |
| `lmcache` | yes | yes | uses `lmcache_rust_raw_block_io.RawBlockDevice` (O_DIRECT, queue depth, batching) |
| `python` | yes | no | stdlib `os.pread` / `os.pwrite`; O_DIRECT via aligned mmap; no batching |

`io_uring` requires the LMCache extension (module name
`lmcache_rust_raw_block_io`; build it from LMCache's `rust/raw_block` with
maturin, or install a released wheel).

## Install

```bash
python -m pip install -e .            # or: uv pip install -e .
python -m pip install -e ".[dev]"     # tests + ruff
```

## Usage

```bash
# POSIX, Python fallback engine (no LMCache needed)
rawblock-bench --path /tmp/rawblock.bin --backend posix --objects 64 --rounds 3 --json

# Through the PR-compatible script path; io_uring needs the lmcache engine
python benchmarks/microbenchmark/raw_block_io_benchmark.py \
  --path /tmp/rawblock.bin --backend io_uring --objects 64 --batch-size 16 --rounds 3 --json
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `--path` | required | regular file or block/char device |
| `--backend` | `posix` | workload: `posix` (per-object) or `io_uring` (batched) |
| `--engine` | `auto` | implementation: `auto`, `lmcache`, `python` |
| `--block-bytes` | 65536 | payload size; multiple of `--alignment` |
| `--alignment` | 4096 | I/O alignment in bytes (power of two) |
| `--objects` | 64 | objects per round (offset `(index + 1) * block_bytes`) |
| `--warmup` | 1 | warmup rounds, excluded from every statistic |
| `--rounds` | 3 | measured rounds |
| `--batch-size` | 16 | objects per io_uring batch |
| `--queue-depth` | 64 | io_uring queue depth |
| `--odirect` | off | use O_DIRECT (aligned path) |
| `--json` | off | print one JSON object instead of `key: value` lines |

The harness truncates only regular files. It never truncates a block/char
device; it checks `size_bytes()` against the offsets it needs and fails cleanly
when the device is too small.

## Metrics

- `measurement_unit` is `operation` for POSIX and `batch` for io_uring, so p50
  and p99 are not comparable across backends; throughput and verified round
  trips are.
- `verified_round_trips` counts read-backs whose bytes matched the payload for
  that `(round, object, offset)`. Every read is verified.
- `write_mib_s` / `read_mib_s` are computed from the measured samples only.
- With O_DIRECT the kernel requires offsets and lengths aligned to the device
  alignment; the harness uses `--alignment` (4096 by default).

Example output:

```json
{
  "backend": "posix",
  "engine": "python",
  "path": "/tmp/rawblock.bin",
  "block_bytes": 4096,
  "alignment": 4096,
  "objects": 2,
  "warmup_rounds": 0,
  "rounds": 1,
  "batch_size": 1,
  "queue_depth": 64,
  "odirect": false,
  "measurement_unit": "operation",
  "verified_round_trips": 2,
  "write_p50_ns": 8123,
  "write_p99_ns": 9700,
  "read_p50_ns": 6021,
  "read_p99_ns": 7100,
  "write_mib_s": 480.12,
  "read_mib_s": 650.3
}
```

## Sample numbers (from LMCache PR #7601)

WSL2, regular file, default workload (`--block-bytes 65536 --objects 64
--batch-size 16 --queue-depth 64 --warmup 1 --rounds 3`), median of 3 runs.
These are harness sanity numbers, not an NVMe baseline.

| backend | odirect | write p50 | read p50 | write MiB/s | read MiB/s |
| --- | --- | ---: | ---: | ---: | ---: |
| posix | off | 0.002 ms | 0.002 ms | 27,530 | 39,694 |
| posix | on | 0.113 ms | 0.204 ms | 536 | 297 |
| io_uring | off | 0.147 ms | 0.090 ms | 6,383 | 10,634 |
| io_uring | on | 1.006 ms | 0.633 ms | 992 | 1,505 |

## Adapting to LMCache

- The file at `benchmarks/microbenchmark/raw_block_io_benchmark.py` is kept at
  the LMCache path so it can be copied back into LMCache unchanged.
- `rawblock_bench.engines.base.RawBlockIO` is the seam. It mirrors the subset of
  `lmcache_rust_raw_block_io.RawBlockDevice` the workload uses
  (`size_bytes`, `pwrite_from_buffer`, `pread_into`, `batched_write`,
  `batched_read`, `wait_iouring`, `close`), so new engines only implement that.
- Planned adapters: LMCache's SPDK engine (`spdk_io_engine.py` / `spdk_ffi.py`),
  `io_uring_cmd` NVMe passthrough (`use_uring_cmd`, `max_data_transfer_size`,
  `/dev/ngXnY`), placement identifiers, and payload/total-length padding.
- The workload stays free of LMCache state (`MemoryObj`, L2 adapter, server) so
  it remains a regression tool while the raw-block device/engine boundaries in
  LMCache phase 2a/2b/2c change. See [docs/design.md](docs/design.md).

## Development

```bash
python -m pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest -q
```

## License

Apache-2.0. See [LICENSE](LICENSE).
