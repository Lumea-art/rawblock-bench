from __future__ import annotations

import json

from rawblock_bench.cli import main


def test_cli_json_with_python_engine(tmp_path, capsys) -> None:
    path = tmp_path / "raw.bin"
    code = main(
        [
            "--path",
            str(path),
            "--backend",
            "posix",
            "--engine",
            "python",
            "--block-bytes",
            "4096",
            "--objects",
            "2",
            "--warmup",
            "0",
            "--rounds",
            "1",
            "--json",
        ]
    )
    assert code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["backend"] == "posix"
    assert result["engine"] == "python"
    assert result["verified_round_trips"] == 2


def test_cli_reports_invalid_block_size(tmp_path, capsys) -> None:
    code = main(
        ["--path", str(tmp_path / "raw.bin"), "--block-bytes", "1000", "--engine", "python"]
    )
    assert code == 1
    assert "rawblock-bench failed" in capsys.readouterr().err


def test_cli_io_uring_with_python_engine_is_rejected(tmp_path, capsys) -> None:
    code = main(
        ["--path", str(tmp_path / "raw.bin"), "--backend", "io_uring", "--engine", "python"]
    )
    assert code == 1
    assert "io_uring" in capsys.readouterr().err
