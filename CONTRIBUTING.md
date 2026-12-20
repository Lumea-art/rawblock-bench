# Contributing

Thanks for helping improve `rawblock-bench`.

## Before you open a pull request

- Small fixes (documentation, a failing case, a missing engine flag) can go
  straight to a pull request.
- For a new engine or a change to the CLI or result schema, open an issue first
  and say which part of the `RawBlockIO` interface or LMCache API it maps to.

## Development

```bash
python -m pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest -q
```

- Keep Python 3.10 compatibility.
- Add a test for any behaviour change. Unit tests use the in-memory `FakeDevice`
  in `tests/test_benchmark.py`; the Python engine is exercised against a real
  temporary file. `tests/test_lmcache_integration.py` runs when the
  `lmcache_rust_raw_block_io` extension is installed and is skipped otherwise.
- New workloads go in `plan_round` (`src/rawblock_bench/benchmark.py`); a new
  engine implements the `RawBlockIO` protocol (see `docs/custom-engine.md`).
- Keep the JSON keys listed in `docs/design.md` stable.

## Commits and pairing

Commits follow Conventional Commits, for example
`feat(engines): add an io_uring_cmd adapter`. If two people paired on a change,
add a standard trailer to the commit message:

```text
Co-authored-by: Name <email@example.com>
```

The email must be the co-author's GitHub-verified address (or their GitHub
noreply address) so GitHub links the account.

## License

By contributing you agree that your contributions are licensed under the
Apache-2.0 license (see `LICENSE`).
