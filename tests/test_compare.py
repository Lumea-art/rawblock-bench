from __future__ import annotations

import json

import pytest

from rawblock_bench.cli import main
from rawblock_bench.compare import compare_results


def base_result(**overrides):
    data = {
        "schema_version": 1,
        "backend": "posix",
        "engine": "python",
        "pattern": "roundtrip",
        "block_bytes": 4096,
        "alignment": 4096,
        "objects": 4,
        "rounds": 1,
        "batch_size": 1,
        "queue_depth": 64,
        "odirect": False,
        "measurement_unit": "operation",
        "write_p50_ns": 1000,
        "write_p99_ns": 1500,
        "read_p50_ns": 800,
        "read_p99_ns": 1200,
        "write_mib_s": 500.0,
        "read_mib_s": 600.0,
        "environment": {"kernel": "6.8.0", "fs_type": "ext4", "python": "3.12.0"},
    }
    data.update(overrides)
    return data


def test_no_regression_within_tolerance() -> None:
    report = compare_results(base_result(), base_result(write_p50_ns=1040), tolerance=5)
    assert report["ok"] is True
    assert report["regressions"] == []


def test_latency_increase_beyond_tolerance_is_regression() -> None:
    report = compare_results(base_result(), base_result(read_p50_ns=900), tolerance=5)
    assert report["ok"] is False
    assert report["regressions"] == ["read_p50_ns"]


def test_throughput_drop_is_regression_and_rise_is_improvement() -> None:
    report = compare_results(
        base_result(), base_result(write_mib_s=400.0, read_mib_s=700.0), tolerance=5
    )
    assert report["regressions"] == ["write_mib_s"]
    assert report["improvements"] == ["read_mib_s"]


def test_environment_difference_is_a_warning() -> None:
    candidate = base_result(environment={"kernel": "6.11.0", "fs_type": "ext4", "python": "3.12.0"})
    report = compare_results(base_result(), candidate, tolerance=5)
    assert report["ok"] is True
    assert any("environment differs: kernel" in warning for warning in report["warnings"])


def test_config_difference_is_a_warning() -> None:
    report = compare_results(base_result(), base_result(pattern="write-read"), tolerance=5)
    assert any("config differs: pattern" in warning for warning in report["warnings"])


def test_missing_metrics_are_skipped_with_warning() -> None:
    candidate = base_result()
    del candidate["read_p50_ns"], candidate["read_p99_ns"], candidate["read_mib_s"]
    report = compare_results(base_result(), candidate, tolerance=5)
    assert "read_p50_ns" not in report["metrics"]
    assert any("read_p50_ns" in warning for warning in report["warnings"])


def test_zero_baseline_is_not_a_regression() -> None:
    report = compare_results(
        base_result(write_mib_s=0.0), base_result(write_mib_s=100.0), tolerance=5
    )
    assert report["metrics"]["write_mib_s"]["status"] == "n/a"
    assert report["ok"] is True


def test_negative_tolerance_is_rejected() -> None:
    with pytest.raises(ValueError):
        compare_results(base_result(), base_result(), tolerance=-1)


def test_cli_compare_exit_codes(tmp_path, capsys) -> None:
    base = tmp_path / "base.json"
    candidate = tmp_path / "candidate.json"
    base.write_text(json.dumps(base_result()), encoding="utf-8")
    candidate.write_text(json.dumps(base_result(read_p50_ns=900)), encoding="utf-8")
    assert main(["compare", str(base), str(candidate), "--tolerance", "5"]) == 1
    out = capsys.readouterr().out
    assert "regression" in out and "read_p50_ns" in out

    candidate.write_text(json.dumps(base_result(read_p50_ns=820)), encoding="utf-8")
    assert main(["compare", str(base), str(candidate), "--tolerance", "5"]) == 0
    assert "no regression" in capsys.readouterr().out


def test_cli_compare_json(tmp_path, capsys) -> None:
    base = tmp_path / "base.json"
    candidate = tmp_path / "candidate.json"
    base.write_text(json.dumps(base_result()), encoding="utf-8")
    candidate.write_text(json.dumps(base_result()), encoding="utf-8")
    assert main(["compare", str(base), str(candidate), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is True
    assert report["metrics"]["write_p50_ns"]["delta_pct"] == 0.0


def test_cli_compare_missing_file(tmp_path, capsys) -> None:
    code = main(["compare", str(tmp_path / "nope.json"), str(tmp_path / "nope2.json")])
    assert code == 2
    assert "compare failed" in capsys.readouterr().err
